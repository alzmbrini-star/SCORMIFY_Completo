import copy
import json
from pathlib import Path
import pytest
from services import comic_course as comic


def lesson():
    return {'panels': [
        {'scene': 'Lucas diante de uma entrega pendente.', 'caption': 'Uma mensagem curta.',
         'dialogues': [{'speaker': 'Lucas', 'text': 'Ainda não sei o contexto.', 'kind': 'thought'}]},
        {'scene': 'Dani conversa com Lucas.', 'caption': 'Buscar informações antes de julgar.',
         'dialogues': [{'speaker': 'Dani', 'text': 'Vamos combinar o prazo?', 'kind': 'speech'}]}],
        'takeaway': 'Buscar contexto ajuda a distinguir observação de julgamento.',
        'interaction': {'prompt': 'Qual mensagem busca contexto?', 'correct': 1,
            'choices': [{'text': 'Você nunca ajuda!', 'feedback': 'Isso atribui intenção sem verificar.'},
                        {'text': 'Quando podemos combinar a revisão?', 'feedback': 'A pergunta abre espaço para um combinado.'}]}}


def session():
    return {'id': 'local-only', 'userId': 'owner', 'step': 'storyboarded',
        'config': {'visualCourseMode': 'comic_course'},
        'storyboard': {'slides': [{'id': 'c', 'type': 'content', 'title': 'Antes de julgar', 'comicLesson': lesson(),
            'elements': [{'type': 'text', 'content': '<p>Explicação completa original: observação e interpretação são diferentes e buscar contexto pode ajudar a construir um acordo.</p>'}]},
            {'id': 'q', 'type': 'quiz', 'quizQuestions': [{'text': 'Pergunta original', 'score': 3}]},
            {'id': 'a', 'type': 'interactive_assessment', 'assessmentActivity': {'questions': []}},
            {'id': 's', 'type': 'scenario', 'nodes': [{'id': 'original'}]}]},
        'mediaConfig': {'0': {'type': 'none'}}}


def test_default_is_inert_and_cast_has_unique_names():
    assert not comic.enabled({}) and comic.instructions({}) == ''
    assert comic.specifications({}, {}) == {}
    comic.check_approval({})
    with pytest.raises(ValueError):
        comic.options({'comicOptions': {'characters': [p.model_dump() for p in [comic.options({}).characters[0]] * 2]}})


@pytest.mark.parametrize('change', [
    lambda x: x.update(panels=[]),
    lambda x: x['panels'][0]['dialogues'][0].update(speaker='Pessoa não aprovada'),
    lambda x: x['panels'][0]['dialogues'][0].update(kind='script'),
    lambda x: x['interaction'].update(correct=3),
    lambda x: x['interaction'].update(correct=True),
    lambda x: x['interaction'].update(choices=[]),
    lambda x: x.update(takeaway=''),
    lambda x: x.update(script='alert(1)'),
])
def test_invalid_contract_blocks_without_fabrication(change):
    value = lesson(); change(value)
    with pytest.raises(ValueError):
        comic.validate(value, session()['config'])


def test_revision_preserves_lessons_activities_and_source_data():
    s = session(); before = copy.deepcopy(s)
    edits = comic.specifications(s['storyboard'], s['config'])
    edits['0']['panels'][0]['dialogues'][0]['text'] = 'Vou perguntar antes de concluir.'
    result = comic.revised_storyboard(s, edits)
    assert s == before and result['slides'][1:] == s['storyboard']['slides'][1:]
    assert result['slides'][0]['elements'] == s['storyboard']['slides'][0]['elements']
    assert comic.revision(s) != comic.revision({**s, 'storyboard': result})
    assert 'each of 2 panels' in result['slides'][0]['imageKeywords']
    assert 'NO text' in result['slides'][0]['imageKeywords']
    with pytest.raises(ValueError):
        comic.revised_storyboard(s, {})


def test_approval_requires_matching_revision_budget_and_never_replaces():
    s = session()
    with pytest.raises(ValueError): comic.check_approval(s)
    s['comicApproval'] = {'revision': comic.revision(s)}
    with pytest.raises(ValueError, match='orçamento'): comic.check_approval(s)
    s['generationBudgetApproval'] = {'id': 'existing-test-only'}
    comic.check_approval(s)
    with pytest.raises(ValueError): comic.check_approval(s, replace=True)
    s['storyboard']['slides'][0]['title'] = 'Changed'
    with pytest.raises(ValueError): comic.check_approval(s)


