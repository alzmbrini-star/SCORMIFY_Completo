import copy, hashlib, json
from datetime import timedelta
from decimal import Decimal
import pytest
from services import storyboard_reviewed_resume as service
from services.storyboard_jobs import input_fingerprint, utcnow
from tests.test_storyboard_partial_diagnostic import saved


@pytest.fixture
def reviewed(saved):
    db,s,complete,fragment,dispatch,key=saved
    # Original second batch: three one-panel HQ slides, one valid slide.
    rows=json.loads(fragment['response'])['slides']
    for row in rows[:3]:
        panel=row['comicLesson']['panels'][0]
        dialogue=copy.deepcopy(panel['dialogues'][0])
        dialogue['text']='Precisamos compreender o contexto e combinar um próximo passo.'
        panel['dialogues']=[copy.deepcopy(panel['dialogues'][0]),dialogue]
        row['comicLesson']['panels']=[panel]
    raw=json.dumps({'slides':rows})
    db.agent_storyboard_batches.docs[fragment['_id']]['response']=raw
    db.agent_storyboard_dispatches.docs[dispatch['_id']]['response']=raw
    # Two more source batches, not sent, and the same original accounting ledger.
    source=s['structure']['modules'][0]['slides']
    source.extend([dict(source[0],id=str(i)) for i in range(8,16)])
    fp=input_fingerprint(s['contentText'],s['structure'],s['config'])
    oldfp=s['partialStoryboardApproval']['fingerprint']
    for ident in list(db.agent_storyboard_batches.docs):
        doc=db.agent_storyboard_batches.docs.pop(ident)
        # Base keys changed with the fixture source fingerprint, preserving suffixes.
        for index in (1,2):
            old=hashlib.sha256(('draft:'+oldfp+':'+str(index)).encode()).hexdigest()
            new=hashlib.sha256(('draft:'+fp+':'+str(index)).encode()).hexdigest()
            if ident.startswith(old):ident=ident.replace(old,new,1);break
        doc['_id']=ident;db.agent_storyboard_batches.docs[ident]=doc
    s['partialStoryboardApproval'].update(fingerprint=fp,missingBatches=[1,2,3,4])
    approval=s['partialStoryboardApproval']
    approval['remainingPlan'] += [{'batch':i,'missingIds':None} for i in (3,4)]
    approval['quote'].update(maximumCalls=4,dispatchPlan=[{'batch':i,'maximumStages':1,'unitMicroUsd':325000,'inputTokenCap':66000,'outputTokenCap':16000} for i in range(1,5)])
    approval['dispatches']=[dict(d,reservedMicroUsd=325000) for d in approval['dispatches']]
    db.agent_sessions.docs['draft']=dict(copy.deepcopy(s),_id='draft')
    db.agent_storyboard_runs.docs['draft'].update(fingerprint=fp,cacheKey=fp)
    return db,s,rows


@pytest.mark.asyncio
async def test_preview_and_confirmation_preserve_five_valid_originals_and_ledger(reviewed):
    db,s,rows=reviewed;original=copy.deepcopy(db.agent_storyboard_batches.docs);session=copy.deepcopy(db.agent_sessions.docs)
    preview=await service.correction_preview(db,s)
    assert preview['savedSlides']==4 and preview['validReceivedSlides']==1
    changes=preview['corrections'][0]['changes'];assert len(changes)==3
    for item in changes:
        fixed=copy.deepcopy(item['corrected']);fixed['comicLesson']['panels']=item['original']['comicLesson']['panels']
        assert fixed==item['original']
        assert [d for p in item['corrected']['comicLesson']['panels'] for d in p['dialogues']]==item['original']['comicLesson']['panels'][0]['dialogues']
    result=await service.apply_correction(db,s,preview['revision'],True)
    assert result=={'correctedSlides':3,'aiCalls':0,'applied':True,'generated':False}
    assert all(db.agent_storyboard_batches.docs[k]==v for k,v in original.items())
    checkpoint=db.agent_storyboard_batches.docs[preview['corrections'][0]['key']]
    assert checkpoint['slides'][3]==rows[3]
    assert db.agent_sessions.docs==session and not db.agent_sessions.writes
    after=await service.correction_preview(db,s)
    assert not after['corrections'] and after['savedSlides']==8


