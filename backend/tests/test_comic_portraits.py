import base64
import copy
import json
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock
import zipfile

import httpx
import pytest
from fastapi import APIRouter, FastAPI, Request
from pymongo.errors import DuplicateKeyError

from services import comic_cast as cast, comic_course as comic, comic_portraits as portraits
from services.agent_generation_budget import PaidPlan, active_budget, reservation_update, revision
from services.agent_remaining_cost import configured_rates, quote
from tests.test_comic_cast import photo
from tests.test_comic_course import session

FX = {'available': True, 'rate': 5, 'asOfDate': '2026-12-27'}


class Jobs:
    def __init__(self): self.items = {}

    async def find_one(self, query, projection=None):
        doc = self.items.get(query['_id'])
        return copy.deepcopy(doc) if doc and all(doc.get(k) == v for k,v in query.items()) else None

    async def insert_one(self, doc):
        if doc['_id'] in self.items:
            raise DuplicateKeyError('existing')
        self.items[doc['_id']] = copy.deepcopy(doc)

    async def update_one(self, query, patch):
        if await self.find_one(query):
            self.items[query['_id']].update(patch['$set'])
            return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)


def draft():
    s = session()
    s['storyboard']['slides'] = s['storyboard']['slides'][:1]
    s['mediaConfig']['0']['type'] = 'ai_image'
    proposal = cast.CastPreviewRequest(characters=comic.options(s['config']).characters)
    photos = [cast.safe_photo(photo('blue')), cast.safe_photo(photo('white'))]
    document = {'revision':'test-source','people':[{'key':'lucas','name':'Lucas','photos':photos}]}
    return s, proposal, document


def row(s, data):
    return cast.preview(s, data, FX)['characters'][0]


