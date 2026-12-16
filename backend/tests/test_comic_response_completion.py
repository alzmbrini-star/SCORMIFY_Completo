import copy,hashlib,json,sys,types
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter,HTTPException
from services import comic_course as comic
from services.storyboard_jobs import input_fingerprint
from tests.test_comic_course import lesson,session
from tests.test_comic_review_routes import request


def original():
    return {'slides':[{'id':'valid','type':'content','title':'Recebido válido','comicLesson':lesson(),
        'elements':[{'content':'<p>Buscar informações antes de concluir permite entender o contexto e combinar um próximo passo claro com a outra pessoa.</p>'}]},
        {'id':'missing','type':'content','title':'Introdução','elements':[{'content':'<p>Este módulo apresenta situações de trabalho onde a empatia permite distinguir observação de julgamento e negociar uma solução adequada.</p>'}],
         'narrationScript':'Roteiro recebido preservado','quizQuestions':[]}]}


def test_author_only_adds_missing_contract_keeps_every_received_field():
    value=original();raw=json.dumps(value);source=[{'id':s['id'],'type':'content'} for s in value['slides']]
    proposal=comic.complete_missing_response(raw,source,session()['config'],{'missing':lesson()})
    parsed=json.loads(proposal)
    assert parsed['slides'][0]==value['slides'][0]
    assert {k:v for k,v in parsed['slides'][1].items() if k!='comicLesson'}==value['slides'][1]
    for edits in ({'valid':lesson()},{'missing':lesson(),'valid':lesson()},{}):
        with pytest.raises(ValueError):comic.complete_missing_response(raw,source,session()['config'],edits)
    saved={'sourceIds':['valid','missing'],'response':raw,'comicRepair':{'version':1,'sourceIds':['valid','missing'],
        'sourceDigest':comic.digest(raw),'response':proposal}}
    assert comic.candidate_response(saved)==proposal and saved['response']==raw
    saved['comicRepair']['sourceDigest']='mismatch'
    assert comic.candidate_response(saved)==raw


@pytest.fixture
def completion(monkeypatch):
    import routes.comic_course as route
    s={'id':'draft','userId':'owner','step':'structured','config':session()['config'],'contentText':'Empatia',
       'structure':{'modules':[{'title':'M','slides':[{'id':'valid','type':'content','title':'Válido'},{'id':'missing','type':'content','title':'Introdução'}]}]}}
    fingerprint=input_fingerprint(s['contentText'],s['structure'],s['config'])
    key=hashlib.sha256(('draft:'+fingerprint+':1').encode()).hexdigest()+':candidate'
    candidate={'_id':key,'sessionId':'draft','sourceIds':['valid','missing'],'response':json.dumps(original())}
    owned=AsyncMock(side_effect=lambda ident,user:copy.deepcopy(s))
    monkeypatch.setitem(sys.modules,'routes.agent',types.SimpleNamespace(_owned_diagnostic_session=owned))
    async def write(query,update):
        candidate.update(copy.deepcopy(update['$set']));return types.SimpleNamespace(matched_count=1)
    batches=types.SimpleNamespace(find_one=AsyncMock(side_effect=lambda *a:copy.deepcopy(candidate)),update_one=AsyncMock(side_effect=write))
    runs=types.SimpleNamespace(find_one=AsyncMock(return_value={}))
    monkeypatch.setattr(route,'db',types.SimpleNamespace(agent_storyboard_batches=batches,agent_storyboard_runs=runs))
    router=APIRouter();route.register(router)
    endpoint=next(r.endpoint for r in router.routes if r.path.endswith('/comic-response-review/{batch_number}'))
    body={'fingerprint':fingerprint,'sourceDigest':comic.digest(candidate['response']),'lessons':{'missing':lesson()}}
    return s,candidate,batches,runs,endpoint,body


@pytest.mark.asyncio
async def test_preview_confirm_and_idempotent_write_preserve_original_and_costs(completion):
    s,candidate,batches,runs,endpoint,body=completion;raw=candidate['response'];before=copy.deepcopy(s)
    preview=await endpoint('draft',1,request(body),{'user_id':'owner'})
    assert preview['aiCalls']==0 and preview['applied'] is False
    batches.update_one.assert_not_called()
    confirmed={**body,'confirm':True,'previewId':preview['previewId']}
    result=await endpoint('draft',1,request(confirmed),{'user_id':'owner'})
    assert result['originalPreserved'] and candidate['response']==raw and s==before
    query,update=batches.update_one.call_args.args
    assert query['response']==raw and set(update['$set'])=={'comicRepair'}
    again=await endpoint('draft',1,request(confirmed),{'user_id':'owner'})
    assert again['alreadySaved'] and batches.update_one.await_count==1


@pytest.mark.parametrize('change',[
    lambda s:s.update(projectId='existing'),lambda s:s.update(step='storyboarding'),
    lambda s:s['config'].update(visualCourseMode='standard')])
@pytest.mark.asyncio
async def test_existing_courses_active_or_non_hq_sessions_are_blocked(completion,change):
    s,candidate,batches,runs,endpoint,body=completion;change(s)
    with pytest.raises(HTTPException):await endpoint('draft',1,request(body),{'user_id':'owner'})
    batches.update_one.assert_not_called()


@pytest.mark.asyncio
async def test_stale_fingerprint_response_and_unpreviewed_confirm_never_write(completion):
    s,candidate,batches,runs,endpoint,body=completion
    for delta in ({'fingerprint':'old'},{'sourceDigest':'old'},{'confirm':True,'previewId':'old'}):
        with pytest.raises(HTTPException):await endpoint('draft',1,request({**body,**delta}),{'user_id':'owner'})
    batches.update_one.assert_not_called()


@pytest.mark.asyncio
async def test_checkpoint_uses_completion_only_when_bound_to_original_response():
    from test_storyboard_recovery import Database
    from services.storyboard_jobs import BatchStore,acquire_run
    db=Database();store=BatchStore(db,'draft',acquire_run(db,'draft','fingerprint'))
    source=[{'id':'valid','type':'content'},{'id':'missing','type':'content'}]
    raw=json.dumps(original());await store.save_candidate(1,source,raw)
    proposed=comic.complete_missing_response(raw,source,session()['config'],{'missing':lesson()})
    record=next(d for d in db.agent_storyboard_batches.docs.values() if d.get('response'))
    record['comicRepair']={'version':1,'sourceDigest':comic.digest(raw),'sourceIds':['valid','missing'],'response':proposed}
    assert await store.load_candidate(1,source)==proposed
    assert record['response']==raw
    await store.save_candidate(1,source,'unwanted replacement')
    assert record['response']==raw
    store.finish('failed')
