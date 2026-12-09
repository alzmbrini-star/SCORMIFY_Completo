import copy
import hashlib
import pytest
from unittest.mock import AsyncMock
from services.agent_assessments import assessment_context
from services.agent_generation_budget import PaidPlan, active_budget, revision
from services.agent_generation_recovery import verify_checkpoint, scenario_request
from services.agent_remaining_cost import quote, configured_rates
from services.guided_path import generate_activity
from test_agent_remaining_cost import empatia


def fixture():
    s = empatia()
    s.update(id='session', userId='author', projectId='partial', step='media_configured')
    media = {str(i): {'interactiveAssessment': {'enabled': True, 'questionCount': 3, 'images': True, 'adaptiveMode': True}} for i in (12, 13, 14)}
    s['mediaConfig'] = media
    assets, scenarios = [], []
    builder = lambda keyword, slide: 'faithful prompt:' + keyword
    for index, slide in enumerate(s['storyboard']['slides']):
        slide['title'] = f'Slide {index}'
        if slide['type'] == 'content':
            assets.append('ai_img_' + hashlib.md5(builder(slide['title'], slide).encode()).hexdigest()[:12] + '.png')
        if slide['type'] == 'scenario':
            filename = f'ai_img_{index:012x}.png'
            assets.append(filename)
            scenarios.append({'id': f'scenario-{index}', 'project_id': 'partial', 'config': scenario_request(slide, {}),
                              'nodes': [{'id': 'first', 'imageUrl': '/api/projects/partial/assets/' + filename}]})
    q = quote(s, {'available': True, 'rate': 5.6853}, configured_rates({'OPENAI_API_KEY': 'test-only'}))
    s['generationBudgetApproval'] = {'id': 'approval', 'consumedAt': 'confirmed', 'revision': revision(s), 'quote': q, 'ceilingBrl': 8.11}
    s['generationPaidOperations'] = ([{'kind': 'image', 'ordinal': i + 1, 'reservedUsd': .051} for i in range(9)] +
                                     [{'kind': 'scenario_text', 'ordinal': i + 1, 'reservedUsd': .09} for i in range(3)])
    project = {'id': 'partial', 'userId': 'author', 'agentSessionId': 'session', 'status': 'error'}
    return s, project, assets, scenarios, builder


def test_ready_checkpoint_reuses_all_outputs_and_only_reserves_pending_work():
    args = fixture()
    before = copy.deepcopy(args[:4])
    manifest = verify_checkpoint(*args)
    assert manifest['available'] and manifest['reusedImages'] == 9 and manifest['reusedScenarios'] == 3
    assert manifest['pendingImages'] == 9 and manifest['pendingAssessmentCalls'] == 3
    s = args[0]
    plan = PaidPlan(s['generationBudgetApproval'], lambda e: None, s['generationPaidOperations'], manifest)
    assert plan.counts == {'image': 9, 'scenario_text': 3}
    with pytest.raises(ValueError): plan.reserve('scenario_text')
    for _ in range(9): plan.reserve('image')
    with pytest.raises(ValueError): plan.reserve('image')
    assert args[:4] == before


@pytest.mark.parametrize('change', ['missing_file', 'unknown_send', 'already_sent_assessment', 'different_owner', 'changed_revision', 'missing_scenario'])
def test_ambiguous_or_changed_outputs_block_recovery(change):
    s, p, assets, scenarios, builder = fixture()
    if change == 'missing_file': assets.pop()
    if change == 'unknown_send': s['generationPaidOperations'].append({'kind': 'image', 'ordinal': 10, 'reservedUsd': .051})
    if change == 'already_sent_assessment': s['generationPaidOperations'].append({'kind': 'assessment_text', 'ordinal': 1, 'reservedUsd': .07})
    if change == 'different_owner': p['userId'] = 'someone-else'
    if change == 'changed_revision': s['storyboard']['slides'][0]['title'] = 'Changed'
    if change == 'missing_scenario': scenarios.pop()
    assert not verify_checkpoint(s, p, assets, scenarios, builder)['available']