@pytest.mark.asyncio
async def test_missing_only_quote_uses_same_accumulated_exact_reservations(reviewed):
    db,s,_=reviewed
    with pytest.raises(ValueError,match='revisão'):await service.resume_preview(db,s)
    p=await service.correction_preview(db,s);await service.apply_correction(db,s,p['revision'],True)
    q=await service.resume_preview(db,s)
    assert q['missingBatches']==[3,4] and q['missingSlides']==8 and q['savedSlides']==8
    assert q['reservedCalls']==2 and q['reservedMicroUsd']==650000 and q['additionalMicroUsd']==650000
    assert q['additionalBrl']=='3.73' and q['totalBrl']=='7.45' and q['ceilingBrl']=='20.47'
    assert s['partialStoryboardApproval']['reservedCalls']==2 and not db.agent_sessions.writes


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['active','changed','stale','unconfirmed'])
async def test_confirmation_blocks_live_changed_and_stale_without_writes(reviewed,change):
    db,s,_=reviewed;p=await service.correction_preview(db,s)
    rev=p['revision'];confirm=True
    if change=='active':db.agent_storyboard_runs.docs['draft']['leaseUntil']=utcnow()+timedelta(minutes=1)
    if change=='changed':db.agent_sessions.docs['draft']['config']={}
    if change=='stale':rev='0'*64
    if change=='unconfirmed':confirm=False
    with pytest.raises(ValueError):await service.apply_correction(db,s,rev,confirm)
    assert all(not collection.writes for collection in vars(db).values())


@pytest.mark.asyncio
@pytest.mark.parametrize('change',['spent','resumed','reserved_missing','ledger'])
async def test_resume_refuses_cap_overflow_previously_sent_or_second_resume(reviewed,change):
    db,s,_=reviewed;p=await service.correction_preview(db,s);await service.apply_correction(db,s,p['revision'],True)
    if change=='spent':s['partialStoryboardApproval']['ceilingBrl']='7.44'
    if change=='resumed':s['partialStoryboardResume']={'used':True}
    if change=='reserved_missing':s['partialStoryboardApproval']['dispatches'][0]['batch']=3
    if change=='ledger':s['partialStoryboardApproval']['reservedCalls']=0
    with pytest.raises(ValueError):await service.resume_preview(db,s)


async def progressed(reviewed):
    db,s,_=reviewed
    p=await service.correction_preview(db,s);await service.apply_correction(db,s,p['revision'],True)
    previous=await service.resume_preview(db,s)
    s['partialStoryboardResume']=dict(previous,runId='second-run',confirmedAt='saved')
    run=db.agent_storyboard_runs.docs['draft'];run.update(runId='second-run',status='interrupted')
    source=s['structure']['modules'][0]['slides'][8:12]
    checkpoint=next(v for v in db.agent_storyboard_batches.docs.values() if len(v.get('slides',[]))==4)
    key=hashlib.sha256(('draft:'+run['cacheKey']+':3').encode()).hexdigest()
    slides=[dict(copy.deepcopy(v),id=source[i]['id']) for i,v in enumerate(checkpoint['slides'])]
    db.agent_storyboard_batches.docs[key]={'_id':key,'sessionId':'draft','sourceIds':[v['id'] for v in source],'slides':slides}
    approval=s['partialStoryboardApproval'];approval['reservedCalls']+=1;approval['reservedMicroUsd']+=325000
    approval['operations'].append('third-stage');approval['dispatches'].append({'batch':3,'reservedMicroUsd':325000})
    return db,s,previous


@pytest.mark.asyncio
async def test_new_confirmation_keeps_old_ticket_and_ledger_after_proven_progress(reviewed):
    db,s,previous=await progressed(reviewed);before=copy.deepcopy(s)
    q=await service.resume_preview(db,s)
    assert q['savedSlides']==12 and q['missingSlides']==4 and q['missingBatches']==[4]
    assert q['previousResumeRevision']==previous['revision'] and q['revision']!=previous['revision']
    assert q['reservedCalls']==3 and q['reservedMicroUsd']==975000 and q['additionalMicroUsd']==325000
    assert s==before and q['totalBrl']=='7.45'


@pytest.mark.asyncio
@pytest.mark.parametrize('bad',['run','status','no_progress','no_calls','branch','disconnected','cap'])
async def test_chained_confirmation_refuses_conflicts_and_no_progress(reviewed,bad):
    db,s,_=await progressed(reviewed)
    if bad=='run':db.agent_storyboard_runs.docs['draft']['runId']='unrelated'
    if bad=='status':db.agent_storyboard_runs.docs['draft']['status']='running'
    if bad=='no_progress':s['partialStoryboardResume']['savedSlides']=12
    if bad=='no_calls':s['partialStoryboardResume']['reservedCalls']=3
    if bad=='cap':s['partialStoryboardApproval']['ceilingBrl']='7.44'
    if bad in ('branch','disconnected'):
        ticket=dict(s['partialStoryboardResume'],previousResumeRevision=s['partialStoryboardResume']['revision'])
        s['partialStoryboardResumeHistory']={'a'*64:dict(ticket,revision='a'*64)}
        if bad=='branch':s['partialStoryboardResumeHistory']['b'*64]=dict(ticket,revision='b'*64)
        else:s['partialStoryboardResumeHistory']['a'*64]['previousResumeRevision']='f'*64
    with pytest.raises(ValueError):await service.resume_preview(db,s)