@pytest.mark.asyncio
async def test_approved_portrait_request_only_runs_once_and_ref_changes_require_review(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    sender = AsyncMock(return_value=photo('orange', 'PNG'))
    monkeypatch.setattr(portraits, 'generate_editor_image', sender)
    jobs=Jobs()
    s, proposal, stored = draft()
    snapshot = copy.deepcopy(s)
    estimate = row(stored, proposal)
    with pytest.raises(cast.CastError, match='Aprovação não encontrada'):
        await portraits.reserve(jobs, s, stored, 'missing')
    with pytest.raises(cast.CastError, match='autorização'):
        await portraits.approve(jobs, s, stored, proposal, FX, 'Lucas', estimate['quoteId'], '.83', False)
    with pytest.raises(cast.CastError, match='limite'):
        await portraits.approve(jobs, s, stored, proposal, FX, 'Lucas', estimate['quoteId'], '.82', True)
    with pytest.raises(cast.CastConflict):
        await portraits.approve(jobs, s, stored, proposal, dict(FX, rate=6), 'Lucas', estimate['quoteId'], '.83', True)
    ready = await portraits.approve(jobs, s, stored, proposal, FX, 'Lucas', estimate['quoteId'], '.83', True)
    assert ready['status'] == 'approved' and sender.await_count == 0 and s == snapshot
    remaining = await portraits.remaining_quote(jobs, s, stored, proposal, cast.preview(stored, proposal, FX))
    assert remaining['portraitCount'] == 0 and remaining['estimatedBrl'] is None
    assert remaining['characters'][0]['existingPortrait']['id'] == ready['id']
    with pytest.raises(cast.CastConflict):
        await portraits.reserve(jobs, s, {}, ready['id'])
    with pytest.raises(cast.CastError, match='Aprovação não encontrada'):
        await portraits.reserve(jobs, {**s, 'userId':'other'}, stored, ready['id'])
    state, work = await portraits.reserve(jobs, s, stored, ready['id'])
    assert state['status'] == 'sending' and work
    state, repeat = await portraits.reserve(jobs, s, stored, ready['id'])
    assert state['status'] == 'sending' and repeat is None
    await portraits.render_portrait(jobs, *work)
    sender.assert_awaited_once()
    assert len(sender.call_args.kwargs['references']) == 2
    result = jobs.items[ready['id']]
    assert result['status']=='ready' and result['data'] not in work[1]
    assert sha256(result['data']).hexdigest() == result['digest']
    state, repeat = await portraits.reserve(jobs, s, stored, ready['id'])
    assert state['status']=='ready' and not state['inUse'] and repeat is None
    assert not portraits.bindings(s)
    s['comicPortraits']=[{'id':ready['id'],'character':result['character'],'digest':result['digest']}]
    assert (await portraits.load_bindings(jobs,s)) == {'Lucas':result['data']}
    assert portraits.public_status(result,s)['inUse']


@pytest.mark.asyncio
async def test_ambiguous_portrait_is_not_retried(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    sender = AsyncMock(side_effect=TimeoutError('private'))
    monkeypatch.setattr(portraits,'generate_editor_image',sender)
    jobs = Jobs()
    s, proposal, stored = draft()
    approved = await portraits.approve(jobs,s,stored,proposal,FX,'Lucas',row(stored,proposal)['quoteId'],'.83',True)
    _, work = await portraits.reserve(jobs,s,stored,approved['id'])
    await portraits.render_portrait(jobs,*work)
    sender.assert_awaited_once()
    state, retry = await portraits.reserve(jobs,s,stored,approved['id'])
    assert state['status']=='unconfirmed' and retry is None
    assert 'private' not in str(jobs.items)


@pytest.mark.asyncio
async def test_routes_require_ready_image_before_reuse_and_do_not_charge_on_approval(monkeypatch):
    from routes import comic_cast as route
    from routes.auth import require_agent_access
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    s, proposal, document = draft()
    s['generationBudgetApproval']={'id':'old-quote'}
    async def session_lookup(match, projection):
        return copy.deepcopy(s) if match=={'id':s['id'],'userId':s['userId']} else None
    async def update_session(match, patch):
        assert match['userId']==s['userId'] and match['projectId'] is None and match['generationBudgetApproval.consumedAt'] is None
        assert set(patch['$set'])=={'comicPortraits','generationBudgetApproval'}
        s.update(patch['$set'])
        return SimpleNamespace(matched_count=1)
    jobs=Jobs()
    db=SimpleNamespace(agent_sessions=SimpleNamespace(find_one=session_lookup,update_one=update_session),
                       agent_comic_cast_photos=SimpleNamespace(find_one=AsyncMock(return_value=document)),
                       agent_comic_portraits=jobs)
    monkeypatch.setattr(route,'db',db)
    monkeypatch.setattr(route,'usd_brl_reference',AsyncMock(return_value=FX))
    send=AsyncMock(return_value=photo('green','PNG'))
    monkeypatch.setattr(portraits,'generate_editor_image',send)
    app=FastAPI()
    router=APIRouter()
    route.register(router)
    app.include_router(router)
    async def user(request:Request):
        return {'user_id':request.headers.get('X-Test-Identity','owner')}
    app.dependency_overrides[require_agent_access]=user
    root=f"/agent/sessions/{s['id']}/comic-cast/portraits"
    storyboard=copy.deepcopy(s['storyboard'])
    body={**proposal.model_dump(),'name':'Lucas','quoteId':row(document,proposal)['quoteId'],
          'ceilingBrl':'0.83','consentToSend':True}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        response=await client.post(root+'/approve',json=body)
        assert response.status_code==200,response.text
        job=response.json()
        assert job['status']=='approved' and not send.await_count and s['generationBudgetApproval']
        url=root+'/'+job['id']
        assert (await client.post(url+'/use')).status_code==409
        assert (await client.post(url+'/generate',headers={'X-Test-Identity':'intruder'})).status_code==404
        assert (await client.post(url+'/generate')).json()['status']=='sending'
        assert (await client.post(url+'/generate')).json()['status']=='ready'
        send.assert_awaited_once()
        assert not s.get('comicPortraits')
        assert (await client.get(url+'/image')).headers['cache-control']=='private, no-store'
        assert (await client.post(url+'/use')).json()['inUse']
        assert s['generationBudgetApproval'] is None and s['storyboard']==storyboard
        assert (await client.delete(url+'/use')).json()['inUse'] is False
        assert s['comicPortraits']==[] and s['storyboard']==storyboard


@pytest.mark.asyncio
async def test_hq_quote_and_exports_use_only_approved_portrait_in_its_panel(monkeypatch, tmp_path):
    from services import ai_agent
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    s, proposal, stored = draft()
    picture=cast.safe_photo(photo('orange'))['data']
    binding={'id':'art','character':proposal.characters[0].model_dump(),'digest':sha256(picture).hexdigest()}
    rates=configured_rates({'GEMINI_API_KEY':'test','OPENAI_API_KEY':'test'})
    baseline=quote(s,FX,rates)
    assert 'comicPortraitPanels' not in baseline and portraits.PANEL_KIND not in baseline['pricing']
    old_revision=revision(s)
    s['comicPortraits']=[binding]
    assert revision(s)!=old_revision
    estimate=quote(s,FX,rates)
    assert estimate['complete'] and estimate['comicPortraitPanels']==1
    assert {i['kind']:i['quantity'] for i in estimate['items'] if i['quantity']}=={
        'content_image':1, portraits.PANEL_KIND:1}
    assert not quote(s,FX,configured_rates({'OPENAI_API_KEY':'test'}))['complete']
    ledger_events=[]
    approval={'id':'mock', 'revision':revision(s), 'quote':estimate,'ceilingBrl':estimate['estimatedBrl'],
              'ledgerVersion':2,'approvedBy':s['userId']}
    paid=PaidPlan(approval,ledger_events.append)
    generated=AsyncMock(return_value=photo('brown','PNG'))
    legacy=AsyncMock(return_value='/api/projects/fixture/assets/ordinary.png')
    persist=AsyncMock(return_value='/api/projects/fixture/assets/ref-panel.png')
    monkeypatch.setattr(portraits,'generate_editor_image',generated)
    monkeypatch.setattr(ai_agent,'_fetch_stock_image',legacy)
    monkeypatch.setattr(ai_agent,'_persist_generated_image',persist)
    monkeypatch.setattr(ai_agent,'_get_motor_db',AsyncMock(return_value=None))
    before=copy.deepcopy(s)
    token=active_budget.set(paid)
    try:
        course=await ai_agent.generate_course_from_storyboard(s['id'],s['storyboard'],s['config'],
            project_dir=str(tmp_path),project_id='fixture',media_config=s['mediaConfig'],comic_portraits={'Lucas':picture})
    finally:
        active_budget.reset(token)
    assert s==before
    generated.assert_awaited_once()
    refs=generated.call_args.kwargs['references']
    assert len(refs)==1 and 'Lucas' in refs[0][0] and refs[0][1]==picture
    assert generated.call_args.kwargs['aspect_ratio']=='3:2'
    assert refs[0][1] not in [p['data'] for p in stored['people'][0]['photos']]
    legacy.assert_awaited_once()
    assert 'Dani conversa' in legacy.call_args.args[0]
    assert ledger_events[0]['kind']==portraits.PANEL_KIND and ledger_events[0]['operation']=='comic-panel:c:0'
    where, update = reservation_update(s['id'],approval,ledger_events[0])
    assert where['generationBudgetApproval.ledgerCalls.comic_panel_image']==0
    assert update['$inc']['generationBudgetApproval.ledgerUnits.comic_panel_image']==1
    p={'id':'fixture','name':'HQ teste','enableVlibras':False,'course':course}
    assets=tmp_path/'fixture'/'assets'; assets.mkdir(parents=True)
    for name in ('ref-panel.png','ordinary.png'):
        (assets/name).write_bytes(photo('brown','PNG'))
    html=await generate_standalone_html(p,str(assets))
    archive=export_scorm_package(Project(**p),str(tmp_path),str(tmp_path))
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        exported=z.read('course.json').decode('utf-8')
    for private in [picture, *(p['data'] for p in stored['people'][0]['photos'])]:
        encoded=base64.b64encode(private).decode('ascii')
        assert encoded not in html and encoded not in exported
    assert any(n.endswith('ref-panel.png') for n in names) or any('comic_' in n for n in names)
    assert 'comicPortraits' not in html and 'comicPortraits' not in exported


@pytest.mark.asyncio
async def test_provider_request_pairs_labels_and_images_without_retry(monkeypatch):
    from services import editor_gemini_image as gemini
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    sent=[]
    output=photo('pink','PNG')
    def capture(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200,json={'candidates':[{'content':{'parts':[
            {'inlineData':{'mimeType':'image/png','data':base64.b64encode(output).decode()}}
        ]}}]})
    monkeypatch.setattr(gemini,'_image_client',lambda:httpx.AsyncClient(transport=httpx.MockTransport(capture)))
    one=cast.safe_photo(photo('blue'))['data']
    two=cast.safe_photo(photo('white'))['data']
    assert await gemini.generate_editor_image('Um quadro fictício',references=[('Ana',one),('Beto',two)])==output
    assert len(sent)==1
    parts=sent[0]['contents'][0]['parts']
    assert [parts[i]['text'] for i in (1,3)]==['Ana','Beto']
    assert [base64.b64decode(parts[i]['inlineData']['data']) for i in (2,4)]==[one,two]
