import copy,hashlib,json,sys,types
from datetime import timedelta
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter,HTTPException,Response
from services import storyboard_partial_diagnostic as service
from services.storyboard_jobs import input_fingerprint,utcnow
from tests.test_storyboard_partial import sample


class Collection:
    def __init__(self,docs=()):
        self.docs={d['_id']:copy.deepcopy(d) for d in docs};self.writes=[]
    async def find_one(self,query,*args):
        for d in self.docs.values():
            if all(d.get(k)==v for k,v in query.items()):return copy.deepcopy(d)
    async def update_one(self,query,update,upsert=False):
        self.writes.append((copy.deepcopy(query),copy.deepcopy(update)))
        assert set(update)=={'$setOnInsert'}
        if query['_id'] not in self.docs:self.docs[query['_id']]={'_id':query['_id'],**copy.deepcopy(update['$setOnInsert'])}
        return types.SimpleNamespace(matched_count=1)


@pytest.fixture
def saved():
    source,raw_slides,config=sample()
    source+= [dict(s,id=str(int(s['id'])+4)) for s in source]
    s={'id':'draft','userId':'owner','contentText':'Fonte','config':config,'step':'storyboarding',
       'structure':{'modules':[{'title':'M','slides':source}]}}
    fp=input_fingerprint(s['contentText'],s['structure'],config)
    key=lambda i:hashlib.sha256(('draft:'+fp+':'+str(i)).encode()).hexdigest()
    first=raw_slides+[dict(raw_slides[0],id='3')]
    remaining=[dict(raw_slides[1],id=str(i)) for i in range(4,8)]
    op=lambda i:hashlib.sha256(f'{i}:single-text-stage'.encode()).hexdigest()
    approval={'id':'a'*36,'ownerId':'owner','fingerprint':fp,'consumedAt':'then','ceilingBrl':'20.47',
      'reservedCalls':2,'reservedMicroUsd':650000,'quote':{'exchange':{'rate':5.7256}},
      'operations':[op(1),op(2)],'dispatches':[{'batch':i,'operation':op(i)} for i in (1,2)],
      'remainingPlan':[{'batch':1,'missingIds':['3']},{'batch':2,'missingIds':None}]}
    s['partialStoryboardApproval']=approval
    complete={'_id':key(1),'sessionId':'draft','sourceIds':[str(i) for i in range(4)],'slides':first}
    suffix=hashlib.sha256(json.dumps([str(i) for i in range(4,8)]).encode()).hexdigest()
    fragment={'_id':key(2)+':remaining:'+suffix,'sessionId':'draft','sourceIds':[str(i) for i in range(4,8)],'response':json.dumps({'slides':remaining})}
    dispatch={'_id':approval['id']+':'+op(2),'sessionId':'draft','ownerId':'owner','approvalId':approval['id'],'operation':op(2),'response':fragment['response']}
    run={'_id':'draft','runId':'run','fingerprint':fp,'cacheKey':fp,'status':'running','leaseUntil':utcnow()-timedelta(minutes=5)}
    db=types.SimpleNamespace(agent_sessions=Collection([dict(s,_id='draft')]),agent_storyboard_runs=Collection([run]),
        agent_storyboard_batches=Collection([complete,fragment]),agent_storyboard_dispatches=Collection([dispatch]))
    return db,s,complete,fragment,dispatch,key(2)


@pytest.mark.asyncio
async def test_diagnostic_reads_fragment_and_dispatch_no_writes_and_no_quote_replacement(saved):
    db,s,complete,fragment,dispatch,key=saved;before=copy.deepcopy(s)
    report=await service.inspect(db,s)
    assert report['savedSlides']==4 and report['recoverableSlides']==4 and not report['run']['active']
    assert report['reservedCalls']==2 and report['reservedBrl']=='3.73' and report['ceilingBrl']=='20.47'
    assert report['rows'][1]['responseSources']==['fragment','dispatch'] and report['rows'][1]['canComplete']
    assert report['aiCalls']==0 and s==before
    assert all(not c.writes for c in vars(db).values())


@pytest.mark.asyncio
async def test_recovery_only_promotes_complete_received_slides_and_keeps_original_costs(saved):
    db,s,complete,fragment,dispatch,key=saved;before=copy.deepcopy(db.agent_sessions.docs)
    report=await service.inspect(db,s)
    result=await service.recover(db,s,report['revision'],True)
    assert result['recoveredSlides']==4 and result['completedBatches']==1 and result['aiCalls']==0
    assert db.agent_storyboard_batches.docs[complete['_id']]==complete
    assert db.agent_storyboard_batches.docs[fragment['_id']]==fragment
    assert db.agent_storyboard_dispatches.docs[dispatch['_id']]==dispatch
    assert db.agent_sessions.docs==before and not db.agent_sessions.writes and not db.agent_storyboard_runs.writes
    after=await service.inspect(db,s)
    assert after['savedSlides']==8 and after['recoverableSlides']==0
    again=await service.recover(db,s,after['revision'],True)
    assert again['recoveredSlides']==0 and len(db.agent_storyboard_batches.docs)==4


