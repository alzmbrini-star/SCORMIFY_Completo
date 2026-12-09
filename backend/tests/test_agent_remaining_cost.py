import copy
import json
import pytest

from services.agent_remaining_cost import quote, configured_rates

FX = {'available': True, 'rate': 5.7726, 'asOfDate': '2026-12-08', 'source': 'TEST ONLY'}
# Synthetic prices test arithmetic, not production tariffs.
RATES = {kind: {'model': 'test', 'unitUsd': rate, 'source': 'test-only'} for kind, rate in
         [('contextual_image', .1), ('scenario_text', .05), ('assessment_text', .03),
          ('narration_character', .0001), ('leonardo_image', .02)]}


def empatia():
    slides = [{'type': 'title'}] + [{'type': 'content'} for _ in range(6)]
    slides += [{'type': 'quiz', 'quizQuestions': [{'prompt': 'saved'}]} for _ in range(2)]
    slides += [{'type': 'scenario', 'elements': [{'type': 'scenario', 'content': 'Approved review script'}]} for _ in range(3)]
    slides += [{'type': 'interactive_assessment', 'assessmentRequest': {'questionCount': 3, 'images': False},
                'assessmentActivity': {'questions': [{'prompt': str(i)} for i in range(3)]}} for _ in range(3)]
    slides += [{'type': 'summary'}]
    return {'id': 'draft-only', 'config': {}, 'storyboard': {'slides': slides}, 'mediaConfig': {}}


def counts(result):
    return {i['kind']: i['quantity'] for i in result['items']}


def test_empatia_complete_scope_is_18_images_and_three_trees_without_repeated_questions():
    s = empatia()
    before = copy.deepcopy(s)
    result = quote(s, FX, RATES, include_assessment_images=True)
    c = counts(result)
    assert result['totalSlides'] == 16
    assert [c[k] for k in ('content_image', 'assessment_image', 'scenario_image', 'scenario_text')] == [6, 9, 3, 3]
    assert c['assessment_text'] == 0
    assert result['reused'] == {'storyboardSlides': 16, 'assessmentQuestions': 9}
    assert result['estimatedBrl'] == sum(i['brl'] for i in result['items'])
    assert result['estimatedBrl'] == 11.26
    assert s == before


def test_disabled_image_choice_is_not_implicitly_enabled():
    result = quote(empatia(), FX, RATES)
    assert counts(result)['assessment_image'] == 0


def test_live_unsaved_none_choices_override_defaults_and_are_not_saved():
    s = empatia()
    media = {str(i): {'type': 'none'} for i in range(1, 7)}
    assert counts(quote(s, FX, RATES, media))['content_image'] == 0
    assert s['mediaConfig'] == {}


def test_explicit_cover_selection_is_counted_but_default_cover_reuses():
    s = empatia()
    assert counts(quote(s, FX, RATES))['content_image'] == 6
    assert counts(quote(s, FX, RATES, {'0': {'type': 'ai_image'}}))['content_image'] == 7


@pytest.mark.parametrize('value', [None, -1, float('nan'), float('inf'), 'invalid'])
def test_invalid_missing_prices_never_produce_a_total(value):
    rates = copy.deepcopy(RATES)
    rates['contextual_image']['unitUsd'] = value
    result = quote(empatia(), FX, rates, include_assessment_images=True)
    assert not result['complete'] and result['estimatedBrl'] is None
    assert 'Imagens das avaliações' in result['missingPrices']


def test_missing_fx_is_not_fixed_or_zero_fallback():
    result = quote(empatia(), {'available': False}, RATES)
    assert not result['complete'] and result['estimatedBrl'] is None


def test_prices_without_source_or_model_are_not_trusted():
    assert not quote(empatia(), FX, {'contextual_image': {'unitUsd': .1}})['complete']


def test_changed_question_count_budgets_only_required_question_rebuild():
    s = empatia()
    media = {'12': {'interactiveAssessment': {'enabled': True, 'questionCount': 4, 'images': True}}}
    result = quote(s, FX, RATES, media)
    assert counts(result)['assessment_text'] == 1
    assert result['reused']['assessmentQuestions'] == 6


def test_new_unsupported_paid_media_never_hidden_as_zero_cost():
    result = quote(empatia(), FX, RATES, {'1': {'type': 'kling'}})
    assert not result['complete'] and 'Mídia paga: kling' in result['missingPrices']


def test_price_profile_must_match_generator_model():
    env = {'OPENAI_API_KEY': 'PRESENT-NOT-A-REAL-KEY', 'OPENAI_IMAGE_MODEL': 'actual-model',
           'AGENT_ESTIMATE_RATES_JSON': json.dumps({'contextual_image': {'model': 'wrong-model', 'unitUsd': .01, 'source': 'test'}})}
    assert 'contextual_image' not in configured_rates(env)
    env['OPENAI_IMAGE_MODEL'] = 'wrong-model'
    assert configured_rates(env)['contextual_image']['unitUsd'] == .01


def test_pure_quote_never_mentions_analysis_or_storyboard_as_paid_items():
    result = quote(empatia(), FX, RATES)
    assert not any(i['kind'] in ('analysis', 'structure', 'storyboard') for i in result['items'])


def test_verified_default_profile_and_explicit_provisions():
    rates = configured_rates({'OPENAI_API_KEY': 'PRESENT-NOT-A-REAL-KEY'})
    result = quote(empatia(), {**FX, 'rate': 5.6853}, rates, include_assessment_images=True)
    assert result['complete'] and result['estimatedBrl'] == 6.76
    assert result['suggestedReserveBrl'] == 1.35
    assert 'provisão' in rates['contextual_image']['basis']
    assert 'contextual_image' not in configured_rates({'OPENAI_API_KEY': 'present', 'OPENAI_IMAGE_QUALITY': 'high'})
