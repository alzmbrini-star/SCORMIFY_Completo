import copy
import pytest
from test_agent_generation_recovery import fixture
from services.agent_generation_recovery import verify_checkpoint
from services.agent_generation_budget import PaidPlan, adaptive_response_format


def prepared():
    args = fixture()
    s = args[0]
    items = s['generationBudgetApproval']['quote']['items']
    next(i for i in items if i['kind'] == 'assessment_text')['quantity'] = 1
    s['generationPaidOperations'].append({'kind': 'assessment_text', 'ordinal': 1, 'reservedUsd': .07})
    return args


def test_explicit_additional_attempt_keeps_old_cost_and_only_one_new_send():
    args = prepared(); s = args[0]; a = s['generationBudgetApproval']
    pending = verify_checkpoint(*args)
    assert pending['requiresAdditionalApproval'] and not pending['available']
    a['additionalAssessmentAttempt'] = {'count': 1, 'revision': a['revision'], 'afterOperations': copy.deepcopy(s['generationPaidOperations'])}
    manifest = verify_checkpoint(*args)
    assert manifest['available'] and manifest['pendingImages'] == 9 and manifest['pendingAssessmentCalls'] == 1
    records = []
    plan = PaidPlan(a, records.append, s['generationPaidOperations'], manifest)
    plan.reserve('assessment_text')
    assert records[0]['ordinal'] == 2
    with pytest.raises(ValueError): plan.reserve('assessment_text')
    with pytest.raises(ValueError): plan.reserve('scenario_text')
    for _ in range(9): plan.reserve('image')
    with pytest.raises(ValueError): plan.reserve('image')
    assert float(plan.reserved) == pytest.approx(1.328)
    s['generationPaidOperations'].append(records[0])
    assert not verify_checkpoint(*args)['available']


def test_structured_schema_has_three_genuine_levels_without_relabeling():
    questions = adaptive_response_format()['json_schema']['schema']['properties']['questions']
    assert questions['required'] == ['easy', 'intermediate', 'advanced']
    for name, level in zip(questions['required'], [1, 2, 3]):
        assert questions['properties'][name]['properties']['difficulty']['enum'] == [level]


@pytest.mark.asyncio
async def test_approved_production_blocks_unplanned_automatic_suggestions(monkeypatch):
    from routes import agent
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    collection = SimpleNamespace(find_one=AsyncMock(return_value={'generationBudgetApproval': {'id': 'approved'}}), update_one=AsyncMock())
    monkeypatch.setattr(agent, '_get_bg_motor_db', AsyncMock(return_value=SimpleNamespace(agent_sessions=collection)))
    await agent._generate_improvement_suggestions('session', 'project')
    assert 'Nenhuma chamada adicional' in str(collection.update_one.call_args)
