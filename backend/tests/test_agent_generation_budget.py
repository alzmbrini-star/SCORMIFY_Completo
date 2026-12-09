import copy
from decimal import Decimal
import pytest
from services.agent_generation_budget import PaidPlan, revision, active_budget
from services.agent_assessments import reusable_assessment
from services.agent_remaining_cost import quote, configured_rates
from test_agent_remaining_cost import empatia, counts


def prepared():
    s = empatia()
    media = {str(i): {'interactiveAssessment': {'enabled': True, 'questionCount': 3, 'images': True, 'adaptiveMode': True}}
             for i in (12, 13, 14)}
    s['mediaConfig'] = media
    rates = configured_rates({'OPENAI_API_KEY': 'test-only'})
    q = quote(s, {'available': True, 'rate': 5.6853}, rates)
    return s, {'quote': q, 'ceilingBrl': 8.11}


def test_adaptive_plan_fits_approved_reference_without_hidden_regeneration():
    s, approval = prepared()
    before = copy.deepcopy(s)
    assert approval['quote']['estimatedBrl'] == 7.95
    assert counts(approval['quote'])['assessment_text'] == 3
    assert s == before


def test_saved_real_levels_reused_but_uniform_labels_are_not():
    options = {'questionCount': 3, 'adaptiveMode': True}
    spec = {'questions': [{'difficulty': level, 'learningObjective': 'Escutar', 'reinforcement': 'Pergunte antes de julgar.'} for level in (1, 2, 3)]}
    assert reusable_assessment(spec, options)
    spec['questions'][0]['difficulty'] = 2
    assert not reusable_assessment(spec, options)


def test_paid_plan_reserves_once_before_each_call_and_never_refunds_unknown_sends():
    _, approval = prepared()
    records = []
    plan = PaidPlan(approval, records.append)
    for _ in range(18): plan.reserve('image')
    for _ in range(3): plan.reserve('scenario_text')
    for _ in range(3): plan.reserve('assessment_text')
    assert len(records) == 24
    assert plan.reserved == Decimal('1.398')
    with pytest.raises(ValueError): plan.reserve('image')
    with pytest.raises(ValueError): plan.reserve('scenario_text')
    assert len(records) == 24


def test_failed_pre_send_persistence_blocks_request():
    _, approval = prepared()
    def fail(event): raise RuntimeError('database unavailable')
    plan = PaidPlan(approval, fail)
    with pytest.raises(RuntimeError): plan.reserve('image')
    assert plan.reserved == 0


def test_plan_blocks_model_changes_and_budget_exhaustion_before_send():
    _, approval = prepared()
    records = []
    plan = PaidPlan({**approval, 'ceilingBrl': .01}, records.append)
    with pytest.raises(ValueError): plan.reserve('image')
    with pytest.raises(ValueError): plan.image({'model': 'other', 'size': '1536x1024', 'quality': 'medium', 'n': 1})
    assert records == []


def test_changed_media_or_storyboard_invalidates_approval():
    s, _ = prepared()
    before = revision(s)
    s['mediaConfig']['12']['interactiveAssessment']['images'] = False
    assert revision(s) != before
    assert active_budget.get() is None


def test_provider_failure_blocks_later_unstarted_operations():
    _, approval = prepared()
    plan = PaidPlan(approval, lambda e: None)
    plan.blocked = True
    with pytest.raises(ValueError): plan.reserve('image')
    assert not plan.counts


@pytest.mark.asyncio
async def test_budgeted_text_uses_one_http_send_and_explicit_token_limit(monkeypatch):
    import httpx
    sent = []
    class Client:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, url, **kw):
            sent.append(kw['json'])
            return httpx.Response(200, request=httpx.Request('POST', url), json={'choices': [{'finish_reason': 'stop', 'message': {'content': '{"ok":true}'}}]})
    monkeypatch.setattr(httpx, 'AsyncClient', Client)
    monkeypatch.setenv('OPENAI_API_KEY', 'test-only')
    monkeypatch.setenv('OPENAI_TEXT_MODEL', 'gpt-4o')
    monkeypatch.setenv('OPENAI_SCENARIO_MODEL', 'gpt-4o')
    _, approval = prepared()
    plan = PaidPlan(approval, lambda e: None)
    assert await plan.chat('assessment_text', 'JSON only', 'Prepare questions') == '{"ok":true}'
    assert len(sent) == 1 and sent[0]['max_tokens'] == 6000


@pytest.mark.asyncio
async def test_approved_images_never_fall_back_to_another_paid_provider(monkeypatch):
    from services import ai_agent
    from unittest.mock import AsyncMock
    first = AsyncMock(side_effect=ValueError('provider failed'))
    other = AsyncMock(return_value=b'unapproved')
    monkeypatch.setattr(ai_agent, '_openai_image_bytes', first)
    monkeypatch.setattr(ai_agent, '_legacy_gemini_image_bytes', other)
    monkeypatch.setattr(ai_agent, '_leonardo_image_bytes', other)
    _, approval = prepared()
    token = active_budget.set(PaidPlan(approval, lambda e: None))
    try:
        assert await ai_agent._fetch_stock_image('Example', '/unused', 'new-project') is None
    finally:
        active_budget.reset(token)
    first.assert_awaited_once()
    other.assert_not_awaited()
