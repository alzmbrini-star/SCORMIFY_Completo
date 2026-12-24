import ast
import asyncio
import base64
import copy
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request

from services.astryx_agent import build_elements, TEMPLATE
from services.astryx_gradients import clear, DARK_MODEL, PALETTES, STYLE_ID
from services.editor_astryx_gradients import EditorGradientRequest, plan, preview, revision
from services.slide_layouts import token, transform, unpack


def lesson(n, composition=None):
    text = '<ol><li>Observar</li><li>Escutar</li><li>Combinar</li></ol>'
    slide = {'id': n, 'title': 'Jornada de teste', 'contentType': 'content', 'duration': 9,
             'order': 0, 'width': 1920, 'height': 820}
    source = {'title': slide['title'], 'type': 'content', 'elements': [{'type': 'text', 'content': text}]}
    slide['elements'] = build_elements(source, TEMPLATE['palette'])
    slide['elements'][0].update(animations=[{'type': 'entrance', 'effect': 'fade'}], timelineMotion={'enabled': True})
    return transform(slide, composition)[0] if composition else slide


def project():
    return {'id': 'p', 'name': 'Teste local', 'updatedAt': 'saved', 'course': {'slides': [
        lesson('journey', 'astryx-journey'), lesson('reading'),
        {**lesson('assessment'), 'contentType': 'quiz'},
        {'id': 'native', 'elements': [{'type': 'text', 'content': 'Original'}]},
        {**lesson('locked'), 'annotations': [{'id': 'original'}]},
    ]}}


def separate_image():
    return {'id': 'image-layer', 'type': 'image', 'src': '/api/projects/p/assets/salva.png',
            'x': 900, 'y': 70, 'width': 820, 'height': 600, 'zIndex': 3,
            'animations': [{'type': 'entrance', 'effect': 'fade', 'delay': 0.25}]}


@pytest.mark.parametrize('intensity,stop_index', [('soft', 3), ('visible', 4)])
def test_scope_changes_only_one_style_without_reconstruction(intensity, stop_index):
    p = project()
    e = p['course']['slides'][0]['elements'][0]
    e['htmlContent'] = '__B64__:' + base64.b64encode(e['htmlContent'].encode()).decode()
    before = copy.deepcopy(p)
    data = EditorGradientRequest(slideIds=['journey'], intensity=intensity)
    changes, rows, selected = plan(p, data)
    key = 'course.slides.0.elements.0.htmlContent'
    assert list(changes) == [key] and selected == [0]
    assert rows[0]['gradient'] == 'oceano'   # suggested from existing composition
    raw, encoded = unpack(changes[key])
    assert encoded and clear(raw) == unpack(e['htmlContent'])[0] and p == before
    assert raw.count(STYLE_ID) == 1 and PALETTES['oceano'][stop_index] in raw
    assert '--ax-surface:#222d3c' in raw and 'counter(ax-dark-module,decimal-leading-zero)' in raw
    e['htmlContent'] = changes[key]
    assert not plan(p, data)[0]  # identical choice does not write again
    restored, _, _ = plan(p, EditorGradientRequest(slideIds=['journey'], gradient='original'))
    assert restored[key] == before['course']['slides'][0]['elements'][0]['htmlContent']


@pytest.mark.parametrize('image_index,intensity', [(0, 'soft'), (1, 'visible')])
def test_saved_mixed_astryx_preview_preserves_separate_image_and_layer_order(image_index, intensity):
    p = project()
    slide = p['course']['slides'][1]
    slide['elements'].insert(image_index, separate_image())
    lesson_index = 1 - image_index
    key = f'course.slides.1.elements.{lesson_index}.htmlContent'
    data = EditorGradientRequest(slideIds=['reading'], intensity=intensity)
    before = copy.deepcopy(p)
    assert transform(slide, 'astryx-editorial')[1:] == (False, 'Composição mista preservada.')
    changes, rows, candidates = plan(p, data)
    assert candidates == [1] and list(changes) == [key]
    assert rows[0]['eligible'] and 'imagens em camadas separadas' in rows[0]['reason']
    original = slide['elements'][lesson_index]['htmlContent']
    assert clear(unpack(changes[key])[0]) == unpack(original)[0]

    result = preview(p, data, 'https://example.com')
    marker = 'var courseData = '
    course, _ = json.JSONDecoder().raw_decode(result['html'].split(marker, 1)[1])
    rendered = course['slides'][0]['elements']
    expected = copy.deepcopy(slide['elements'])
    # The player may encode the same HTML to safely embed it in JSON.
    rendered[lesson_index]['htmlContent'] = unpack(rendered[lesson_index]['htmlContent'])[0]
    expected[lesson_index]['htmlContent'] = unpack(changes[key])[0]
    expected[image_index]['src'] = 'https://example.com' + expected[image_index]['src']
    assert rendered == expected  # image URL, dimensions, layer position and both motion settings
    assert result['eligible'] == result['changed'] == 1 and p == before

    slide['elements'][lesson_index]['htmlContent'] = changes[key]
    assert plan(p, data)[0] == {}
    assert plan(p, data.model_copy(update={'gradient': 'original'}))[0] == {key: original}


