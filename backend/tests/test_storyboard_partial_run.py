import copy,json,sys,types
from decimal import Decimal
from unittest.mock import AsyncMock,Mock
import pytest
from fastapi import APIRouter,HTTPException
from services import storyboard_partial_run as service
from services.storyboard_partial import inspect_partial
from services.comic_course import digest
from services.storyboard_jobs import acquire_run,input_fingerprint,BatchStore
from services.agent_pilot_budget import active_pilot_budget
from tests.test_storyboard_partial import sample
from test_storyboard_recovery import Database


@pytest.fixture
def setup_run(monkeypatch):
    source,received,config=sample()
    extra=[dict(s,id=str(int(s['id'])+4)) for s in source]
    source+=extra
    s={'id':'draft','userId':'owner','step':'structured','contentText':'Fonte','config':config,
       'structure':{'modules':[{'title':'M','slides':source}]}}
    fp=input_fingerprint(s['contentText'],s['structure'],config)
    db=Database();run=acquire_run(db,'draft',fp);store=BatchStore(db,'draft',run)
    raw=json.dumps({'slides':received});snapshot=inspect_partial(raw,[dict(v,moduleName='M') for v in source[:4]],config)
    candidate={'_id':store._key(1)+':candidate','sessionId':'draft','sourceIds':[s['id'] for s in source[:4]],'response':raw,
        'partialRecovery':{'fingerprint':fp,'snapshot':snapshot,'previewId':digest({'fingerprint':fp,'snapshot':snapshot})}}
    db.agent_storyboard_batches.docs[candidate['_id']]=copy.deepcopy(candidate)
    approval={'id':'a'*36,'ownerId':'owner','fingerprint':fp,'ceilingBrl':'20.47','missingBatches':[1,2],
        'remainingPlan':[{'batch':1,'missingIds':['3'],'recoveryDigest':digest(raw)},{'batch':2,'missingIds':None}],
        'quote':{'maximumCalls':2,'exchange':{'rate':5.7256},'dispatchPlan':[
            {'batch':i,'maximumStages':1,'inputTokenCap':100000,'outputTokenCap':16000,'unitMicroUsd':325000} for i in (1,2)]}}
    events=[];monkeypatch.setattr(service,'callbacks',lambda *a,**k:(lambda op,meta:events.append(meta),lambda *a:None))
    monkeypatch.setattr(service,'lookup_callback',lambda *a:lambda *a:None)
    return s,received,db,run,approval,events,candidate


@pytest.mark.asyncio
async def test_generate_only_missing_ids_merge_exact_original_and_reuse_completed_without_sends(setup_run):
    s,received,db,run,approval,events,candidate=setup_run;before=copy.deepcopy(s)
    asked=[]
    async def generate(ident,text,fragment,config,checkpoint_store,pilot_scope,partial_fragment):
        flat=[v for m in fragment['modules'] for v in m['slides']]
        asked.extend(v['id'] for v in flat)
        budget=active_pilot_budget.get();budget.enter_batch(1,flat)
        budget.reserve('text','openai','gpt-4o',[{'content':'Somente faltantes'}],16000)
        slides=[dict(received[1],id=v['id'],title=v['title'],moduleName='M') for v in flat]
        await checkpoint_store.save_candidate(1,flat,json.dumps({'slides':slides}))
        return {'slides':slides}
    result=await service.assemble(db,s,run,approval,generate,AsyncMock())
    assert asked==['3','4','5','6','7'] and len(events)==2
    assert result['slides'][:3]==received and len(result['slides'])==8 and s==before
    assert db.agent_storyboard_batches.docs[candidate['_id']]==candidate
    assert any(':remaining:' in k for k in db.agent_storyboard_batches.docs)
    # A local read of finished checkpoints does not consume another send.
    result2=await service.assemble(db,s,run,approval,AsyncMock(side_effect=AssertionError('no new send')),AsyncMock())
    assert result2==result and len(events)==2


@pytest.mark.asyncio
async def test_wrong_response_or_received_candidate_never_replaced(setup_run):
    s,received,db,run,approval,events,candidate=setup_run
    call=AsyncMock(return_value={'slides':[dict(received[0],id='foreign')]})
    with pytest.raises(ValueError,match='IDs'):await service.assemble(db,s,run,approval,call,AsyncMock())
    assert db.agent_storyboard_batches.docs[candidate['_id']]==candidate
    db.agent_storyboard_batches.docs[candidate['_id']]['response']='changed'
    call.reset_mock()
    with pytest.raises(ValueError):await service.assemble(db,s,run,approval,call,AsyncMock())
    call.assert_not_called()


