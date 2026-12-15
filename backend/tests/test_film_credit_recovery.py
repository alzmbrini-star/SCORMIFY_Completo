import copy
import uuid
from unittest.mock import AsyncMock
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from services.educational_film import normalized_board, revision, quote
from services.film_worker import operation_signature
from services.film_credit_recovery import reconcile_credit_rejection
from test_educational_films import scope


def legacy():
    b=normalized_board({'workflow':'runway_script','title':'Yamaha Tutor IA','topic':'Roteiro aprovado em três cenas com voz em off.',
        'model':'gen4.5','characters':[],'narrationEnabled':True,'narratorVoice':'brVoice','music':True,
        'scenes':[{'title':str(i),'visual':'Cliente e vendedora em uma concessionária brasileira.',
            'narration':n,'duration':5} for i,n in enumerate(['Por que a moto de vocês é melhor?','O Tutor IA revela vantagens reais!','Mais confiança para vender!'])]})
    f={'id':'film','projectId':'workspace','ownerId':'u','companyId':'c','board':b,'revision':revision(b),
        'storyboardApproval':revision(b),'operations':{},'status':'budget_approved','updatedAt':'before'}
    q=quote(f);f['budgetApproval']={'revision':f['revision'],'quoteId':q['id'],'ceilingUsd':1.88,'token':'original','at':'2026-12-15T22:00:00+00:00'}
    for key in ['voice_0','video_0','voice_1']:
        f['operations'][key]={'status':'ready','signature':operation_signature(b,key),'filename':key+'.media','url':'/saved/'+key}
    f['operations']['video_1']={'status':'unknown','signature':operation_signature(b,'video_1'),'kind':'video'}
    f['status']='unknown'
    return f


def test_reconciliation_preserves_results_and_caps_cumulative_spend():
    f=legacy();before=copy.deepcopy(f)
    op,limit=reconcile_credit_rejection(f,'video_1',uuid.uuid4(),'admin','now')
    assert f==before and op['status']=='failed' and op['noTaskAccepted'] is True
    assert limit['consumedUsd']==.62 and limit['remainingCeilingUsd']==1.26 and limit['totalCeilingUsd']==1.88
    f['operations']['video_1']=op;f['status']='failed'
    assert quote(f)['estimatedUsd']==1.26


@pytest.mark.parametrize('change',[{'taskId':'already-accepted'},{'status':'submitted'},{'url':'/ready'},{'signature':'different'}])
def test_never_reconciles_accepted_pending_changed_or_ready_operations(change):
    f=legacy();f['operations']['video_1'].update(change)
    with pytest.raises(ValueError):reconcile_credit_rejection(f,'video_1',uuid.uuid4(),'admin','now')


def test_other_uncertain_operations_or_low_ceiling_block_recovery():
    f=legacy();f['operations']['voice_1']['status']='unknown'
    with pytest.raises(ValueError):reconcile_credit_rejection(f,'video_1',uuid.uuid4(),'admin','now')
    f=legacy();f['budgetApproval']['ceilingUsd']=.63
    with pytest.raises(ValueError,match='teto'):reconcile_credit_rejection(f,'video_1',uuid.uuid4(),'admin','now')


@pytest.mark.asyncio
async def test_route_is_admin_consent_cas_only_no_generation_or_course_writes():
    f=legacy();s=scope(f);args=dict(revision=f['revision'],operation='video_1',requestId=uuid.uuid4(),verifiedNoTask=True)
    with pytest.raises(HTTPException):await s.reconcile_credit('film',s.CreditReconciliation(**args),{'id':'u','companyId':'c'})
    s.db.educational_films.update_one.assert_not_awaited()
    admin={'id':'u','companyId':'c','roles':['super_admin']}
    result=await s.reconcile_credit('film',s.CreditReconciliation(**args),admin)
    assert result['recoveryBudget']['remainingCeilingUsd']==1.26
    query=s.db.educational_films.update_one.call_args.args[0]
    assert query['status']=='unknown' and query['operations.video_1.taskId']=={'$exists':False} and query['updatedAt']=='before'
    s.run.assert_not_awaited();s.db.projects.update_one.assert_not_awaited()
    s=scope(f);args['verifiedNoTask']=False
    with pytest.raises(HTTPException):await s.reconcile_credit('film',s.CreditReconciliation(**args),admin)
    s.db.educational_films.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_remaining_approval_cannot_expand_original_ceiling():
    f=legacy();op,limit=reconcile_credit_rejection(f,'video_1',uuid.uuid4(),'admin','now')
    f['operations']['video_1']=op;f['recoveryBudget']=limit;f['status']='storyboard_approved'
    s=scope(f);q=quote(f)
    with pytest.raises(HTTPException,match='teto original'):
        await s.approve_budget('film',s.BudgetApproval(revision=f['revision'],quoteId=q['id'],ceilingUsd=1.88,consent=True),{'id':'u','companyId':'c'})
    s.db.educational_films.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_credit_rejection_is_allowlisted_and_not_a_timeout(monkeypatch):
    from services import runway_ai as r
    client=AsyncMock();context=AsyncMock();context.__aenter__.return_value=client
    monkeypatch.setenv('RUNWAYML_API_SECRET','test')
    monkeypatch.setattr(r.httpx,'AsyncClient',lambda **_:context)
    client.request.return_value=SimpleNamespace(status_code=400,json=lambda:{'error':'You do not have enough credits to run this task.'})
    with pytest.raises(r.CreditRejection):await r.request('POST','text_to_video',{})
    assert client.request.await_count==1
    client.request.return_value=SimpleNamespace(status_code=400,json=lambda:{'error':'unrecognized secret body'})
    with pytest.raises(ValueError) as exc:await r.request('POST','text_to_video',{})
    assert not isinstance(exc.value,r.CreditRejection) and 'secret' not in str(exc.value)


