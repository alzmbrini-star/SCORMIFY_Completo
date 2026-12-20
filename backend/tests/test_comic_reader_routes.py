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
    endpoints={route.path.rsplit('/',1)[1]:route.endpoint for route in router.routes}
    return r,project,projects,bucket,endpoints,{'roles':['editor'],'companyId':'c'}


@pytest.mark.asyncio
async def test_preview_read_only_apply_original_backup_cas_and_idempotency(setup):
    r,project,db,bucket,endpoints,user=setup
    before=copy.deepcopy(project)
    preview=await endpoints['preview']('p',user)
    assert preview['originalSlides']==2 and preview['resultSlides']==1
    assert len(preview['chapters'])==1 and project==before
    bucket.upload_from_stream.assert_not_called();db.update_one.assert_not_called()
    approval=r.Approval(fingerprint=preview['fingerprint'],confirm=True)
    result=await endpoints['apply']('p',approval,user)
    args=bucket.upload_from_stream.call_args
    assert json.loads(args.args[1])==before
    guard,change=db.update_one.call_args.args
    assert guard['course']==before['course'] and guard['updatedAt']=='old'
    assert change['$set']['course']['quizQuestions']==before['course']['quizQuestions']
    project.update(change['$set'])
    result=await endpoints['apply']('p',approval,user)
    assert result['alreadyApplied'] and bucket.upload_from_stream.await_count==1 and db.update_one.await_count==1


@pytest.mark.asyncio
async def test_denied_tenant_readonly_role_stale_and_no_confirm(setup):
    r,project,db,bucket,endpoints,user=setup
    for denied in [{'roles':['editor'],'companyId':'other'},{'roles':['viewer'],'companyId':'c'}]:
        with pytest.raises(HTTPException):await endpoints['preview']('p',denied)
    preview=await endpoints['preview']('p',user)
    for approval in [r.Approval(fingerprint='0'*64,confirm=True),r.Approval(fingerprint=preview['fingerprint'],confirm=False)]:
        with pytest.raises(HTTPException) as error:await endpoints['apply']('p',approval,user)
        assert error.value.status_code==409
    bucket.upload_from_stream.assert_not_called();db.update_one.assert_not_called()


@pytest.mark.asyncio
async def test_concurrent_edit_keeps_backup_and_reports_conflict(setup):
    r,project,db,bucket,endpoints,user=setup
    preview=await endpoints['preview']('p',user)
    db.update_one.return_value=types.SimpleNamespace(modified_count=0)
    with pytest.raises(HTTPException) as error:
        await endpoints['apply']('p',r.Approval(fingerprint=preview['fingerprint'],confirm=True),user)
    assert error.value.status_code==409 and bucket.upload_from_stream.await_count==1


def revision_for(r, project, text='<p>Explicação aprovada.</p>'):
    from services.comic_reading_revision import digest, reading_span
    course, _ = r.plan(project['course'])
    project['course'] = course
    element = course['slides'][0]['elements'][0]
    raw = element['htmlContent']
    start,end = reading_span(raw)
    markup = '<section hidden class="screen reading" data-stage="Entenda"><h2>Título completo</h2>'+text+'</section>'
    return r.ReadingRevision(projectId='p', rows=[{
        'slideId':'s1','elementId':element['id'],'originalDigest':digest(raw[start:end]),'reading':markup}]), raw


@pytest.mark.asyncio
async def test_reading_preview_and_apply_replace_only_explanations(setup):
    from services.comic_reading_revision import SCREEN
    r,project,db,bucket,endpoints,user=setup
    revision, raw = revision_for(r, project)
    before = copy.deepcopy(project)
    preview = await endpoints['reading-preview']('p',revision,user)
    assert preview['chapters']==[{'slide':1,'titles':['Título completo'],'changed':True}]
    db.update_one.assert_not_called();bucket.upload_from_stream.assert_not_called()
    req = r.ReadingApproval(fingerprint=preview['fingerprint'],confirm=True,revision=revision)
    result = await endpoints['reading-apply']('p',req,user)
    assert result['applied']==1 and json.loads(bucket.upload_from_stream.call_args.args[1])==before
    guard, changes = db.update_one.call_args.args
    assert guard['course']==before['course'] and guard['updatedAt']=='old'
    revised = changes['$set']['course']['slides'][0]['elements'][0]['htmlContent']
    assert SCREEN.sub('', revised)==SCREEN.sub('', raw)
    assert 'Explicação aprovada.' in revised
    project.update(changes['$set'])
    preview = await endpoints['reading-preview']('p',revision,user)
    assert not preview['chapters'][0]['changed']
    second = r.ReadingApproval(fingerprint=preview['fingerprint'],confirm=True,revision=revision)
    assert (await endpoints['reading-apply']('p',second,user))['alreadyApplied']
    assert bucket.upload_from_stream.await_count==db.update_one.await_count==1


@pytest.mark.asyncio
async def test_reading_rejects_foreign_scope_code_stale_course_and_changed_payload(setup):
    r,project,db,bucket,endpoints,user=setup
    revision, _ = revision_for(r,project)
    preview = await endpoints['reading-preview']('p',revision,user)
    with pytest.raises(HTTPException):
        await endpoints['reading-preview']('p',revision,{'roles':['editor'],'companyId':'wrong'})
    other = revision.model_copy(update={'projectId':'not-p'})
    with pytest.raises(HTTPException):
        await endpoints['reading-preview']('p',other,user)
    injected = revision.model_copy(deep=True)
    injected.rows[0].reading = injected.rows[0].reading.replace('</p>','</p><script>alert(1)</script>')
    with pytest.raises(HTTPException):
        await endpoints['reading-preview']('p',injected,user)
    with pytest.raises(HTTPException):
        await endpoints['reading-apply']('p', r.ReadingApproval(
            fingerprint=preview['fingerprint'],confirm=True,revision=injected),user)
    project['course']['slides'][0]['elements'][0]['htmlContent'] = (
        project['course']['slides'][0]['elements'][0]['htmlContent'].replace('Síntese original','Edição posterior'))
    with pytest.raises(HTTPException):
        await endpoints['reading-preview']('p',revision,user)
    db.update_one.assert_not_called();bucket.upload_from_stream.assert_not_called()
