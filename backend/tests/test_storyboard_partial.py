import copy,hashlib,json,sys,types
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter,HTTPException
from services.storyboard_partial import inspect_partial,confirmed_recovery
from services.comic_course import digest
from services.storyboard_jobs import input_fingerprint
from tests.test_comic_course import lesson
from tests.test_comic_review_routes import request


def sample():
    source=[{'id':str(i),'type':'content','title':'Tela '+str(i)} for i in range(4)]
    rows=[dict(s,comicLesson=lesson(),elements=[{'type':'text','content':'<p>Buscar informações antes de concluir permite entender o contexto e combinar um próximo passo claro com a outra pessoa.</p>'}]) for s in source[:3]]
    return source,rows,{'visualCourseMode':'comic_course'}


def test_partial_salvage_is_exact_and_does_not_relax_complete_decoder():
    from services.storyboard_batches import decode_batch
    source,rows,config=sample();raw=json.dumps({'slides':rows});before=copy.deepcopy(rows)
    result=inspect_partial(raw,source,config)
    assert result['slides']==rows and rows==before
    assert (result['recoveredSlides'],result['missingSlides'],result['reviewSlides'])==(3,1,0)
    with pytest.raises(ValueError):decode_batch(raw,source)
    snapshot={'fingerprint':'fp','snapshot':result,'previewId':digest({'fingerprint':'fp','snapshot':result})}
    candidate={'response':raw,'partialRecovery':snapshot}
    assert confirmed_recovery(candidate,source,config,'fp')==result
    with pytest.raises(ValueError):confirmed_recovery(candidate,source,config,'other')


@pytest.mark.parametrize('change',[
    lambda rows:rows.append(copy.deepcopy(rows[0])),
    lambda rows:rows[0].update(id='foreign'),lambda rows:rows[0].pop('id')])
def test_ambiguous_or_foreign_ids_are_not_guessed(change):
    source,rows,config=sample();change(rows)
    with pytest.raises(ValueError):inspect_partial(json.dumps({'slides':rows}),source,config)


@pytest.mark.parametrize('raw',['{"slides":[','{"slides":[]} trailing','null','{"slides":null}'])
def test_bad_or_truncated_json_not_repaired(raw):
    with pytest.raises(ValueError):inspect_partial(raw,sample()[0],{})


def test_invalid_received_content_is_not_relabelled_missing_or_recovered():
    source,rows,config=sample();rows[0].pop('comicLesson');rows[1]['type']='quiz'
    result=inspect_partial(json.dumps({'slides':rows}),source,config)
    assert (result['recoveredSlides'],result['reviewSlides'],result['missingSlides'])==(1,2,1)
    assert result['rows'][0]['received']==rows[0]


def test_scenario_contract_inside_element_is_read_exactly_without_rewriting():
    source=[{'id':'scenario','type':'scenario','title':'Caso'}]
    item={'id':'scenario','type':'scenario','elements':[{'type':'scenario','scenarioTheme':'Aplicação prática',
          'scenarioObjectives':'Exercitar os conceitos','scenarioAudience':'Gestores'}]}
    before=copy.deepcopy(item)
    result=inspect_partial(json.dumps({'slides':[item]}),source,{})
    assert result['slides']==[before] and item==before and result['recoveredSlides']==1
    item['scenarioTheme']='Outro tema'
    assert inspect_partial(json.dumps({'slides':[item]}),source,{})['reviewSlides']==1


@pytest.fixture
def endpoint(monkeypatch):
    import routes.comic_course as route
    source,rows,config=sample()
    s={'id':'draft','userId':'owner','step':'structured','config':config,'contentText':'Fonte',
       'structure':{'modules':[{'title':'M','slides':source}]},'pilot':{'parentSessionId':'untouched'}}
    fp=input_fingerprint(s['contentText'],s['structure'],config)
    key=hashlib.sha256(('draft:'+fp+':1').encode()).hexdigest()+':candidate'
    candidate={'_id':key,'sessionId':'draft','sourceIds':[v['id'] for v in source],'response':json.dumps({'slides':rows})}
    owned=AsyncMock(side_effect=lambda *a:copy.deepcopy(s))
    monkeypatch.setitem(sys.modules,'routes.agent',types.SimpleNamespace(_owned_diagnostic_session=owned))
    async def write(query,update):
        candidate.update(copy.deepcopy(update['$set']));return types.SimpleNamespace(matched_count=1)
    batches=types.SimpleNamespace(find_one=AsyncMock(side_effect=lambda *a:copy.deepcopy(candidate)),update_one=AsyncMock(side_effect=write))
    runs=types.SimpleNamespace(find_one=AsyncMock(return_value={}))
    monkeypatch.setattr(route,'db',types.SimpleNamespace(agent_storyboard_batches=batches,agent_storyboard_runs=runs))
    router=APIRouter();route.register(router)
    handler=next(r.endpoint for r in router.routes if 'recover-partial-storyboard' in r.path)
    return handler,s,candidate,batches,runs,{'fingerprint':fp,'sourceDigest':digest(candidate['response'])},owned