@pytest.mark.parametrize('layer', [
    {'type': 'image', 'locked': True},
    {'type': 'image', 'hyperlink': '/another-slide'},
    {'type': 'video'},
    {'type': 'text', 'content': 'Untouched'},
    {'type': 'html', 'htmlContent': '<p>Independent layer</p>'},
    {'type': 'html', 'htmlContent': '<main data-astryx-lesson="2">Another lesson</main>'},
])
def test_mixed_compatibility_does_not_bypass_protected_or_non_image_layers(layer):
    p = project()
    p['course']['slides'][1]['elements'].append(layer)
    changes, rows, candidates = plan(p, EditorGradientRequest(slideIds=['reading']))
    assert not changes and not candidates and not rows[0]['eligible']


def test_bulk_skips_activities_and_native_slides_and_preview_has_no_side_effects():
    p = project()
    p['course']['slides'][1]['elements'][0]['htmlContent'] = p['course']['slides'][1]['elements'][0]['htmlContent'].replace('</main>', '<img src="/api/projects/p/assets/salva.png"></main>')
    before = copy.deepcopy(p)
    data = EditorGradientRequest(intensity='visible', previewIndex=1)
    changes, rows, _ = plan(p, data)
    assert list(changes) == [f'course.slides.{i}.elements.0.htmlContent' for i in (0, 1)]
    assert [(r['eligible'], r.get('gradient')) for r in rows] == [(True, 'oceano'), (True, 'safira'), (False, None), (False, None), (False, None)]
    result = preview(p, data, 'https://example.com')
    docs = [base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', result['html'])]
    assert any(PALETTES['safira'][4] in d and 'https://example.com/api/projects/p/assets/salva.png' in d for d in docs)
    assert result['eligible'] == result['changed'] == 2 and p == before
    assert revision(p, data) == revision(p, data.model_copy(update={'previewIndex': 0}))
    for diff in ({'gradient':'iris'}, {'intensity':'soft'}, {'slideIds':['journey']}):
        assert revision(p, data) != revision(p, data.model_copy(update=diff))
    with pytest.raises(ValueError):
        plan(p, EditorGradientRequest(slideIds=['missing']))


def test_existing_illustrated_journey_keeps_original_art_and_uses_solid_cards():
    p = project()
    s = p['course']['slides'][0]
    s.pop('presentationLayout')
    e = s['elements'][0]
    raw = e['htmlContent'].replace('<main ', '<main id="emp-journey-slide" ', 1)
    raw = raw.replace('<ol><li>', '<ol class="ej-route"><li class="ej-stage"><svg><path d="M0 0"/></svg>')
    e['htmlContent'] = raw
    changes, rows, _ = plan(p, EditorGradientRequest(slideIds=['journey'], intensity='visible'))
    rendered = changes['course.slides.0.elements.0.htmlContent']
    assert rows[0]['gradient'] == 'oceano' and clear(rendered) == raw
    assert '>.ej-stage{box-sizing:border-box;background:var(--ax-surface)' in rendered
    assert 'counter(ax-dark-module' not in rendered


def _routes(db):
    path = Path(__file__).resolve().parents[1] / 'routes/projects_crud.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    nodes = [node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name.startswith('editor_astryx_gradient_')]
    for node in nodes:
        node.decorator_list = []
        node.args.defaults = [ast.Constant(None)]
    def role(user):
        if user.get('viewer'):
            raise HTTPException(403, 'Viewer')
    async def authorized(pid, user):
        assert pid == 'p'
        if user.get('denied'):
            raise HTTPException(403, 'Other project')
    ns = {'db': db, 'HTTPException': HTTPException, 'Request': Request, 'EditorGradientRequest': EditorGradientRequest,
          '_astryx_editor': role, 'load_authorized_project': authorized, 'now_utc': lambda: datetime.now(timezone.utc)}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(path), 'exec'), ns)
    return ns['editor_astryx_gradient_preview'], ns['editor_astryx_gradient_apply']


