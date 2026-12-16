import copy
import json
import sys
import types
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter, HTTPException
from starlette.requests import Request
from tests.test_comic_course import session
from services import comic_course as comic


def request(value):
    raw = json.dumps(value).encode()
    async def receive(): return {'type':'http.request','body':raw,'more_body':False}
    return Request({'type':'http','method':'POST','path':'/','headers':[]}, receive)


@pytest.fixture
def setup(monkeypatch):
    import routes.comic_course as route
    s = session()
    owned = AsyncMock(side_effect=lambda ident,user: copy.deepcopy(s))
    monkeypatch.setitem(sys.modules,'routes.agent',types.SimpleNamespace(_owned_diagnostic_session=owned))
    collection = types.SimpleNamespace(update_one=AsyncMock(return_value=types.SimpleNamespace(matched_count=1)))
    monkeypatch.setattr(route,'db',types.SimpleNamespace(agent_sessions=collection))
    router = APIRouter(); route.register(router)
    endpoints = {next(iter(r.methods)):r.endpoint for r in router.routes}
    return s, collection, endpoints, owned


@pytest.mark.asyncio
async def test_preview_reads_only_and_confirmation_writes_only_new_draft_fields(setup):
    s, collection, endpoints, owned = setup
    user = {'user_id':'owner'}
    current = await endpoints['GET']('local-only',user)
    body = {'revision':current['revision'],'lessons':current['lessons']}
    preview = await endpoints['POST']('local-only',request(body),user)
    assert preview['applied'] is False and preview['aiCalls'] == 0
    collection.update_one.assert_not_called()
    applied = await endpoints['POST']('local-only',request({**body,'confirm':True,'previewId':preview['previewId']}),user)
    assert applied['confirmed'] and applied['aiCalls'] == 0
    query, update = collection.update_one.call_args.args
    assert query['userId'] == 'owner' and query['projectId'] is None
    assert query['storyboard'] == s['storyboard'] and query['config'] == s['config']
    assert set(update['$set']) == {'storyboard','comicApproval','generationBudgetApproval'}
    assert applied['storyboard']['slides'][1:] == s['storyboard']['slides'][1:]
    assert owned.call_args.args == ('local-only',user)


@pytest.mark.parametrize('change',[
    lambda s:s.update(projectId='existing'),
    lambda s:s.update(step='generating_course'),
    lambda s:s.update(generationPaidOperations=[{'kind':'image'}]),
    lambda s:s.update(generationBudgetApproval={'consumedAt':'past'}),
])
@pytest.mark.asyncio
async def test_existing_courses_and_started_generation_are_untouched(setup,change):
    s, collection, endpoints, _ = setup; change(s)
    with pytest.raises(HTTPException) as error:
        await endpoints['POST']('local-only',request({}),{'user_id':'owner'})
    assert error.value.status_code == 409
    collection.update_one.assert_not_called()


@pytest.mark.asyncio
async def test_stale_preview_and_concurrent_edit_cannot_overwrite(setup):
    s, collection, endpoints, _ = setup
    body = {'revision':comic.revision(s),'lessons':comic.specifications(s['storyboard'],s['config'])}
    preview = await endpoints['POST']('local-only',request(body),{'user_id':'owner'})
    with pytest.raises(HTTPException):
        await endpoints['POST']('local-only',request({**body,'revision':'stale'}),{'user_id':'owner'})
    collection.update_one.assert_not_called()
    collection.update_one.return_value = types.SimpleNamespace(matched_count=0)
    with pytest.raises(HTTPException) as error:
        await endpoints['POST']('local-only',request({**body,'confirm':True,'previewId':preview['previewId']}),{'user_id':'owner'})
    assert error.value.status_code == 409
