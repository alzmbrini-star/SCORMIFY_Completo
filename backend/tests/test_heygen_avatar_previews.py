import asyncio
from unittest.mock import AsyncMock

from fastapi import FastAPI
import httpx
import pytest

from routes import heygen
from services import heygen_avatar_previews as previews


ORIGINAL = "https://files2.heygen.ai/avatar/old.webp"
UPDATED = "https://files.heygen.ai/avatar/new.webp?fresh=1"


@pytest.mark.asyncio
@pytest.mark.parametrize(("detail_id", "url", "expected"), [
    ("look1", UPDATED, UPDATED),
    ("look1", ORIGINAL, None),
    ("look1", "https://files.heygen.ai.example.com/avatar.webp", None),
    ("another", UPDATED, None),
])
async def test_thumbnail_refresh_only_reads_the_same_look_once(monkeypatch, detail_id, url, expected):
    requests = []
    real_client = httpx.AsyncClient

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": {"id": detail_id, "preview_image_url": url}})

    monkeypatch.setattr(previews.httpx, "AsyncClient", lambda **kw: real_client(
        transport=httpx.MockTransport(handler), **kw,
    ))
    lookup = previews.AvatarPreviewLookup()
    args = ("https://api.heygen.com", {"X-Api-Key": "dummy"}, "look1", ORIGINAL)
    assert await asyncio.gather(lookup.refresh(*args), lookup.refresh(*args)) == [expected, expected]
    assert await lookup.refresh(*args) == expected
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert str(requests[0].url) == "https://api.heygen.com/v3/avatars/looks/look1"
    assert requests[0].headers["x-api-key"] == "dummy"


@pytest.mark.asyncio
async def test_auth_and_catalog_membership_precede_preview_request(monkeypatch):
    monkeypatch.setattr(heygen, "HEYGEN_API_KEY", "dummy")
    monkeypatch.setattr(heygen, "heygen_avatars_cache", {
        "data": [{"avatar_id": "look1", "preview_image_url": ORIGINAL}],
    })
    refresh = AsyncMock(return_value=UPDATED)
    monkeypatch.setattr(heygen._avatar_preview_lookup, "refresh", refresh)
    app = FastAPI()
    app.include_router(heygen.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        url = "/heygen/avatars/look1/thumbnail"
        assert (await client.get(url)).status_code == 401
        app.dependency_overrides[heygen.require_auth] = lambda: {"user_id": "editor"}
        assert (await client.get("/heygen/avatars/unknown/thumbnail")).status_code == 404
        refresh.assert_not_awaited()

        response = await client.get(url)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "private, no-store"
        assert response.json() == {"preview_image_url": UPDATED}
        refresh.assert_awaited_once()
