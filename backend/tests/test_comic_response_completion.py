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


def test_speaker_review_changes_only_unknown_name_in_the_saved_response():
    value=original(); value['checkpointMetadata']={'keep':'original'}
    config={'visualCourseMode':'comic_course','comicOptions':{'characters':[
        {'name':'André','role':'Aprende com o desafio','appearance':'Camisa azul'},
        {'name':'Milca','role':'Participa das decisões','appearance':'Cabelo solto e blusa verde'}]}}
    first,second=value['slides']; second['comicLesson']=lesson()
    for slide in (first,second):
        slide['comicLesson']['panels'][0]['dialogues'][0]['speaker']='André'
        slide['comicLesson']['panels'][1]['dialogues'][0]['speaker']='Milca'
    second['comicLesson']['panels'][1]['dialogues'][0]['speaker']='Dani'
    source=[{'id':s['id'],'type':'content','title':s['title']} for s in value['slides']]
    value['slides'].reverse()  # The original order is preserved in the derivative too.
    raw=json.dumps(value); rows=comic.inspect_saved_response(raw,source,config)
    assert rows[0]['valid'] and 'speakerIssues' not in rows[0]
    assert not rows[1]['valid'] and rows[1]['speakerOptions']==['André','Milca']
    assert rows[1]['speakerIssues']==[{'slideId':'missing','panel':1,'line':0,'originalSpeaker':'Dani','text':'Vamos combinar o prazo?'}]
    fix={'slideId':'missing','panel':1,'line':0,'speaker':'Milca'}
    repaired,changes=comic.correct_saved_speakers(raw,source,config,[fix])
    assert changes==[{**rows[1]['speakerIssues'][0],'speaker':'Milca'}]
    expected=copy.deepcopy(value);expected['slides'][0]['comicLesson']['panels'][1]['dialogues'][0]['speaker']='Milca'
    assert json.loads(repaired)==expected and json.loads(raw)==value
    assert all(r['valid'] for r in comic.inspect_saved_response(repaired,source,config))
    for invalid in ([],[fix,fix],[{**fix,'speaker':'Nome fora do elenco'}],[{**fix,'panel':0}],[{**fix,'line':False}],[{**fix,'text':'Substituir o conteúdo'}]):
        with pytest.raises(ValueError):comic.correct_saved_speakers(raw,source,config,invalid)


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
async def test_speaker_preview_and_save_leave_original_budget_and_linked_art_unchanged(completion):
    s,candidate,batches,runs,endpoint,body=completion
    s['storyboardSpendApproval']={'id':'approval','ceilingBrl':'32.48','reservedCalls':1,'reservedMicroUsd':220000,'consumedAt':'before'}
    s['comicPortraits']=[{'id':'approved-ref'}]
    value=original();invalid=lesson();invalid['panels'][0]['dialogues'][0]['speaker']='Fora do elenco'
    value['slides'][1]['comicLesson']=invalid; raw=json.dumps(value); candidate['response']=raw
    body={k:v for k,v in body.items() if k!='lessons'}
    body.update(sourceDigest=comic.digest(raw),speakerFixes=[{'slideId':'missing','panel':0,'line':0,'speaker':'Lucas'}])
    before=copy.deepcopy(s)
    with pytest.raises(HTTPException):await endpoint('draft',1,request(body),{'user_id':'another'})
    preview=await endpoint('draft',1,request(body),{'user_id':'owner'})
    assert not preview['applied'] and not preview['generated'] and preview['aiCalls']==0
    assert preview['speakerChanges'][0]['originalSpeaker']=='Fora do elenco'
    assert preview['speakerChanges'][0]['speaker']=='Lucas'
    assert candidate['response']==raw and s==before and not batches.update_one.called
    different={**body,'speakerFixes':[{**body['speakerFixes'][0],'speaker':'Dani'}]}
    with pytest.raises(HTTPException):await endpoint('draft',1,request({**different,'confirm':True,'previewId':preview['previewId']}),{'user_id':'owner'})
    assert not batches.update_one.called
    result=await endpoint('draft',1,request({**body,'confirm':True,'previewId':preview['previewId']}),{'user_id':'owner'})
    assert result['originalPreserved'] and result['aiCalls']==0 and candidate['response']==raw and s==before
    assert set(batches.update_one.call_args.args[1]['$set'])=={'comicRepair'}
    assert json.loads(comic.candidate_response(candidate))['slides'][1]['comicLesson']['panels'][0]['dialogues'][0]['speaker']=='Lucas'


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
