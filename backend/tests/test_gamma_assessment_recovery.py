import copy
import asyncio
from types import SimpleNamespace
import sys
from unittest.mock import Mock
from unittest.mock import AsyncMock, patch
import pytest
from services import gamma_assessments as service
from test_gamma_assessments import db, job, spec
from test_gamma import routes


def setup(saved=True, media=True):
    database=db()
    project=database.projects.find_one.return_value
    project['course']['slides']=[{'id':str(i),'notes':'Original','elements':[{'type':'image','src':'original.png'}]} for i in range(30)]
    database.assessment_questions=SimpleNamespace(find_one=AsyncMock(return_value={'media':{'url':'/api/projects/project1/assets/ready.png'}} if media else None))
    record={**job(),'status':'completed','assessment':{'status':'failed'},'interactiveAssessment':{'enabled':True,'questionCount':1,'images':True}}
    if saved:record['assessmentSpec']=spec()
    return database,record


@pytest.mark.asyncio
@pytest.mark.parametrize('saved,media',[(True,True),(True,False),(False,False)])
async def test_inventory_never_generates_or_changes_course(saved,media):
    database,record=setup(saved,media);before=copy.deepcopy(database.projects.find_one.return_value)
    with patch.object(service,'ask_questions',AsyncMock()) as text,patch('services.assessment_images.create_support_image',AsyncMock()) as image:
        result=await service.recover_saved(database,record)
    text.assert_not_awaited();image.assert_not_awaited();database.projects.update_one.assert_not_awaited()
    assert result['providerCalls']==0 and result['questionsSaved']==int(saved)
    assert result['imagesReady']==int(saved and media)
    assert result['readyToApply']==(saved and media)
    assert database.projects.find_one.return_value==before
    assert 'assessmentSpec' not in database.gamma_generations.update_one.call_args.args[1]['$set']
    if saved:
        query=database.assessment_questions.find_one.call_args.args[0]
        assert query['projectId']=='project1' and query['id'].startswith('guided_')


@pytest.mark.asyncio
async def test_apply_reuses_media_and_appends_only_once_without_provider():
    database,record=setup();before=copy.deepcopy(database.projects.find_one.return_value)
    with patch.object(service,'ask_questions',AsyncMock()) as text,patch('services.assessment_images.create_support_image',AsyncMock()) as image:
        result=await service.recover_saved(database,record,True)
    assert result['attached']
    query,update=database.projects.update_one.call_args.args
    assert 'course.slides' in query and query['course.metadata.gammaAssessmentJob']=={'$ne':'job1'}
    slide=update['$push']['course.slides']
    assert slide['order']==30 and slide['elements'][0]['assessmentConfig']['questions'][0]['media']['url'].endswith('ready.png')
    assert 'course.slides' not in update['$set'] and 'course' not in update['$set']
    assert database.projects.find_one.return_value==before
    text.assert_not_awaited();image.assert_not_awaited()
    project=copy.deepcopy(before);project['course']['slides'].append(slide)
    database.projects.find_one.return_value=project;database.projects.update_one.reset_mock()
    result=await service.recover_saved(database,record,True)
    assert result['attached'];database.projects.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_or_uncertain_work_is_not_generated_or_attached():
    database,record=setup(media=False)
    with pytest.raises(ValueError,match='ausentes'):await service.recover_saved(database,record,True)
    database.projects.update_one.assert_not_awaited()
    record['status']='assessment';record['assessmentLease']='2999-01-01'
    with pytest.raises(ValueError,match='processamento'):await service.recover_saved(database,record)
    database.gamma_generations.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_expired_lease_is_quarantined_without_paid_restart():
    database,record=setup();record.update(status='assessment',assessmentLease='2000-01-01')
    await service.recover_saved(database,record)
    update=database.gamma_generations.update_one.call_args.args[1]
    assert update['$set']['status']=='completed' and update['$set']['assessment.status']=='failed'
    assert 'assessmentLease' in update['$unset']


@pytest.mark.asyncio
async def test_retry_requires_server_side_explicit_cost_approval():
    database,record=setup();module=routes(db=database,PROJECTS_DIR='unused')
    module.retry_assessment.__globals__['authorized']=AsyncMock(return_value=record)
    with patch.object(service,'start_queued',AsyncMock()) as start:
        with pytest.raises(Exception) as error:
            await module.retry_assessment('job1',module.AssessmentRetryApproval(),{'roles':['editor'],'id':'author'})
    assert error.value.status_code==409
    start.assert_not_awaited();database.gamma_generations.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_recovery_route_uses_authorization_and_no_worker():
    database,record=setup();database.gamma_generations.find_one=AsyncMock(return_value=record)
    module=routes(db=database,PROJECTS_DIR='unused')
    authorized=AsyncMock(return_value=record);module.recover_assessment.__globals__['authorized']=authorized
    with patch.object(service,'start_queued',AsyncMock()) as start:
        await module.recover_assessment('job1',module.AssessmentRecovery(),{'roles':['editor'],'id':'author'})
    authorized.assert_awaited_once();start.assert_not_awaited();database.projects.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelled_worker_keeps_cache_and_requires_review_not_paid_retry():
    database,record=setup()
    with patch.object(service,'prepare_slide',AsyncMock(side_effect=asyncio.CancelledError)):
        with pytest.raises(asyncio.CancelledError):await service._run(database,'unused',record)
    update=database.gamma_generations.update_one.call_args.args[1]
    assert update['$set']['assessment.reason']=='worker_interrupted'
    assert 'assessmentSpec' not in update['$set']
    database.projects.update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_single_approved_text_request_has_no_provider_fallback_or_transport_retries(monkeypatch):
    chat=Mock();chat.with_params.return_value=chat
    chat.send_message=AsyncMock(return_value='valid')
    new_chat=Mock(return_value=chat)
    monkeypatch.setitem(sys.modules,'services.ai_agent',SimpleNamespace(PRIMARY_MODEL=('openai','test'),_new_chat=new_chat,_extract_json=lambda s:{'result':s},UserMessage=lambda **kwargs:kwargs))
    assert await service.ask_questions(0,'prompt')=={'result':'valid'}
    with pytest.raises(ValueError,match='tentativa única'):await service.ask_questions(1,'repair')
    new_chat.assert_called_once();chat.send_message.assert_awaited_once()
    assert chat.with_params.call_args.kwargs['num_retries']==0 and chat.with_params.call_args.kwargs['max_retries']==0