def test_single_panel_without_two_saved_dialogues_never_invented():
    from tests.test_storyboard_partial import sample
    _,rows,config=sample();row=rows[0];row['comicLesson']['panels']=row['comicLesson']['panels'][:1]
    row['comicLesson']['panels'][0]['dialogues']=row['comicLesson']['panels'][0]['dialogues'][:1]
    with pytest.raises(ValueError):service.split_saved_panel(row,config)


def test_real_budget_rounding_does_not_raise_total_cap():
    fx=Decimal('5.7256');assert Decimal(3575000)/1000000*fx<=Decimal('20.47')
    assert Decimal(3575000+1)/1000000*fx<Decimal('20.47')
    from services.creator_guide import GUIDE
    text=' '.join(next(g for g in GUIDE if g['id']=='storyboard-reviewed-resume')['steps'])
    assert 'não zera reservas' in text and 'Não gera mídias' in text


@pytest.mark.asyncio
@pytest.mark.parametrize('chained',[False,True])
async def test_reviewed_start_keeps_approval_and_counts_uses_single_cas(monkeypatch,reviewed,chained):
    import types
    from unittest.mock import AsyncMock,Mock
    from fastapi import APIRouter,HTTPException
    from routes import storyboard_partial_run as route
    from services import storyboard_jobs
    if chained:db,s,_=await progressed(reviewed)
    else:
        db,s,_=reviewed
        p=await service.correction_preview(db,s);await service.apply_correction(db,s,p['revision'],True)
    q=await service.resume_preview(db,s)
    approval=copy.deepcopy(s['partialStoryboardApproval'])
    monkeypatch.setitem(__import__('sys').modules,'routes.agent',types.SimpleNamespace(
        _owned_diagnostic_session=AsyncMock(return_value=s),_get_bg_db=lambda:db))
    monkeypatch.setattr(route,'guard',lambda *a:None)
    update=AsyncMock(return_value=types.SimpleNamespace(matched_count=1))
    monkeypatch.setattr(route,'db',types.SimpleNamespace(agent_sessions=types.SimpleNamespace(update_one=update)))
    monkeypatch.setattr(service,'resume_preview',AsyncMock(return_value=q))
    monkeypatch.setattr(storyboard_jobs,'acquire_run',lambda *a:dict(db.agent_storyboard_runs.docs['draft'],runId='newrun'))
    monkeypatch.setattr(route.asyncio,'to_thread',AsyncMock(side_effect=lambda fn,*args:fn(*args)))
    thread=Mock();monkeypatch.setattr(route.threading,'Thread',thread)
    _,start=route.register(APIRouter())
    body=dict(approvalId=approval['id'],resumeRevision=q['revision'],confirmReviewed=True,additionalCeilingBrl=Decimal(q['additionalBrl']))
    result=await start('draft',route.Start(**body),{'user_id':'owner'})
    assert result['status']=='processing' and thread.call_count==1
    claim,changes=update.call_args.args
    assert claim['partialStoryboardApproval']==approval
    if chained:
        assert claim['partialStoryboardResume']==s['partialStoryboardResume']
        assert claim['partialStoryboardResumeHistory']=={'$exists':False}
        assert changes['$set']['partialStoryboardResumeHistory.'+q['revision']]['reservedCalls']==3
        assert 'partialStoryboardResume' not in changes['$set']
    else:
        assert claim['partialStoryboardResume']=={'$exists':False}
        assert changes['$set']['partialStoryboardResume']['reservedCalls']==2
    assert not any(k.startswith('partialStoryboardApproval') for k in changes['$set'])
    assert s['partialStoryboardApproval']==approval
    update.reset_mock();thread.reset_mock()
    for values in [dict(body,confirmReviewed=False),dict(body,additionalCeilingBrl=Decimal('.01'))]:
        with pytest.raises(HTTPException):await start('draft',route.Start(**values),{'user_id':'owner'})
    update.assert_not_called();thread.assert_not_called()
