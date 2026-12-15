import copy
import json
from unittest.mock import AsyncMock
import pytest
from services.adaptive_assessment import validate_generated_levels, AdaptiveValidationError
from services import ai_agent
from services.generation_errors import StoryboardActivityError

def questions(levels=(1,2,3)):
    return [dict(text='Pergunta',difficulty=n,learningObjective='Reconhecer emoções',
        reinforcement='Observe os sinais antes de decidir.',alternatives=[{'text':'Pausar','isCorrect':True}]) for n in levels]

def test_equivalent_representation_and_precise_errors_preserve_questions():
    rows=questions(('1','2','3'));before=copy.deepcopy(rows)
    validate_generated_levels(rows,True)
    assert rows==before
    for levels in ((True,2,3),(1,2,4),(1,2,None),(1,2,'easy')):
        with pytest.raises(AdaptiveValidationError,match='questão'):
            validate_generated_levels(questions(levels),True)
    with pytest.raises(AdaptiveValidationError,match='faltam os níveis 1, 3'):
        validate_generated_levels(questions((2,2,2)),True)
    with pytest.raises(AdaptiveValidationError,match='faltam questões'):
        validate_generated_levels([],True)

def structure():
    return {'modules':[{'title':'Emoções','slides':[{'id':'q','type':'quiz','title':'Praticar'}]}]}

@pytest.mark.asyncio
async def test_rejected_adaptive_answer_is_saved_once_without_automatic_retry(monkeypatch):
    response=json.dumps({'slides':[dict(id='q',type='quiz',quizQuestions=questions((2,2,2)))]})
    chat=type('Chat',(),{'send_message':AsyncMock(return_value=response)})()
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:chat)
    store=type('Store',(),{'load':AsyncMock(return_value=None),'load_candidate':AsyncMock(return_value=None),
        'save_candidate':AsyncMock(),'save':AsyncMock()})()
    with pytest.raises(StoryboardActivityError,match='faltam os níveis'):
        await ai_agent.generate_storyboard('s','Emoções',structure(),{'adaptiveAssessments':True},checkpoint_store=store)
    assert chat.send_message.await_count==1
    assert store.save_candidate.await_args.args[2]==response
    store.save.assert_not_called()

@pytest.mark.asyncio
async def test_saved_response_can_complete_without_provider_or_source_changes(monkeypatch):
    response=json.dumps({'slides':[dict(id='q',type='quiz',quizQuestions=questions(('1','2','3')))]})
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:pytest.fail('Provider must not be initialized'))
    store=type('Store',(),{'load':AsyncMock(return_value=None),'load_candidate':AsyncMock(return_value=response),
        'save':AsyncMock()})()
    source=structure();before=copy.deepcopy(source)
    result=await ai_agent.generate_storyboard('s','Emoções',source,{'adaptiveAssessments':True},checkpoint_store=store,reuse_only=True)
    assert result['slides'][0]['quizQuestions']==questions(('1','2','3'))
    assert source==before and store.save.await_count==1

@pytest.mark.asyncio
async def test_missing_old_response_stops_without_calls_or_replacing_valid_batches(monkeypatch):
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:pytest.fail('No calls allowed'))
    store=type('Store',(),{'load':AsyncMock(return_value=None),'load_candidate':AsyncMock(return_value=None),
        'save':AsyncMock()})()
    with pytest.raises(StoryboardActivityError,match='Lote 1 sem resposta recuperável'):
        await ai_agent.generate_storyboard('s','Emoções',structure(),{},checkpoint_store=store,reuse_only=True)
    store.save.assert_not_called()

@pytest.mark.asyncio
async def test_candidate_storage_is_immutable_input_scoped_and_not_completed():
    from test_storyboard_recovery import Database
    from services.storyboard_jobs import BatchStore,acquire_run
    db=Database();store=BatchStore(db,'s',acquire_run(db,'s','fingerprint'))
    await store.save_candidate(1,[{'id':'q'}],'original')
    await store.save_candidate(1,[{'id':'q'}],'replacement')
    assert await store.load_candidate(1,[{'id':'q'}])=='original'
    assert await store.load_candidate(1,[{'id':'other'}]) is None
    assert await store.load(1,[{'id':'q'}]) is None
    store.finish('failed')
    resumed=BatchStore(db,'s',acquire_run(db,'s','fingerprint'))
    assert await resumed.load_candidate(1,[{'id':'q'}])=='original'

def test_tutor_describes_recovery_limits():
    from services.creator_guide import GUIDE
    topic=next(t for t in GUIDE if t['id']=='adaptive-storyboard-recovery')
    text=' '.join(topic['steps'])
    assert 'Tentativas antigas' in text and 'não reenvia à IA' in text

@pytest.mark.asyncio
async def test_dedicated_recovery_cannot_fall_back_to_old_generation_route(monkeypatch):
    from routes import agent
    generate=AsyncMock(return_value={'status':'processing'})
    monkeypatch.setattr(agent,'agent_generate_storyboard',generate)
    user={'user_id':'owner'}
    await agent.recover_storyboard_no_ai('draft',user)
    generate.assert_awaited_once_with('draft',None,force=False,reuse_only=True,user=user)