def test_routes_require_review_and_protect_unselected_slides_and_concurrent_changes(monkeypatch):
    db = SimpleNamespace(project=project(), writes=[])
    db.project['course']['slides'][0]['elements'].insert(0, separate_image())
    async def find_one(*args):
        return copy.deepcopy(db.project)
    async def update_one(guard, patch):
        matched = guard == {key: db.project[key] for key in ('id', 'course', 'updatedAt')}
        if matched:
            db.writes.append(patch)
        return SimpleNamespace(matched_count=int(matched))
    db.projects = SimpleNamespace(find_one=find_one, update_one=update_one)
    records = []
    race = False
    async def backup(_, original, uid, changes):
        records.append((original, uid, changes))
        if race:
            db.project['updatedAt'] = 'changed-during-confirmation'
        return 'local-backup'
    monkeypatch.setattr('services.layout_recovery.backup_layout_source', backup)
    show, apply = _routes(db)
    async def run():
        nonlocal race
        data = EditorGradientRequest(slideIds=['journey'], gradient='iris')
        for u in ({'viewer': True}, {'denied': True}):
            with pytest.raises(HTTPException, match='403'):
                await show('p', data, None, u)
            with pytest.raises(HTTPException, match='403'):
                await apply('p', data, u)
        reviewed = await show('p', data, None, {})
        assert reviewed['changed'] == 1 and not records and not db.writes
        with pytest.raises(HTTPException, match='409'):
            await apply('p', data, {})
        legacy_token = token(db.project, f'editor-gradient:{DARK_MODEL}:{data.gradient}:{data.intensity}', data.slideIds)
        with pytest.raises(HTTPException, match='409'):
            await apply('p', data.model_copy(update={'confirm': True, 'fingerprint': legacy_token}), {})
        data = data.model_copy(update={'confirm': True, 'fingerprint': reviewed['fingerprint']})
        with pytest.raises(HTTPException, match='409'):
            await apply('p', data.model_copy(update={'intensity':'visible'}), {})
        assert not db.writes and not records
        result = await apply('p', data, {'user_id': 'editor'})
        assert result['changed'] == 1 and result['backupId'] == 'local-backup'
        assert len(db.writes) == len(records) == 1
        assert set(db.writes[0]['$set']) == {'updatedAt', 'course.slides.0.elements.1.htmlContent'}
        race = True
        with pytest.raises(HTTPException, match='409'):
            await apply('p', data, {})
        assert len(db.writes) == 1
    asyncio.run(run())


@pytest.mark.asyncio
async def test_new_exports_include_editor_style_and_preserve_existing_document(tmp_path):
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    s = lesson('s', 'astryx-journey')
    p = {'id': 'gradients-test', 'name': 'Teste local', 'enableVlibras': False, 'course': {'slides': [s]}}
    assets = tmp_path / p['id'] / 'assets'
    assets.mkdir(parents=True)
    old = s['elements'][0]['htmlContent']
    s['elements'][0]['htmlContent'] = plan(p, EditorGradientRequest(intensity='visible'))[0]['course.slides.0.elements.0.htmlContent']
    standalone = await generate_standalone_html(p, str(assets))
    docs = [base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', standalone)]
    archive = export_scorm_package(Project(**p), str(tmp_path), str(tmp_path))
    with zipfile.ZipFile(archive) as z:
        scorm = unpack(json.loads(z.read('course.json'))['slides'][0]['elements'][0]['htmlContent'])[0]
    assert any(STYLE_ID in d and PALETTES['oceano'][4] in d for d in docs)
    assert STYLE_ID in scorm and PALETTES['oceano'][4] in scorm
    assert clear(s['elements'][0]['htmlContent']) == old


def test_tutor_explains_confirmation_editable_scope_and_exports():
    from services.creator_guide import search_topics, topics_for
    all_topics = topics_for({'role': 'super_admin', 'permissions': {'agent': True}})
    found = search_topics('Como usar degradê escuro com cartões sólidos no Editor?', all_topics)
    tip = next(t for t in found if t['id'] == 'editor-astryx-gradients')
    for answer in ('Suave', 'Mais visível', 'Todos os slides compatíveis', 'Confirmar e aplicar fundo Astryx',
                   'imagens em camadas separadas', 'não libera mudanças de composição', 'não consome créditos', 'HTML e SCORM'):
        assert answer in ' '.join(tip['steps'])
