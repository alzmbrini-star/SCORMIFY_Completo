import copy,hashlib,json,sys,types
from datetime import timedelta
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter,HTTPException
from services import storyboard_flashcard_repair as service
from services.storyboard_jobs import input_fingerprint,utcnow
from services.storyboard_inventory import planned_batches
from tests.test_storyboard_partial import sample


class Collection:
    def __init__(self,docs=()):self.docs={d['_id']:copy.deepcopy(d) for d in docs};self.writes=[]
    def match(self,d,q):
        return all(d.get(k) in v['$in'] if isinstance(v,dict) and set(v)=={'$in'} else d.get(k)==v for k,v in q.items())
    async def find_one(self,q,*args):
        return next((copy.deepcopy(d) for d in self.docs.values() if self.match(d,q)),None)
    async def update_one(self,q,update,upsert=False):
        self.writes.append((copy.deepcopy(q),copy.deepcopy(update)))
        found=next((d for d in self.docs.values() if self.match(d,q)),None)
        if found is None and upsert and '$setOnInsert' in update:
            found={'_id':q['_id'],**copy.deepcopy(update['$setOnInsert'])};self.docs[q['_id']]=found
        elif found is not None and '$set' in update:found.update(copy.deepcopy(update['$set']))
        return types.SimpleNamespace(matched_count=int(found is not None))


@pytest.fixture
def setup():
    _,received,config=sample()
    source=[{'id':'c'+str(i),'title':'Tela '+str(i),'type':'content','sourceRefs':['SRC.'+str(i)],
             'sourceExcerpt':f'A fonte aprovada número {i} explica o planejamento, a aplicação e os cuidados deste conceito.'} for i in range(19)]
    fc={'id':'fc','title':'Revisão ativa','type':'flashcard','purpose':'Revisar o ensino anterior'}
    future=[dict(source[0],id='next'+str(i)) for i in range(18)]
    s={'id':'pilot','userId':'owner','step':'storyboarding','storyboardRunId':'run','config':config,
       'pilot':{'parentSessionId':'parent'},'contentText':'\n'.join(v['sourceExcerpt'] for v in source),
       'structure':{'modules':[{'title':'M','slides':source+[fc]+future}]}}
    fp=input_fingerprint(s['contentText'],s['structure'],config)
    _,batches=planned_batches(s['structure']);assert [len(b) for b in batches[:6]]==[4,4,4,4,3,1]
    key=lambda i:hashlib.sha256(('pilot:'+fp+':'+str(i)).encode()).hexdigest()
    docs=[]
    for i,batch in enumerate(batches[:5],1):
        docs.append({'_id':key(i),'sessionId':'pilot','sourceIds':[v['id'] for v in batch],
            'slides':[dict(copy.deepcopy(received[0]),id=v['id'],title=v['title']) for v in batch]})
    original=dict(fc,elements=[{'type':'html','htmlContent':'<div class="front">Qual o conceito recebido?</div><div class="back">Esta é a explicação recebida que deve ser preservada integralmente.</div>'}])
    raw=json.dumps({'slides':[original]})
    op=lambda i:hashlib.sha256(f'{i}:single-text-stage'.encode()).hexdigest()
    approval={'id':'a'*36,'ownerId':'owner','fingerprint':fp,'consumedAt':'before','ceilingBrl':'20.47',
        'reservedCalls':6,'reservedMicroUsd':1950000,'quote':{'exchange':{'rate':5.7256}},
        'operations':[op(i) for i in range(1,7)],'remainingPlan':[{'batch':i,'missingIds':None} for i in range(1,12)]}
    s['partialStoryboardApproval']=approval
    suffix=hashlib.sha256(json.dumps(['fc']).encode()).hexdigest()
    docs.append({'_id':key(6)+':remaining:'+suffix,'sessionId':'pilot','sourceIds':['fc'],'response':raw})
    dispatch={'_id':approval['id']+':'+op(6),'sessionId':'pilot','ownerId':'owner','approvalId':approval['id'],'operation':op(6),'response':raw}
    run={'_id':'pilot','runId':'run','status':'running','fingerprint':fp,'cacheKey':fp,'leaseUntil':utcnow()-timedelta(minutes=10)}
    db=types.SimpleNamespace(agent_sessions=Collection([dict(s,_id='pilot'),{'_id':'parent','id':'parent','userId':'owner','content':'unchanged'}]),
        agent_storyboard_runs=Collection([run]),agent_storyboard_batches=Collection(docs),agent_storyboard_dispatches=Collection([dispatch]))
    layout={'kind':'cards','title':fc['title'],'intro':'Revise os conceitos.',
            'items':[{'front':'Qual o conceito recebido?','back':'Esta é a explicação recebida que deve ser preservada integralmente.'}]+
            [{'front':f'Qual o ponto {i}?','back':source[i]['sourceExcerpt']} for i in range(5)]}
    return db,s,layout,original,key