def test_adaptation_context_preserves_semantic_questions_without_player_code():
    questions = [{'prompt': 'O que diferencia observação de julgamento?', 'options': ['Fato', 'Suposição'], 'correct': 0, 'explanation': 'Observe o fato.'}]
    source = {'sourceExcerpt': 'Escutar antes de julgar.', 'assessmentActivity': {'questions': questions},
              'elements': [{'type': 'html', 'htmlContent': '<style>' + 'player-css;' * 20000 + '</style><script>technical-player</script>'}]}
    before = copy.deepcopy(source)
    context = assessment_context(source)
    assert len(context) < 500 and 'O que diferencia' in context and 'Observe o fato.' in context
    assert 'technical-player' not in context and 'player-css' not in context
    assert source == before


@pytest.mark.asyncio
async def test_budget_failure_preserves_original_error_and_never_requests_second_send():
    ask = AsyncMock(side_effect=ValueError('Pedido excede 4000 tokens ANTES do envio.'))
    token = active_budget.set(object())
    try:
        with pytest.raises(ValueError, match='ANTES do envio'):
            await generate_activity({'guidedRequest': 'assessment'}, {'questionsPerUnit': 3, 'units': []}, 'Fonte', ask)
    finally:
        active_budget.reset(token)
    ask.assert_awaited_once()


@pytest.mark.asyncio
async def test_confirmed_image_reuse_returns_same_asset_without_provider_call(monkeypatch):
    from services import ai_agent
    source = {'title': 'Escuta ativa', 'elements': []}
    prompt = ai_agent._build_contextual_image_prompt('Empatia', source)
    filename = 'ai_img_' + hashlib.md5(prompt.encode()).hexdigest()[:12] + '.png'
    s, *_ = fixture()
    plan = PaidPlan(s['generationBudgetApproval'], lambda e: None, s['generationPaidOperations'],
                    {'projectId': 'partial', 'readyImages': [filename]})
    provider = AsyncMock(side_effect=AssertionError('Must not generate'))
    monkeypatch.setattr(ai_agent, '_openai_image_bytes', provider)
    token = active_budget.set(plan)
    try:
        assert await ai_agent._fetch_stock_image('Empatia', '/unused', 'partial', source) == '/api/projects/partial/assets/' + filename
    finally:
        active_budget.reset(token)
    provider.assert_not_awaited()


@pytest.mark.asyncio
async def test_real_builder_reuses_saved_scenario_id_without_any_generation(monkeypatch):
    from services import ai_agent, scenario_service
    from routes import agent
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    s, project, assets, scenarios, _ = fixture()
    source = copy.deepcopy(next(slide for slide in s['storyboard']['slides'] if slide['type'] == 'scenario'))
    doc = copy.deepcopy(scenarios[0]); doc.update(title='Cenário salvo', description='Reutilizar')
    collection = SimpleNamespace(find=MagicMock(return_value=[doc]), insert_one=MagicMock())
    monkeypatch.setattr(agent, '_get_bg_db', lambda: SimpleNamespace(scenarios=collection))
    monkeypatch.setattr(ai_agent, '_get_motor_db', AsyncMock(return_value=None))
    generate = AsyncMock(side_effect=AssertionError('Must not regenerate scenario'))
    monkeypatch.setattr(scenario_service, 'generate_scenario_with_ai', generate)
    plan = PaidPlan(s['generationBudgetApproval'], lambda e: None, s['generationPaidOperations'], {'projectId': 'partial', 'readyImages': assets})
    token = active_budget.set(plan)
    try:
        result = await ai_agent.generate_course_from_storyboard('session', {'slides': [source]}, {}, project_id='partial')
    finally:
        active_budget.reset(token)
    generate.assert_not_awaited(); collection.insert_one.assert_not_called()
    assert doc['id'] in str(result['slides'][0]['elements'])
