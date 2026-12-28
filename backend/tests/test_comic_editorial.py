import base64
import copy
import json
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock
import zipfile

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
import pytest

from models import Project
from services import comic_editorial as editorial
from services.comic_course import _render_original, render as agent_render
from services.comic_reader import extract, render
from services.html_exporter import generate_standalone_html
from services.scorm_exporter import export_scorm_package
from tests.test_comic_reader import lesson


def source(count):
    record = lesson()
    if count == 2:
        record['panels'][1]['dialogues'].append({'kind': 'speech', 'speaker': 'Lucas', 'text': 'Resposta salva.'})
    else:
        record['panels'].append(copy.deepcopy(record['panels'][0]))
    return record, [f'/api/projects/lesson/assets/frame-{n}.png' for n in range(count)]


def fixture_course():
    slides = [{'id': str(i), 'title': f'Título {i}', 'order': i-1, 'elements': []}
              for i in range(1, 28)]
    for number, count in ((2, 2), (25, 3), (12, 2)):
        spec, urls = source(count)
        raw = render([extract(_render_original(spec, str(number), urls))], 'banner')
        slides[number-1]['elements'] = [{'id': 'e' + str(number), 'type': 'html', 'htmlDisplayMode': 'page',
                                         'width': 1920, 'height': 1080, 'htmlContent': raw}]
    return {'slides': slides, 'metadata': {'title': 'Curso de teste'}}


def selection():
    return editorial.Selection(rows=[editorial.Choice(slideId='2', profile='opening-reply'),
                                     editorial.Choice(slideId='25', profile='panorama-crop')])


def without_edit(html):
    return editorial._EDITORIAL_STYLE.sub('', editorial._FRAMING.sub('', html))


@pytest.mark.parametrize('count', [2, 3])
def test_new_agent_uses_editorial_grid_without_changing_story_or_quiz(count):
    spec, urls = source(count)
    result = agent_render(spec, 'Título', urls, explanation_html='<p>Explicação original.</p>')
    assert 'data-comic-framing="agent-bleed"' in result and 'comic-editorial-v1' in result
    assert 'comic-safe-bleed-runtime' in result and 'comic-safe-bleed-style' in result
    assert editorial.compose_agent(result) == result
    assert 'comic-safe-bleed-runtime' not in fixture_course()['slides'][1]['elements'][0]['htmlContent']
    assert 'editorial?1.55:2.8' in result
    assert result.count('class="scene"') == count
    assert 'Explicação original.' in result
    data, _ = json.JSONDecoder().raw_decode(result.split('const questions=', 1)[1])
    assert data == [spec['interaction']]
    assert all(url in result for url in urls)


def test_selected_fields_only_exact_script_images_text_and_no_other_slide_changes():
    course = fixture_course()
    before = copy.deepcopy(course)
    fields, rows = editorial.placements(course, selection())
    assert list(fields) == ['course.slides.1.elements.0.htmlContent', 'course.slides.24.elements.0.htmlContent']
    assert [row['slide'] for row in rows] == [2, 25]
    assert 'and (min-height:495px)' in rows[1]['html']
    assert 'object-view-box:inset(24% 1.5% 23% 2.5%)' in rows[1]['html']
    assert 'object-view-box:inset(16% 1.5% 16% 1.5%)' in rows[1]['html']
    assert 'object-fit:contain' in editorial.stylesheet()
    for row in rows:
        original = before['slides'][row['slide']-1]['elements'][0]['htmlContent']
        assert without_edit(row['html']) == original
        assert editorial.compose(row['html'], row['profile']) == row['html']
        encoded = '__B64__:' + base64.b64encode(original.encode()).decode()
        assert base64.b64decode(editorial.compose(encoded, row['profile'])[8:]).decode() == row['html']
    assert course == before
    with pytest.raises(ValueError):
        editorial.placements(course, editorial.Selection(rows=[editorial.Choice(slideId='2', profile='panorama-left')]))


