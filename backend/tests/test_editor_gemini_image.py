"""Verify the Editor's image preview without contacting Gemini or a real database."""
import base64
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from routes import ai_gen  # noqa: E402
from services import editor_gemini_image as gemini  # noqa: E402


def _response(*parts):
    return {"candidates": [{"finishReason": "STOP", "content": {"parts": list(parts)}}]}


def _inline(raw=b"fake-image", **attributes):
    return {
        "inlineData": {"mimeType": "image/png", "data": base64.b64encode(raw).decode()},
        **attributes,
    }


@pytest.fixture
def upstream(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    def install(handler):
        calls = []

        def capture(request):
            calls.append(request)
            return handler(request)

        monkeypatch.setattr(
            gemini,
            "_image_client",
            lambda: httpx.AsyncClient(transport=httpx.MockTransport(capture), follow_redirects=False),
        )
        return calls

    return install


@pytest.mark.asyncio
async def test_one_stable_gemini_request_ignores_thought_images(upstream):
    calls = upstream(lambda _: httpx.Response(200, json=_response(
        _inline(b"thought-image", thought=True), {"text": "Image"}, _inline(b"final-image")
    )))
    assert await gemini.generate_editor_image("  Ilustração de teste  ") == b"final-image"
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3-pro-image:generateContent"
    )
    assert request.headers["x-goog-api-key"] == "fake-gemini-key"
    payload = json.loads(request.content)
    assert payload["generationConfig"] == {
        "candidateCount": 1,
        "responseModalities": ["TEXT", "IMAGE"],
        "imageConfig": {"imageSize": "1K", "aspectRatio": "1:1"},
    }
    assert payload["contents"][0]["parts"][0]["text"].endswith("Ilustração de teste")


@pytest.mark.asyncio
@pytest.mark.parametrize(("reply", "expected"), [
    (httpx.Response(307, headers={"Location": "https://example.com/image"}), 502),
    (httpx.Response(403, text="private provider diagnostic"), 503),
    (httpx.Response(429, text="private provider diagnostic"), 429),
    (httpx.Response(503, text="private provider diagnostic"), 502),
    (httpx.Response(200, text="private provider diagnostic"), 502),
    (httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}), 502),
    (httpx.Response(200, json=_response(_inline(thought=True))), 502),
    (httpx.Response(200, json=_response(_inline(), _inline())), 502),
    (httpx.Response(200, json=_response({"inlineData": {
        "mimeType": "image/png", "data": "invalid!"
    }})), 502),
])
async def test_no_retry_for_provider_errors_or_ambiguous_outputs(upstream, reply, expected):
    calls = upstream(lambda _: reply)
    with pytest.raises(gemini.EditorImageError) as exc:
        await gemini.generate_editor_image("Ilustração de teste")
    assert exc.value.status == expected
    assert "private provider diagnostic" not in str(exc.value)
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_no_retry_after_timeout(upstream):
    def timeout(request):
        raise httpx.ReadTimeout("internal provider diagnostic", request=request)

    calls = upstream(timeout)
    with pytest.raises(gemini.EditorImageError, match="não foi repetido") as exc:
        await gemini.generate_editor_image("Ilustração de teste")
    assert exc.value.status == 504
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_no_request_for_missing_gemini_key_or_blank_prompt(upstream, monkeypatch):
    calls = upstream(lambda _: pytest.fail("No request should be sent"))
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-other-provider-key")
    for prompt, status in [("  ", 422), ("Ilustração de teste", 503)]:
        with pytest.raises(gemini.EditorImageError) as exc:
            await gemini.generate_editor_image(prompt)
        assert exc.value.status == status
    assert calls == []


@pytest.mark.asyncio
async def test_preview_route_returns_file_and_inline_copy_without_course_writes(
    upstream, monkeypatch, tmp_path
):
    fixture = io.BytesIO()
    Image.new("RGB", (12, 12), "teal").save(fixture, format="PNG")
    calls = upstream(lambda _: httpx.Response(200, json=_response(_inline(fixture.getvalue()))))
    update_one = AsyncMock()
    # The route has access only to the simulated global assets collection.
    monkeypatch.setattr(
        ai_gen, "db", SimpleNamespace(project_assets=SimpleNamespace(update_one=update_one))
    )
    monkeypatch.setattr(ai_gen, "STORAGE_DIR", tmp_path)
    app = FastAPI()
    app.include_router(ai_gen.router)
    app.dependency_overrides[ai_gen.require_auth] = lambda: {"user_id": "editor-test"}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/ai/generate-image", json={"prompt": "Ilustração de teste"})

    assert response.status_code == 200
    result = response.json()
    assert result["success"] is True
    assert result["imageUrl"].startswith("/api/assets/")
    assert result["imageBase64"].startswith("data:image/jpeg;base64,")
    image_bytes = base64.b64decode(result["imageBase64"].split(",", 1)[1])
    filename = result["imageUrl"].rsplit("/", 1)[-1]
    assert (tmp_path / "assets" / filename).read_bytes() == image_bytes
    assert update_one.await_args.args[0] == {"project_id": "global", "filename": filename}
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_unauthenticated_editor_request_never_calls_provider(upstream):
    calls = upstream(lambda _: pytest.fail("No request should be sent"))
    app = FastAPI()
    app.include_router(ai_gen.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/ai/generate-image", json={"prompt": "Ilustração de teste"})
    assert response.status_code == 401
    assert calls == []