@pytest.mark.parametrize('media', ['gallery_image', 'leonardo', 'heygen', 'video', 'brand_library_image'])
def test_unsupported_paid_media_or_photos_cannot_bypass_quote(media):
    with pytest.raises(ValueError): comic.validate_media(session(), {'0': {'type': media}})


@pytest.mark.parametrize('setting', [{'slideLayouts': {'0': 'split'}}, {'lessonBlockSuggestions': True}, {'contentMode': 'didactic_structuring'}])
def test_protected_modes_and_layouts_are_not_converted(setting):
    s = session(); s['config'].update(setting)
    with pytest.raises(ValueError): comic.specifications(s['storyboard'], s['config'])


def test_render_escapes_copy_and_script_closure_and_does_not_reveal_feedback():
    value = lesson(); value['panels'][0]['dialogues'][0]['text'] = '<img src=x onerror=alert(1)>'
    value['interaction']['choices'][0]['feedback'] = '</script><script>alert(1)</script>'
    document = comic.render(value, '<h1>unsafe</h1>', 'javascript:alert(1)')
    assert '<img src=x' not in document and '&lt;img' in document
    assert '\\u003c/script\\u003e' in document
    assert '<div id="feedback" role="status" aria-live="polite" hidden class="feedback"></div>' in document
    assert '<button id="check" type="button" disabled class="check">' in document
    assert 'javascript:' not in document
    assert 'postMessage' not in document and 'localStorage' not in document


def test_quote_counts_each_panel_and_is_read_only():
    from services.agent_remaining_cost import quote
    s = session(); s['storyboard']['slides'] = s['storyboard']['slides'][:1]
    before = copy.deepcopy(s)
    rates = {'contextual_image': {'unitUsd': .1, 'model': 'test', 'source': 'synthetic'}}
    result = quote(s, {'available': True, 'rate': 5, 'source': 'test'}, rates, {'0': {'type': 'ai_image'}})
    assert result['complete'] and result['estimatedBrl'] == 1
    assert next(i for i in result['items'] if i['kind'] == 'content_image')['quantity'] == 2
    assert s == before


def test_comic_quote_rounds_up_cents_to_cover_the_actual_reservation():
    from decimal import Decimal
    from services.agent_remaining_cost import quote
    s = session(); s['storyboard']['slides'] = s['storyboard']['slides'][:1]
    rates = {'contextual_image': {'unitUsd': .04, 'model': 'test', 'source': 'synthetic'}}
    result = quote(s, {'available': True, 'rate': 5.7868, 'source': 'test'}, rates, {'0': {'type':'ai_image'}})
    assert result['estimatedBrl'] == .47
    assert Decimal(str(result['estimatedBrl'])) / Decimal('5.7868') >= Decimal('.08')


@pytest.mark.asyncio
async def test_real_storyboard_path_has_comic_schema_and_cast_without_paid_calls(monkeypatch):
    from services import ai_agent
    from services.source_coverage import ensure_coverage
    source = 'Unidade 1 Empatia\n\nDistinguir observação de julgamento e combinar prazos claros.'
    structure = ensure_coverage({'modules': []}, source)
    prompts = []
    class Chat:
        async def send_message(self, message):
            prompts.append(message.text)
            rows = json.loads(message.text.split('Slides a gerar: ', 1)[1].split('\n', 1)[0])
            return json.dumps({'slides': [{**s, 'comicLesson': lesson(), 'elements': [{'type': 'text', 'content': '<p>' + ('Compreender observação e julgamento ajuda a ouvir e combinar prazos de forma clara. ' * 8) + '</p>'}]} for s in rows]})
    monkeypatch.setattr(ai_agent, '_new_chat', lambda *a, **kw: Chat())
    result = await ai_agent.generate_storyboard('test-comic', source, structure, session()['config'])
    assert comic.specifications(result, session()['config'])
    assert all('CURSO EM QUADRINHOS' in p for p in prompts)


@pytest.mark.asyncio
async def test_generation_blocks_before_media_without_paid_plan_and_compiles_without_calls(monkeypatch):
    from services import ai_agent
    from services.agent_generation_budget import active_budget
    s = session(); s['storyboard']['slides'] = s['storyboard']['slides'][:2]
    before = copy.deepcopy(s)
    monkeypatch.setattr(ai_agent, '_new_chat', lambda *a, **kw: pytest.fail('No provider calls allowed'))
    with pytest.raises(ValueError, match='orçamento'):
        await ai_agent.generate_course_from_storyboard('test', s['storyboard'], s['config'], media_config=s['mediaConfig'])
    token = active_budget.set(object())  # No paid work selected; any provider path must fail.
    try:
        result = await ai_agent.generate_course_from_storyboard('test', s['storyboard'], s['config'], media_config=s['mediaConfig'])
    finally:
        active_budget.reset(token)
    assert s == before
    element = result['slides'][0]['elements'][0]
    assert element['comicCourseVersion'] == 4 and 'data-comic-course' in element['htmlContent']
    assert element['height']==1080 and result['slides'][0]['height']==1080
    assert result['slides'][0]['autoAdvance'] is False
    assert len(result['quizQuestions']) == 1