def test_whole_subjects_keeps_the_illustration_and_balloons_intact_and_is_scoped_to_pairs():
    course = fixture_course()
    original = course['slides'][1]['elements'][0]['htmlContent']
    untouched = copy.deepcopy(course)
    available = {row['slide']: [p['id'] for p in row['profiles']] for row in editorial.options(course)}
    assert 'whole-subjects' in available[2] and 'whole-subjects' not in available[25]
    chosen = editorial.Selection(rows=[editorial.Choice(slideId='2', profile='whole-subjects')])
    fields, rows = editorial.placements(course, chosen)
    assert list(fields) == ['course.slides.1.elements.0.htmlContent']
    assert without_edit(rows[0]['html']) == original
    assert 'data-comic-framing="whole-subjects"' in rows[0]['html']
    assert 'object-view-box:none;clip-path:none' in editorial.stylesheet()
    assert 'grid-row:2;position:relative' in editorial.stylesheet()
    assert course == untouched


def test_full_bleed_adds_only_bounded_css_with_independent_crops():
    course = fixture_course()
    original = course['slides'][1]['elements'][0]['htmlContent']
    crop = editorial.Selection(rows=[editorial.Choice(
        slideId='2', profile='full-bleed',
        leftWeight=43, frameHeight=40,
        panels=[editorial.PanelCrop(top=20,bottom=4,focusX=39),
                editorial.PanelCrop(top=22,bottom=19,left=2,right=2,focusX=63)])])
    fields, rows = editorial.placements(course, crop)
    assert list(fields) == ['course.slides.1.elements.0.htmlContent']
    result = rows[0]['html']
    assert without_edit(result) == original
    assert 'data-comic-framing="full-bleed"' in result and 'object-fit:cover' in editorial.stylesheet()
    assert 'object-view-box:inset(20% 0% 4% 0%);object-position:39% 50%' in result
    assert 'object-view-box:inset(22% 2% 19% 2%);object-position:63% 50%' in result
    assert 'grid-template-columns:minmax(0,43fr) minmax(0,57fr);height:min(100%,40vw)' in result
    assert result == editorial.compose(result, 'full-bleed', crop.rows[0].panels, left_weight=43, frame_height=40)
    for invalid in ({'top': '20'}, {'focusX': 180}, {'top': 35, 'bottom': 35}, {'css': 'anything'}):
        with pytest.raises(ValidationError):
            editorial.PanelCrop.model_validate(invalid)
    with pytest.raises(ValidationError):
        editorial.Choice(slideId='2', profile='whole-subjects', panels=crop.rows[0].panels)
    with pytest.raises(ValueError):
        editorial.placements(course, editorial.Selection(rows=[editorial.Choice(slideId='25', profile='full-bleed')]))


@pytest.mark.asyncio
async def test_preview_is_read_only_apply_makes_backup_and_guards_exact_course(monkeypatch):
    from routes import comic_reader as routing
    from services import layout_recovery

    snapshot = {'id': 'p', 'companyId': 'c', 'updatedAt': 'before', 'course': fixture_course()}
    projects = SimpleNamespace(find_one=AsyncMock(side_effect=lambda *_: copy.deepcopy(snapshot)),
                               update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)))
    backup = AsyncMock(return_value='original-copy')
    monkeypatch.setattr(routing, 'db', SimpleNamespace(projects=projects))
    monkeypatch.setattr(layout_recovery, 'backup_layout_source', backup)
    router = APIRouter()
    routing.register(router)
    endpoints = {route.path.rsplit('/', 1)[-1]: route.endpoint for route in router.routes}
    user = {'roles': ['editor'], 'companyId': 'c', 'user_id': 'u'}
    preview = await endpoints['composition-preview']('p', selection(), user)
    assert preview['slides'] == 27
    backup.assert_not_awaited()
    projects.update_one.assert_not_awaited()
    approval = routing.CompositionApproval(fingerprint=preview['fingerprint'], confirm=True, selection=selection())
    for denied in ({**user, 'roles': ['viewer']}, {**user, 'companyId': 'other'}):
        with pytest.raises(HTTPException):
            await endpoints['composition-apply']('p', approval, denied)
    snapshot['course']['slides'][3]['title'] = 'Mudança concorrente'
    with pytest.raises(HTTPException) as bad:
        await endpoints['composition-apply']('p', approval, user)
    assert bad.value.status_code == 409
    backup.assert_not_awaited()
    snapshot['course']['slides'][3]['title'] = 'Título 4'
    result = await endpoints['composition-apply']('p', approval, user)
    assert result == {'applied': [2, 25], 'slides': 27, 'backupId': 'original-copy'}
    guard, changes = projects.update_one.await_args.args
    assert guard['course'] == snapshot['course'] and guard['updatedAt'] == 'before'
    assert set(changes['$set']) == {'course.slides.1.elements.0.htmlContent', 'course.slides.24.elements.0.htmlContent', 'updatedAt'}
    backup.assert_awaited_once()


