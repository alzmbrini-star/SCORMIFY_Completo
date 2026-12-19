import copy
import json
import types
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter,HTTPException
from tests.test_comic_reader import slide


@pytest.fixture
def setup(monkeypatch):
    import routes.comic_reader as r
    course={'slides':[slide('s1'),slide('s2')],'quizQuestions':[{'points':5}]}
    project={'id':'p','companyId':'c','course':course,'updatedAt':'old'}
    projects=types.SimpleNamespace(find_one=AsyncMock(side_effect=lambda *a:copy.deepcopy(project)),update_one=AsyncMock(return_value=types.SimpleNamespace(modified_count=1)))
    monkeypatch.setattr(r,'db',types.SimpleNamespace(projects=projects))
    bucket=types.SimpleNamespace(upload_from_stream=AsyncMock(return_value='saved-backup'))
    import motor.motor_asyncio
    monkeypatch.setattr(motor.motor_asyncio,'AsyncIOMotorGridFSBucket',lambda *a,**kw:bucket)
    router=APIRouter();r.register(router)
    endpoints={next(iter(route.methods)):route.endpoint for route in router.routes}
    return r,project,projects,bucket,endpoints,{'roles':['editor'],'companyId':'c'}


@pytest.mark.asyncio
async def test_preview_read_only_apply_original_backup_cas_and_idempotency(setup):
    r,project,db,bucket,endpoints,user=setup
    before=copy.deepcopy(project)
    preview=await endpoints['GET']('p',user)
    assert preview['originalSlides']==2 and preview['resultSlides']==1
    assert len(preview['chapters'])==1 and project==before
    bucket.upload_from_stream.assert_not_called();db.update_one.assert_not_called()
    approval=r.Approval(fingerprint=preview['fingerprint'],confirm=True)
    result=await endpoints['POST']('p',approval,user)
    args=bucket.upload_from_stream.call_args
    assert json.loads(args.args[1])==before
    guard,change=db.update_one.call_args.args
    assert guard['course']==before['course'] and guard['updatedAt']=='old'
    assert change['$set']['course']['quizQuestions']==before['course']['quizQuestions']
    project.update(change['$set'])
    result=await endpoints['POST']('p',approval,user)
    assert result['alreadyApplied'] and bucket.upload_from_stream.await_count==1 and db.update_one.await_count==1


@pytest.mark.asyncio
async def test_denied_tenant_readonly_role_stale_and_no_confirm(setup):
    r,project,db,bucket,endpoints,user=setup
    for denied in [{'roles':['editor'],'companyId':'other'},{'roles':['viewer'],'companyId':'c'}]:
        with pytest.raises(HTTPException):await endpoints['GET']('p',denied)
    preview=await endpoints['GET']('p',user)
    for approval in [r.Approval(fingerprint='0'*64,confirm=True),r.Approval(fingerprint=preview['fingerprint'],confirm=False)]:
        with pytest.raises(HTTPException) as error:await endpoints['POST']('p',approval,user)
        assert error.value.status_code==409
    bucket.upload_from_stream.assert_not_called();db.update_one.assert_not_called()


@pytest.mark.asyncio
async def test_concurrent_edit_keeps_backup_and_reports_conflict(setup):
    r,project,db,bucket,endpoints,user=setup
    preview=await endpoints['GET']('p',user)
    db.update_one.return_value=types.SimpleNamespace(modified_count=0)
    with pytest.raises(HTTPException) as error:
        await endpoints['POST']('p',r.Approval(fingerprint=preview['fingerprint'],confirm=True),user)
    assert error.value.status_code==409 and bucket.upload_from_stream.await_count==1