def test_budget_rejects_recovered_ids_and_same_stage_second_call():
    approval={'missingBatches':[1],'quote':{'dispatchPlan':[{'batch':1,'maximumStages':1,'inputTokenCap':1000,'outputTokenCap':16000,'unitMicroUsd':10}]}}
    b=service.RemainingBudget(approval,Mock(),Mock());b.outer_index=1;b.expected_ids=['missing']
    with pytest.raises(ValueError):b.enter_batch(1,[{'id':'recovered'}])
    b.record.assert_not_called()
    b=service.RemainingBudget(approval,Mock(),Mock());b.outer_index=1;b.expected_ids=['missing']
    b.enter_batch(1,[{'id':'missing'}]);b.reserve('one','openai','gpt-4o',[{'content':'text'}],100)
    with pytest.raises(ValueError):b.reserve('two','openai','gpt-4o',[{'content':'text'}],100)
    assert b.record.call_count==1


def test_callbacks_use_separate_approval_and_atomic_config_bound_reservation():
    from services.storyboard_spend import callbacks
    update=Mock(return_value=types.SimpleNamespace(matched_count=1))
    db=types.SimpleNamespace(agent_sessions=types.SimpleNamespace(update_one=update))
    a={'id':'id','ownerId':'u','ceilingBrl':'20.47','quote':{'maximumCalls':11,'exchange':{'rate':5.7256}}}
    record,_=callbacks(db,'draft',a,'run',{'original':True},'partialStoryboardApproval',{'mode':'hq'})
    record('unique',{'reservedMicroUsd':325000})
    query,change=update.call_args.args
    assert query['partialStoryboardApproval.operations']=={'$ne':'unique'} and query['config']=={'mode':'hq'}
    assert query['partialStoryboardApproval.reservedMicroUsd']['$lte']==int(Decimal('20.47')/Decimal('5.7256')*1000000)-325000
    assert all('pilotStoryboardApproval' not in k for k in change['$inc'])


@pytest.mark.asyncio
async def test_real_generator_allows_title_fragment_but_complete_course_hq_validation_stays(monkeypatch):
    from services import ai_agent
    from services.didactic_structuring import digest as scope_digest
    _,received,config=sample();slide=dict(received[0],type='title')
    structure={'modules':[{'title':'M','slides':[{'id':slide['id'],'type':'title','title':'Capa'}]}]}
    chat=types.SimpleNamespace(send_message=AsyncMock(return_value=json.dumps({'slides':[slide]})))
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:chat)
    scope={'structureHash':scope_digest(structure),'slideIds':[slide['id']]}
    result=await ai_agent.generate_storyboard('test','Fonte',structure,config,pilot_scope=scope,partial_fragment=True)
    assert len(result['slides'])==1 and chat.send_message.await_count==1


@pytest.mark.asyncio
async def test_approval_owner_stale_ceiling_and_existing_records_fail_before_write(monkeypatch):
    from routes import storyboard_partial_run as route,agent
    from services import storyboard_inventory,film_exchange
    owned=AsyncMock(return_value={'id':'draft','userId':'owner','step':'structured','config':{},'structure':{'modules':[]}})
    monkeypatch.setattr(agent,'_owned_diagnostic_session',owned);monkeypatch.setattr(route,'guard',lambda *a:None)
    report={'revision':'a'*64,'inputFingerprint':'fp','partialBatches':1,'rows':[
        {'batch':1,'status':'partial_saved','partialResponseDigest':'raw','partialReview':{'reviewSlides':0,'rows':[{'id':'missing','status':'missing'}]}}],
        'quote':{'complete':True,'brl':20.47}}
    monkeypatch.setattr(storyboard_inventory,'inventory',AsyncMock(return_value=report))
    monkeypatch.setattr(film_exchange,'usd_brl_reference',AsyncMock(return_value={}))
    update=AsyncMock(return_value=types.SimpleNamespace(matched_count=1))
    monkeypatch.setattr(route,'db',types.SimpleNamespace(agent_sessions=types.SimpleNamespace(update_one=update)))
    router=APIRouter();approve,start=route.register(router)
    for rev,cap in [('stale'.ljust(64,'x'),'20.47'),('a'*64,'20.46')]:
        with pytest.raises(HTTPException):await approve('draft',route.Approval(revision=rev,ceilingBrl=Decimal(cap),confirm=True),{'user_id':'owner'})
    update.assert_not_called()
    result=await approve('draft',route.Approval(revision='a'*64,ceilingBrl=Decimal('20.47'),confirm=True),{'user_id':'owner'})
    payload=update.call_args.args[1]['$set']['partialStoryboardApproval']
    assert payload['remainingPlan'][0]['missingIds']==['missing'] and result['generated'] is False
    saved=owned.return_value;saved['partialStoryboardApproval']={'id':'b'*36,'ownerId':'owner','consumedAt':'already'}
    result=await start('draft',route.Start(approvalId='b'*36),{'user_id':'owner'})
    assert result['status']=='already_consumed' and update.await_count==1
    with pytest.raises(HTTPException):await start('draft',route.Start(approvalId='b'*36),{'user_id':'other'})


def test_tutor_documents_missing_only_separate_costs_and_no_media():
    from services.creator_guide import GUIDE
    text=' '.join(next(v for v in GUIDE if v['id']=='storyboard-partial-execution')['steps'])
    assert 'IDs ausentes' in text and 'não inicia IA' in text and 'Não gera mídias' in text