@pytest.mark.asyncio
async def test_html_and_scorm_keep_editorial_style_and_feedback(tmp_path):
    course = fixture_course()
    approved = editorial.Selection(rows=[
        *selection().rows, editorial.Choice(slideId='12', profile='whole-subjects')])
    fields, _ = editorial.placements(course, approved)
    for field, value in fields.items():
        i = int(field.split('.')[2])
        course['slides'][i]['elements'][0]['htmlContent'] = value
    p = {'id': 'p', 'name': 'Conteúdo salvo', 'course': course, 'enableVlibras': False}
    assets = tmp_path/'p'/'assets'
    assets.mkdir(parents=True)
    standalone = await generate_standalone_html(copy.deepcopy(p), str(assets))
    pages = [base64.b64decode(encoded).decode() for encoded in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', standalone)]
    assert len([h for h in pages if 'comic-editorial-v1' in h and 'id="feedback"' in h]) == 3
    assert any('data-comic-framing="whole-subjects"' in h for h in pages)
    package = export_scorm_package(Project(**p), str(tmp_path), str(tmp_path))
    with zipfile.ZipFile(package) as archive:
        slides = json.loads(archive.read('course.json'))['slides']
    for index, profile in ((1, 'opening-reply'), (11, 'whole-subjects'), (24, 'panorama-crop')):
        html = slides[index]['elements'][0]['htmlContent']
        if html.startswith('__B64__:'):
            html = base64.b64decode(html[8:]).decode()
        assert f'data-comic-framing="{profile}"' in html and 'id="feedback"' in html


@pytest.mark.asyncio
async def test_exports_keep_full_bleed_crops_and_original_question(tmp_path):
    raw = fixture_course()['slides'][1]
    raw['elements'][0]['htmlContent'] = editorial.compose(raw['elements'][0]['htmlContent'], 'full-bleed',
        [editorial.PanelCrop(top=20,bottom=4,focusX=39), editorial.PanelCrop(top=22,bottom=19,focusX=63)])
    p = {'id': 'p', 'name': 'Composição cheia', 'course': {'slides': [raw]}, 'enableVlibras': False}
    assets = tmp_path/'p'/'assets'
    assets.mkdir(parents=True)
    standalone = await generate_standalone_html(copy.deepcopy(p),str(assets))
    pages = [base64.b64decode(encoded).decode() for encoded in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', standalone)]
    package = export_scorm_package(Project(**p),str(tmp_path),str(tmp_path))
    with zipfile.ZipFile(package) as archive:
        packed = json.loads(archive.read('course.json'))['slides'][0]['elements'][0]['htmlContent']
    if packed.startswith('__B64__:'):
        packed = base64.b64decode(packed[8:]).decode()
    for content in [pages[0], packed]:
        assert 'object-view-box:inset(20% 0% 4% 0%)' in content
        assert 'object-view-box:inset(22% 0% 19% 0%)' in content
        assert 'const questions=' in content and 'id="feedback"' in content