def test_tutor_explains_balance_legacy_reconciliation_and_no_task_confirmation():
    from services.creator_guide import topics_for
    video=next(t for t in topics_for({'role':'editor'}) if t['id']=='video')
    assert all(x in str(video) for x in ['super_admin','Reconciliação administrativa','Timeout','teto original'])


@pytest.mark.asyncio
async def test_balance_preflight_never_starts_worker_when_credits_are_missing():
    from datetime import datetime,timezone
    f=legacy();op,limit=reconcile_credit_rejection(f,'video_1',uuid.uuid4(),'admin','now')
    f['operations']['video_1']=op;f['status']='budget_approved';f['recoveryBudget']=limit
    f['budgetApproval'].update(quoteId=quote(f)['id'],ceilingUsd=1.26,at=datetime.now(timezone.utc).isoformat())
    s=scope(f);s.runway_ai.request=AsyncMock(return_value={'creditBalance':36})
    with pytest.raises(HTTPException,match='125 créditos'):
        await s.generate(f['id'],s.Approval(revision=f['revision']),{'id':'u','companyId':'c'})
    s.runway_ai.request.assert_awaited_once_with('GET','organization')
    s.db.educational_films.update_one.assert_not_awaited();s.run.assert_not_awaited()


@pytest.mark.asyncio
async def test_resume_reuses_three_saved_results_and_submits_only_missing_media(tmp_path,monkeypatch):
    from services import film_worker as w
    f=legacy();op,limit=reconcile_credit_rejection(f,'video_1',uuid.uuid4(),'admin','now')
    f['operations']['video_1']=op;f.update(status='generating',runId='run',recoveryBudget=limit,slideId='slide')
    async def update(query,change):
        for key,value in change['$set'].items():
            if key.startswith('operations.'):f['operations'][key.split('.')[1]]=copy.deepcopy(value)
            else:f[key]=value
        return SimpleNamespace(matched_count=1)
    db=SimpleNamespace(educational_films=SimpleNamespace(find_one=AsyncMock(return_value=f),update_one=update),projects=SimpleNamespace(update_one=AsyncMock()))
    submits=[]
    async def submit(method,path,payload):submits.append((path,payload));return {'id':str(uuid.uuid4())}
    async def download(url,path,kind):path.write_bytes(b'result')
    async def media(cmd):__import__('pathlib').Path(cmd[-1]).write_bytes(b'media')
    monkeypatch.setattr(w.runway_ai,'request',submit)
    monkeypatch.setattr(w.runway_ai,'get_task',AsyncMock(return_value={'status':'SUCCEEDED','output':['https://example.test/result']}))
    monkeypatch.setattr(w.runway_ai,'download',download)
    monkeypatch.setattr(w,'retrieve_asset_async',AsyncMock(return_value=(b'preserved','media')))
    monkeypatch.setattr(w,'store_asset_async',AsyncMock(return_value=True))
    monkeypatch.setattr(w.runway_narration,'speech',AsyncMock(return_value=b'new voice'))
    monkeypatch.setattr(w.runway_narration,'duration',AsyncMock(return_value=2))
    monkeypatch.setattr(w.runway_narration,'media_tools',lambda:('ffmpeg','ffprobe'))
    monkeypatch.setattr(w.runway_narration,'run_media',media)
    await w.run(f['id'],'run',db,tmp_path)
    assert f['status']=='completed' and f['duration']==15
    assert [p for p,_ in submits]==['text_to_video','text_to_video','text_to_music']
    w.runway_narration.speech.assert_awaited_once()
    assert w.runway_narration.speech.call_args.args[0]['text']=='Mais confiança para vender!'
    assert w.retrieve_asset_async.await_count==3
    assert db.projects.update_one.call_args.args[0]['id']=='workspace'
    assert db.projects.update_one.call_args.args[0]['id']!=f.get('sourceProjectId','original')