@pytest.mark.asyncio
async def test_confirm_six_source_bound_cards_preserves_19_originals_parent_and_budget(setup):
    db,s,layout,original,key=setup
    before=copy.deepcopy(vars(db));p=await service.preview(db,s,6,layout)
    assert p['savedSlides']==19 and p['aiCalls']==0 and len(p['provenance'])==5
    result=await service.apply(db,s,6,layout,p['revision'],True)
    assert result['savedSlides']==20 and result['preservedSlides']==19 and result['cards']==6
    assert all(db.agent_storyboard_batches.docs[k]==d for k,d in before['agent_storyboard_batches'].docs.items())
    assert db.agent_sessions.docs==before['agent_sessions'].docs
    assert db.agent_storyboard_runs.docs==before['agent_storyboard_runs'].docs
    assert db.agent_storyboard_dispatches.docs==before['agent_storyboard_dispatches'].docs
    corrected=db.agent_storyboard_batches.docs[key(6)]['slides'][0]
    assert corrected['resourceLayout']['items'][0]==layout['items'][0]
    restored=copy.deepcopy(corrected);restored.pop('resourceLayout');restored['elements']=original['elements'];assert restored==original
    with pytest.raises(ValueError):await service.apply(db,s,6,layout,p['revision'],True)


@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['changed_first','invented','future_source','duplicate','wrong_title','five_cards','stale','active','changed_session'])
async def test_conflicts_staleness_and_active_task_fail_without_writes(setup,kind):
    db,s,layout,original,key=setup
    p=await service.preview(db,s,6,layout)
    if kind=='changed_first':layout['items'][0]['back']='Substituição não aprovada'
    if kind=='invented':layout['items'][1]['back']='Esta afirmação não está no material original.'
    if kind=='future_source':
        layout['items'][1]['back']='Trecho exclusivo do próximo módulo.';s['contentText']+='\n'+layout['items'][1]['back']
    if kind=='duplicate':layout['items'][1]['front']=layout['items'][0]['front']
    if kind=='wrong_title':layout['title']='Outro recurso'
    if kind=='five_cards':layout['items'].pop()
    if kind=='active':db.agent_storyboard_runs.docs['pilot']['leaseUntil']=utcnow()+timedelta(minutes=1)
    if kind=='changed_session':db.agent_sessions.docs['pilot']['config']={}
    revision='0'*64 if kind=='stale' else p['revision']
    with pytest.raises(ValueError):await service.apply(db,s,6,layout,revision,True)
    assert all(not c.writes for c in vars(db).values())


@pytest.mark.asyncio
async def test_expired_closure_updates_only_same_run_and_session_no_generation_or_reservation_reset(setup):
    db,s,layout,original,key=setup
    from services.storyboard_partial_diagnostic import inspect
    p=await inspect(db,s);before=copy.deepcopy(vars(db))
    result=await service.close_expired(db,s,p['revision'],True)
    assert result['closed'] and not result['alreadyClosed'] and result['aiCalls']==0
    assert db.agent_storyboard_runs.docs['pilot']['status']=='interrupted'
    assert db.agent_sessions.docs['pilot']['partialStoryboardApproval']==s['partialStoryboardApproval']
    assert db.agent_sessions.docs['pilot']['step']=='structured'
    assert db.agent_sessions.docs['parent']==before['agent_sessions'].docs['parent']
    assert all(db.agent_storyboard_batches.docs[k]==v for k,v in before['agent_storyboard_batches'].docs.items())
    assert db.agent_storyboard_dispatches.docs==before['agent_storyboard_dispatches'].docs
    after=await inspect(db,s)
    assert (await service.close_expired(db,s,after['revision'],True))['alreadyClosed']


@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['active','new_run','wrong_session_run','unconfirmed'])
async def test_closure_does_not_cancel_active_or_replace_newer_execution(setup,kind):
    from services.storyboard_partial_diagnostic import inspect
    db,s,*_=setup;p=await inspect(db,s)
    if kind=='active':db.agent_storyboard_runs.docs['pilot']['leaseUntil']=utcnow()+timedelta(minutes=1)
    if kind=='new_run':db.agent_storyboard_runs.docs['pilot']['runId']='new'
    if kind=='wrong_session_run':db.agent_sessions.docs['pilot']['storyboardRunId']='new'
    with pytest.raises(ValueError):await service.close_expired(db,s,p['revision'],kind!='unconfirmed')
    assert all(not c.writes for c in vars(db).values())


@pytest.mark.asyncio
async def test_new_routes_require_authenticated_owner_before_mutation(setup,monkeypatch):
    import routes.storyboard_partial_diagnostic as route
    db,s,layout,*_=setup
    monkeypatch.setattr(route,'db',db)
    monkeypatch.setitem(sys.modules,'routes.agent',types.SimpleNamespace(_owned_diagnostic_session=AsyncMock(return_value=s)))
    router=APIRouter();route.register(router)
    for endpoint in router.routes:
        assert any(d.call==route.require_agent_access for d in endpoint.dependant.dependencies)
    handler=next(r.endpoint for r in router.routes if r.path.endswith('/saved-flashcards-preview'))
    with pytest.raises(HTTPException) as exc:await handler('pilot',route.FlashcardProposal(batch=6,layout=layout),{'user_id':'other'})
    assert exc.value.status_code==403
    assert all(not c.writes for c in vars(db).values())