@pytest.mark.asyncio
async def test_preview_confirm_idempotency_only_annotation_no_draft_or_approval_write(endpoint):
    handler,s,candidate,batches,runs,body,owned=endpoint
    before=copy.deepcopy(s);raw=candidate['response']
    preview=await handler('draft',1,request(body),{'user_id':'owner'})
    assert preview['snapshot']['recoveredSlides']==3 and preview['aiCalls']==0
    batches.update_one.assert_not_called()
    confirmed={**body,'confirm':True,'previewId':preview['previewId']}
    result=await handler('draft',1,request(confirmed),{'user_id':'owner'})
    assert result['originalPreserved'] and result['draftPreserved'] and s==before and candidate['response']==raw
    query,update=batches.update_one.call_args.args
    assert set(update['$set'])=={'partialRecovery'} and query['response']==raw
    result=await handler('draft',1,request(confirmed),{'user_id':'owner'})
    assert result['alreadySaved'] and batches.update_one.await_count==1


@pytest.mark.parametrize('delta',[{'fingerprint':'stale'},{'sourceDigest':'stale'},{'confirm':True,'previewId':'fake'}])
@pytest.mark.asyncio
async def test_stale_unpreviewed_request_never_writes(endpoint,delta):
    handler,s,candidate,batches,runs,body,owned=endpoint
    with pytest.raises(HTTPException):await handler('draft',1,request({**body,**delta}),{'user_id':'owner'})
    batches.update_one.assert_not_called()


@pytest.mark.asyncio
async def test_owner_active_lease_existing_course_and_race_block(endpoint):
    handler,s,candidate,batches,runs,body,owned=endpoint
    owned.side_effect=HTTPException(403,'negado')
    with pytest.raises(HTTPException):await handler('draft',1,request(body),{'user_id':'other'})
    batches.find_one.assert_not_called()
    owned.side_effect=lambda *a:copy.deepcopy(s)
    s['projectId']='course'
    with pytest.raises(HTTPException):await handler('draft',1,request(body),{'user_id':'owner'})
    s.pop('projectId')
    from datetime import timedelta
    from services.storyboard_jobs import utcnow
    runs.find_one.return_value={'status':'running','leaseUntil':utcnow()+timedelta(seconds=60)}
    with pytest.raises(HTTPException):await handler('draft',1,request(body),{'user_id':'owner'})
    runs.find_one.return_value={}
    preview=await handler('draft',1,request(body),{'user_id':'owner'})
    owned.side_effect=[copy.deepcopy(s),dict(s,config={})]
    with pytest.raises(HTTPException):await handler('draft',1,request({**body,'confirm':True,'previewId':preview['previewId']}),{'user_id':'owner'})
    batches.update_one.assert_not_called()


@pytest.mark.asyncio
async def test_inventory_quotes_only_missing_ids_and_never_enables_partial_execution():
    from tests.test_storyboard_inventory import database,FX
    from services.storyboard_inventory import inventory
    source,rows,config=sample()
    s={'id':'draft','contentText':'Fonte','config':config,'structure':{'modules':[{'title':'M','slides':source}]}}
    fp=input_fingerprint(s['contentText'],s['structure'],config)
    key=hashlib.sha256(('draft:'+fp+':1').encode()).hexdigest()+':candidate'
    raw=json.dumps({'slides':rows});snapshot=inspect_partial(raw,source,config)
    doc={'_id':key,'sessionId':'draft','sourceIds':[r['id'] for r in source],'response':raw,
         'partialRecovery':{'fingerprint':fp,'snapshot':snapshot,'previewId':digest({'fingerprint':fp,'snapshot':snapshot})}}
    result=await inventory(database(s,{key:doc}),s,FX)
    assert result['recoveredSlides']==3 and result['reviewBatches']==0
    assert result['quote']['complete'] and result['quote']['maximumCalls']==1
    assert not result['quote']['executionSupported']
    assert result['quote']['dispatchPlan'][0]['partialSourceIds']==['3']
    rows[0].pop('comicLesson');raw=json.dumps({'slides':rows});snapshot=inspect_partial(raw,source,config)
    doc.update(response=raw,partialRecovery={'fingerprint':fp,'snapshot':snapshot,'previewId':digest({'fingerprint':fp,'snapshot':snapshot})})
    result=await inventory(database(s,{key:doc}),s,FX)
    assert not result['quote']['complete'] and result['quote']['brl'] is None
    assert result['quote']['maximumCalls']==1


def test_tutor_explains_partial_not_complete_and_no_paid_restart():
    from services.creator_guide import GUIDE
    text=' '.join(next(v for v in GUIDE if v['id']=='storyboard-partial-recovery')['steps'])
    assert 'registro privado separado' in text and 'retomada parcial permanece bloqueada' in text