@pytest.mark.asyncio
async def test_dispatch_only_response_can_be_recovered_without_new_provider(saved):
    db,s,complete,fragment,dispatch,key=saved
    db.agent_storyboard_batches.docs.pop(fragment['_id'])
    report=await service.inspect(db,s)
    assert report['rows'][1]['responseSources']==['dispatch']
    assert (await service.recover(db,s,report['revision'],True))['recoveredSlides']==4


@pytest.mark.asyncio
async def test_partial_valid_subset_is_not_marked_complete_or_filled(saved):
    db,s,complete,fragment,dispatch,key=saved
    value=json.loads(fragment['response']);value['slides'].pop();raw=json.dumps(value)
    db.agent_storyboard_batches.docs[fragment['_id']]['response']=raw
    db.agent_storyboard_dispatches.docs[dispatch['_id']]['response']=raw
    report=await service.inspect(db,s)
    assert report['recoverableSlides']==3 and not report['rows'][1]['canComplete']
    assert (await service.recover(db,s,report['revision'],True))['completedBatches']==0
    assert key not in db.agent_storyboard_batches.docs


@pytest.mark.asyncio
async def test_absent_or_conflicting_response_never_invented_or_replaced(saved):
    db,s,complete,fragment,dispatch,key=saved
    db.agent_storyboard_batches.docs[fragment['_id']]['response']='{"slides":[]}'
    report=await service.inspect(db,s)
    assert report['rows'][1]['status']=='review' and report['recoverableSlides']==0
    db.agent_storyboard_batches.docs.pop(fragment['_id']);db.agent_storyboard_dispatches.docs.clear()
    report=await service.inspect(db,s)
    assert report['reservedWithoutResponse']==1 and report['rows'][1]['status']=='reserved_without_response'
    assert (await service.recover(db,s,report['revision'],True))['recoveredSlides']==0
    assert not db.agent_storyboard_batches.writes


@pytest.mark.asyncio
async def test_live_lease_stale_confirmation_and_changed_draft_block_all_writes(saved):
    db,s,complete,fragment,dispatch,key=saved
    report=await service.inspect(db,s)
    for revision,confirm in [('stale',True),(report['revision'],False)]:
        with pytest.raises(ValueError):await service.recover(db,s,revision,confirm)
    db.agent_storyboard_runs.docs['draft']['leaseUntil']=utcnow()+timedelta(minutes=2)
    report=await service.inspect(db,s)
    with pytest.raises(ValueError,match='ativa'):await service.recover(db,s,report['revision'],True)
    db.agent_storyboard_runs.docs['draft']['leaseUntil']=utcnow()-timedelta(minutes=2)
    report=await service.inspect(db,s);db.agent_sessions.docs['draft']['config']={}
    with pytest.raises(ValueError,match='mudou'):await service.recover(db,s,report['revision'],True)
    assert all(not c.writes for c in vars(db).values())


@pytest.mark.asyncio
async def test_authenticated_owner_only_and_no_store_header(saved,monkeypatch):
    db,s,*_=saved
    import routes.storyboard_partial_diagnostic as route
    owned=AsyncMock(return_value=s)
    monkeypatch.setitem(sys.modules,'routes.agent',types.SimpleNamespace(_owned_diagnostic_session=owned))
    monkeypatch.setattr(route,'db',db)
    router=APIRouter();inspect,recover=route.register(router)
    with pytest.raises(HTTPException) as exc:await inspect('draft',Response(),{'user_id':'other'})
    assert exc.value.status_code==403
    response=Response();report=await inspect('draft',response,{'user_id':'owner'})
    assert response.headers['Cache-Control']=='no-store' and report['savedSlides']==4
    assert all(any(d.call==route.require_agent_access for d in r.dependant.dependencies) for r in router.routes)


def test_tutor_documents_no_calls_or_original_mutations():
    from services.creator_guide import GUIDE
    text=' '.join(next(v for v in GUIDE if v['id']=='storyboard-partial-diagnostic')['steps'])
    assert 'não comprova progresso' in text and 'sem reserva ativa' in text and 'Não inicia geração' in text
