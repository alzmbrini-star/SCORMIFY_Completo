import base64
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi import FastAPI
import httpx
from PIL import Image
import pymongo
import pytest

from routes import ai_gen
from services import asset_store, html_exporter, scorm_exporter


FILE = "12345678-abcd-1234-abcd-0123456789ab.jpg"


@pytest.fixture
def jpeg():
    output = io.BytesIO()
    Image.new("RGB", (24, 16), "teal").save(output, format="JPEG")
    return output.getvalue()


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
async def test_original_bytes_recovered_under_same_url_after_bad_disk_cache(monkeypatch, tmp_path, jpeg, legacy):
    old_cache = tmp_path / "assets" / FILE
    old_cache.parent.mkdir()
    old_cache.write_bytes(b"invalid cached bytes")
    doc = {"data": base64.b64encode(jpeg).decode() if legacy else jpeg, "content_type": "image/jpeg"}
    find = AsyncMock(return_value=doc)
    monkeypatch.setattr(ai_gen, "db", SimpleNamespace(project_assets=SimpleNamespace(find_one=find)))
    monkeypatch.setattr(ai_gen, "STORAGE_DIR", tmp_path)
    app = FastAPI()
    app.include_router(ai_gen.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(f"/assets/{FILE}")
        assert response.headers["content-type"] == "image/jpeg"
        assert response.content == jpeg
        assert old_cache.read_bytes() == jpeg
        assert (await client.get(f"/assets/{FILE}")).content == jpeg
    find.assert_awaited_once()


@pytest.mark.asyncio
async def test_database_failure_returns_embedded_preview_but_no_persistent_link(monkeypatch, tmp_path, jpeg):
    generation = AsyncMock(return_value=jpeg)
    monkeypatch.setattr(ai_gen, "generate_editor_image", generation)
    monkeypatch.setattr(ai_gen, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(ai_gen, "db", SimpleNamespace(
        project_assets=SimpleNamespace(update_one=AsyncMock(side_effect=OSError))
    ))
    result = await ai_gen.generate_image_with_ai(ai_gen.AIImageGenerateRequest(prompt="Ilustração de teste"),
                                                 {"user_id": "creator"})
    assert result["imageUrl"] is result["assetId"] is None
    assert result["imageBase64"].startswith("data:image/jpeg;base64,")
    assert not (tmp_path / "assets").exists()
    generation.assert_awaited_once()


@pytest.mark.asyncio
async def test_gallery_only_accepts_existing_creator_asset_and_adds_one_entry(monkeypatch, jpeg):
    find = AsyncMock(side_effect=lambda q, _: {"data": jpeg, "editor_project_id": "course-a"}
                     if q["editor_user_id"] == "creator" else None)
    entries = {}

    async def upsert(criteria, change, *, upsert):
        assert upsert
        entries.setdefault(criteria["_id"], change["$setOnInsert"])

    update = AsyncMock(side_effect=upsert)
    monkeypatch.setattr(ai_gen, "db", SimpleNamespace(project_assets=SimpleNamespace(find_one=find),
                                                      image_gallery=SimpleNamespace(update_one=update)))
    project = AsyncMock(return_value={"name": "Meu curso", "companyId": "client-company"})
    monkeypatch.setattr(ai_gen, "load_authorized_project", project)
    generation = AsyncMock(side_effect=AssertionError("Never generate while saving to Gallery"))
    monkeypatch.setattr(ai_gen, "generate_editor_image", generation)
    app = FastAPI()
    app.include_router(ai_gen.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        route = f"/ai/images/{FILE}/gallery"
        app.dependency_overrides[ai_gen.require_auth] = lambda: {"user_id": "different"}
        assert (await client.post(route, json={})).status_code == 404
        update.assert_not_awaited()
        app.dependency_overrides[ai_gen.require_auth] = lambda: {"user_id": "creator", "companyId": "different-company"}
        first = await client.post(route, json={"prompt": "Ilustração de teste"})
        second = await client.post(route, json={"prompt": "Ilustração de teste"})
        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
    assert len(entries) == 1
    entry = next(iter(entries.values()))
    assert entry["imageUrl"] == f"/api/assets/{FILE}"
    assert entry["projectId"] == "course-a"
    assert entry["companyId"] == "client-company"
    generation.assert_not_awaited()


@pytest.mark.asyncio
async def test_legacy_gallery_copy_requires_an_authorized_saved_html_reference(monkeypatch, jpeg):
    html = f'<div><img src="https://scormify-completo.onrender.com/api/assets/{FILE}" alt="Original"></div>'
    project = {"userId": "creator", "name": "Meu curso", "companyId": "client-company",
               "course": {"slides": [{"id": "s5", "elements": [{"id": "html", "type": "html", "htmlContent": html}]}]}}
    find = AsyncMock(side_effect=lambda q, _: {"data": jpeg}
                     if q["editor_user_id"] == {"$exists": False} else None)
    store = AsyncMock()
    monkeypatch.setattr(ai_gen, "db", SimpleNamespace(project_assets=SimpleNamespace(find_one=find),
                                                      image_gallery=SimpleNamespace(update_one=store)))
    monkeypatch.setattr(ai_gen, "load_authorized_project", AsyncMock(return_value=project))
    monkeypatch.setattr(ai_gen, "generate_editor_image", AsyncMock(side_effect=AssertionError("No paid calls")))
    app = FastAPI()
    app.include_router(ai_gen.router)
    url = f"/ai/images/{FILE}/gallery"
    source = {"projectId": "course-a", "slideId": "s5", "elementId": "html"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        app.dependency_overrides[ai_gen.require_auth] = lambda: {"user_id": "another-editor"}
        assert (await client.post(url, json={"savedSource": source})).status_code == 404
        app.dependency_overrides[ai_gen.require_auth] = lambda: {"user_id": "creator"}
        assert (await client.post(url, json={"savedSource": {**source, "slideId": "wrong"}})).status_code == 404
        project["course"]["slides"][0]["elements"][0]["htmlContent"] = html.replace("scormify-completo.onrender.com", "elsewhere.example")
        assert (await client.post(url, json={"savedSource": source})).status_code == 404
        store.assert_not_awaited()

        project["course"]["slides"][0]["elements"][0]["htmlContent"] = html
        result = await client.post(url, json={"savedSource": source})
        assert result.status_code == 200
    args = store.await_args.args
    assert args[0] == {"_id": f"editor-image:course-a:{FILE}"}
    assert args[1]["$setOnInsert"]["imageUrl"] == f"/api/assets/{FILE}"
    assert args[1]["$setOnInsert"]["prompt"] == "Original"
    assert args[1]["$setOnInsert"]["companyId"] == "client-company"
    ai_gen.generate_editor_image.assert_not_awaited()


@pytest.mark.asyncio
async def test_html_and_scorm_embed_recovered_image_instead_of_corrupt_cache(monkeypatch, tmp_path, jpeg):
    store = tmp_path / "storage"
    images = store / "assets"
    images.mkdir(parents=True)
    cache = images / FILE
    project_assets = store / "projects" / "p1" / "assets"
    doc = {"data": jpeg}
    connection = Mock()
    connection.__getitem__ = Mock(return_value=SimpleNamespace(
        project_assets=SimpleNamespace(find_one=Mock(return_value=doc))
    ))
    monkeypatch.setattr(pymongo, "MongoClient", Mock(return_value=connection))
    monkeypatch.setattr(asset_store, "retrieve_asset_sync", lambda *_: False)
    monkeypatch.setattr(scorm_exporter, "STORAGE_DIR", store)
    monkeypatch.setenv("MONGO_URL", "mongodb://fake.invalid")
    monkeypatch.setenv("DB_NAME", "test")

    cache.write_bytes(b"invalid cached bytes")
    expected = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
    html = await html_exporter.process_html_content_images(
        f'<p><img src="/api/assets/{FILE}" alt="Ilustração"></p>', str(project_assets), ""
    )
    assert expected in html
    assert cache.read_bytes() == jpeg
    cache.write_bytes(b"invalid cached bytes")
    assert scorm_exporter._read_image_as_data_uri("p1", FILE, project_assets) == expected
    assert cache.read_bytes() == jpeg
