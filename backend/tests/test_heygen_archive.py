from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from services import asset_store, heygen_archive as archive


OLD = 'https://resource2.heygen.ai/example.webm'
FRESH = 'https://files.heygen.ai/example.webm?expires=1'
WEBM = b'\x1a\x45\xdf\xa3' + b'fixture' * 10
PROJECT = {'id': 'p', 'companyId': 'tenant', 'course': {'slides': [
    {'id': 'slide', 'elements': [{'id': 'element', 'type': 'video', 'src': OLD, 'x': 107, 'timeline': {'start': 2}},
                                {'id': 'text', 'type': 'text', 'content': 'Keep'}]},
    {'id': 'other', 'elements': [{'id': 'different', 'type': 'video', 'src': OLD}]}]}}
ROW = {'_id': 'doc', 'video_id': 'existing', 'project_id': 'p', 'status': 'completed', 'video_url': OLD}


@pytest.mark.asyncio
async def test_durable_copy_only_uses_existing_job_and_reuses_persisted_file(tmp_path, monkeypatch):
    row = deepcopy(ROW)
    stored = {}
    async def save(db, project_id, filename, file_path):
        assert project_id == 'p' and Path(file_path).read_bytes() == WEBM
        stored['name'] = filename
        return True
    async def update(query, changes):
        assert query == {'_id': 'doc', 'project_id': 'p', 'video_id': 'existing', 'status': 'completed', 'archiveFilename': None}
        row.update(changes['$set'])
        return SimpleNamespace(matched_count=1)
    db = SimpleNamespace(heygen_videos=SimpleNamespace(find_one=AsyncMock(return_value=row), update_one=update),
                         project_assets=SimpleNamespace(find_one=AsyncMock(return_value={'_id': 1})))
    monkeypatch.setattr(archive, 'store_asset_async', save)
    fetch = AsyncMock(return_value={'status': 'completed', 'video_url': FRESH})
    def serve(request):
        assert str(request.url) == FRESH and request.method == 'GET' and 'x-api-key' not in request.headers
        return httpx.Response(200, content=WEBM)
    async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
        first = await archive.archive_original(db, PROJECT, ROW, tmp_path, fetch, client)
        again = await archive.archive_original(db, PROJECT, ROW, tmp_path, fetch, client)
    assert first == again and first['archivedFromUrl'] == OLD
    assert first['libraryVideoUrl'] == '/api/projects/p/assets/' + stored['name']
    assert asset_store._chunked_asset(stored['name'], 20 * 1024 * 1024)
    assert (tmp_path / 'p' / 'assets' / stored['name']).read_bytes() == WEBM
    fetch.assert_awaited_once_with('existing')


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['redirect', 'not-video', 'oversize', 'expired'])
async def test_refuses_untrusted_or_unplayable_downloads(tmp_path, case):
    replies = {
        'redirect': httpx.Response(302, headers={'Location': 'http://localhost/file.webm'}),
        'not-video': httpx.Response(200, content=b'<html>unavailable</html>'),
        'oversize': httpx.Response(200, content=WEBM + b'x' * 128),
        'expired': httpx.Response(403, text='expired'),
    }
    def serve(req):
        assert str(req.url) == FRESH
        return replies[case]
    async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
        with pytest.raises(archive.VideoUnavailable):
            await archive.download_original(client, FRESH, tmp_path / 'asset.part', 128)


@pytest.mark.asyncio
async def test_storage_failure_does_not_claim_saved_or_leave_local_copy(tmp_path, monkeypatch):
    updates = AsyncMock()
    db = SimpleNamespace(heygen_videos=SimpleNamespace(find_one=AsyncMock(return_value=ROW), update_one=updates))
    monkeypatch.setattr(archive, 'store_asset_async', AsyncMock(return_value=False))
    fetch = AsyncMock(return_value={'status': 'completed', 'video_url': FRESH})
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=WEBM))) as client:
        with pytest.raises(archive.VideoUnavailable, match='cópia persistente'):
            await archive.archive_original(db, PROJECT, ROW, tmp_path, fetch, client)
    updates.assert_not_awaited()
    assert not list((tmp_path / 'p' / 'assets').iterdir())


@pytest.mark.asyncio
async def test_only_confirmed_source_field_changed_and_concurrent_edits_are_safe():
    element = archive.exact_video_element(PROJECT, 'slide', ROW)
    calls = AsyncMock(return_value=SimpleNamespace(matched_count=1))
    db = SimpleNamespace(projects=SimpleNamespace(update_one=calls))
    durable = archive.saved_url('p', 'heygen-saved-' + 'a' * 32 + '.webm')
    await archive.relink_element(db, PROJECT, 'slide', element, durable, 'now')
    query, update = calls.await_args.args
    assert query['companyId'] == 'tenant' and query['id'] == 'p'
    assert query['course.slides']['$elemMatch']['elements']['$elemMatch'] == {'id': 'element', 'type': 'video', 'src': OLD}
    assert update == {'$set': {'course.slides.$[slide].elements.$[element].src': durable, 'updatedAt': 'now'}}
    assert PROJECT['course']['slides'][0]['elements'][0]['timeline'] == {'start': 2}
    calls.return_value = SimpleNamespace(matched_count=0)
    with pytest.raises(archive.VideoUnavailable, match='slide mudou'):
        await archive.relink_element(db, PROJECT, 'slide', element, durable, 'now')


def test_relink_ignores_ambiguous_or_mismatched_legacy_bindings():
    project = deepcopy(PROJECT)
    with pytest.raises(archive.VideoUnavailable):
        archive.exact_video_element(project, 'slide', {**ROW, 'video_url': FRESH})
    project['course']['slides'][0]['elements'].append({'id': 'other', 'type': 'video', 'src': OLD})
    with pytest.raises(archive.VideoUnavailable):
        archive.exact_video_element(project, 'slide', ROW)
