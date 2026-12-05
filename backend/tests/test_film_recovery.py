import copy
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from services.film_recovery import task_diagnostic,recovery_plan
from services.film_worker import operation_signature,poll,KnownFailure
from test_educational_films import film,scope


def interrupted():
    f=film(True);f.update(status='failed',updatedAt='2026-12-05T12:00:00+00:00')
    f['operations']={'character_0':{'status':'ready','signature':operation_signature(f['board'],'character_0'),'filename':'saved.png','url':'/saved.png'},
      'video_0':{'status':'failed','taskId':'00000000-0000-4000-8000-000000000001'}}
    return f


def test_diagnostics_never_include_arbitrary_provider_content():
    d=task_diagnostic({'status':'FAILED','failureCode':'INTERNAL.BAD_OUTPUT','failure':'secret and prompt','output':['https://secret']})
    assert d['code']=='INTERNAL.BAD_OUTPUT' and 'secret' not in str(d)
    assert task_diagnostic({'status':'FAILED','failureCode':'https://secret'})['code'] is None


@pytest.mark.asyncio
async def test_poll_retains_safe_failure_code_without_retry_or_paid_call(monkeypatch):
    from services import film_worker as w
    get=AsyncMock(return_value={'status':'FAILED','failureCode':'INTERNAL.BAD_OUTPUT'})
    monkeypatch.setattr(w.runway_ai,'get_task',get)
    with pytest.raises(KnownFailure) as error:await poll('existing-task',AsyncMock())
    assert error.value.diagnostic['code']=='INTERNAL.BAD_OUTPUT';get.assert_awaited_once()


def test_plan_is_readonly_preserves_ready_and_requires_confirmed_failure():
    f=interrupted()
    with pytest.raises(ValueError,match='diagnóstico'):recovery_plan(f)
    f['operations']['video_0']['diagnostic']=task_diagnostic({'status':'FAILED'})
    before=copy.deepcopy(f);plan=recovery_plan(f)
    assert f==before and plan['readyKeys']==['character_0']
    assert 'character_0' not in plan['remainingKeys'] and 'video_0' in plan['remainingKeys']
    for status in ['unknown','sending','submitted']:
        f['operations']['video_0']['status']=status
        with pytest.raises(ValueError,match='pendente'):recovery_plan(f)


@pytest.mark.asyncio
async def test_diagnose_only_gets_existing_task_and_never_calls_generation():
    f=interrupted();s=scope(f);s.runway_ai.get_task=AsyncMock(return_value={'status':'FAILED','failureCode':'INTERNAL.BAD_OUTPUT'})
    await s.diagnose_failure(f['id'],s.Approval(revision=f['revision']),{'id':'u','companyId':'c'})
    s.runway_ai.get_task.assert_awaited_once_with(f['operations']['video_0']['taskId'])
    update=s.db.educational_films.update_one.call_args.args[1]['$set']
    assert list(update)==['operations.video_0.diagnostic']
    s.run.assert_not_awaited();s.db.projects.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_prepare_requires_new_budget_without_touching_courses_or_ops():
    f=interrupted();f['operations']['video_0']['diagnostic']=task_diagnostic({'status':'FAILED'})
    s=scope(f);before=copy.deepcopy(f)
    result=await s.prepare_recovery(f['id'],s.Approval(revision=f['revision']),{'id':'u','companyId':'c'})
    assert result['budgetApproval'] is None and result['status']=='storyboard_approved'
    assert result['operations']==before['operations'] and result['board']==before['board']
    assert result['quote']['imageCount']==3
    s.run.assert_not_awaited();s.db.projects.update_one.assert_not_awaited()
    with pytest.raises(HTTPException):await s.generate(f['id'],s.Approval(revision=f['revision']),{'id':'u','companyId':'c'})


@pytest.mark.asyncio
async def test_diagnosis_foreign_owner_and_active_run_are_blocked_before_lookup():
    f=interrupted();s=scope(f);s.runway_ai.get_task=AsyncMock()
    with pytest.raises(HTTPException):await s.diagnose_failure(f['id'],s.Approval(revision=f['revision']),{'id':'other','companyId':'c'})
    s.runway_ai.get_task.assert_not_awaited()
    f['status']='generating';s=scope(f)
    with pytest.raises(HTTPException):await s.prepare_recovery(f['id'],s.Approval(revision=f['revision']),{'id':'u','companyId':'c'})
    s.db.educational_films.update_one.assert_not_awaited()