def test_guard_and_tutor_wiring():
    from services.creator_guide import GUIDE
    root = Path(__file__).parents[1]
    route = (root/'routes/agent.py').read_text(encoding='utf8')
    assert 'check_comic_approval(s, replace=' in route and 'check_comic_approval(_s, replace=' in route
    topic = next(x for x in GUIDE if x['id'] == 'agent-comic-course')
    assert topic['target'] == 'agent' and 'sem gerar' in ' '.join(topic['steps'])


@pytest.mark.asyncio
async def test_artwork_pipeline_requests_each_panel_once_with_reviewed_cast(monkeypatch, tmp_path):
    from services import ai_agent
    from services.agent_generation_budget import active_budget
    from unittest.mock import AsyncMock
    s = session(); s['storyboard']['slides'] = s['storyboard']['slides'][:1]
    calls = []
    async def image(keyword, *args, **kwargs):
        calls.append(keyword)
        return f'/api/projects/test/assets/panel-{len(calls)}.png'
    monkeypatch.setattr(ai_agent, '_fetch_stock_image', image)
    monkeypatch.setattr(ai_agent, '_get_motor_db', AsyncMock(return_value=None))
    monkeypatch.setattr(ai_agent, '_new_chat', lambda *a, **kw: pytest.fail('No text call allowed'))
    token = active_budget.set(object())
    try:
        result = await ai_agent.generate_course_from_storyboard('test', s['storyboard'], s['config'],
            project_dir=str(tmp_path), project_id='test', media_config={'0': {'type':'ai_image'}})
    finally: active_budget.reset(token)
    assert len(calls) == 2 and calls[0] != calls[1]
    assert all('Lucas' in p and 'Dani' in p and 'single scene' in p for p in calls)
    document = result['slides'][0]['elements'][0]['htmlContent']
    assert 'panel-1.png' in document and 'panel-2.png' in document
    assert 'object-fit:contain' in document


@pytest.mark.asyncio
async def test_html_and_scorm_exports_preserve_interaction_and_do_not_mutate_course(tmp_path):
    import base64, re, zipfile
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from services import ai_agent
    from services.agent_generation_budget import active_budget
    s = session(); s['storyboard']['slides'] = s['storyboard']['slides'][:2]
    token = active_budget.set(object())
    try:
        course = await ai_agent.generate_course_from_storyboard('test', s['storyboard'], s['config'], media_config=s['mediaConfig'])
    finally: active_budget.reset(token)
    project = {'id':'comic-local-test', 'name':'HQ · Teste local sem IA', 'enableVlibras':False,'course':course}
    before = copy.deepcopy(project)
    asset_dir = tmp_path/'comic-local-test'/'assets'; asset_dir.mkdir(parents=True)
    exported = await generate_standalone_html(project, str(asset_dir), questions=course['quizQuestions'])
    docs = [base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', exported)]
    assert any('data-comic-course' in d and 'id="feedback"' in d for d in docs)
    assert any('comic-reader-v4' in d and 'font-weight:800' in d and 'class="dialogues"' in d for d in docs)
    assert all('Prática sem nota formal.' not in d and 'Avance quando estiver pronto.' not in d for d in docs)
    archive = export_scorm_package(Project(**project), str(tmp_path), str(tmp_path), questions=course['quizQuestions'])
    with zipfile.ZipFile(archive) as z:
        data = json.loads(z.read('course.json'))
        assert 'imsmanifest.xml' in z.namelist()
        raw = data['slides'][0]['elements'][0]['htmlContent']
        if raw.startswith('__B64__:'): raw = base64.b64decode(raw[8:]).decode()
        assert 'data-comic-course' in raw and 'role="status" aria-live="polite" hidden' in raw
        assert 'comic-reader-v4' in raw and 'font-weight:800' in raw and 'class="dialogues"' in raw
        assert 'Prática sem nota formal.' not in raw and 'Avance quando estiver pronto.' not in raw
        assert any(e['type'] == 'quiz' for e in data['slides'][1]['elements'])
    assert project == before
