import base64
import copy
import json
import re
import zipfile
from unittest.mock import AsyncMock

import pytest
from bs4 import BeautifulSoup

from models import Project
from services.comic_course import _render_original
from services.comic_reader import extract, render
from services.course_display_layout import TWO_PANEL_RULE, upgrade_course_display, upgrade_display_html
from services.html_exporter import generate_standalone_html
from services.scorm_exporter import export_scorm_package
from tests.test_comic_reader import lesson


TIMELINE_ID = 'scormify-timeline-cards-v1'


def sources():
    frames = ['/api/projects/p/assets/a.png', '/api/projects/p/assets/b.png']
    complete = render([extract(_render_original(lesson(), 'Tema', frames))], 'banner')
    raw = complete.replace('\n' + TWO_PANEL_RULE, '')
    cards = ''.join(f'<div class="timeline-item"><h3>Etapa {n}</h3><p>Descrição {n}.</p></div>' for n in range(1, 6))
    timeline = ('<!doctype html><html><head><style>.timeline { display: flex; }</style></head>'
                '<body><div class="timeline">' + cards + '</div><script>'
                'const items = document.querySelectorAll(".timeline-item"); '
                'items.forEach(item => item.addEventListener("click", () => item.classList.toggle("active")));'
                '</script></body></html>')
    return complete, raw, timeline


def project():
    _, reader, timeline = sources()
    slides = [{'id': str(i), 'title': title, 'order': i, 'width': 1920, 'height': height,
               'elements': [{'type': 'html', 'width': 1920, 'height': height, 'x': 0, 'y': 0,
                             'htmlDisplayMode': 'page', 'htmlContent': page}]}
              for i, (title, height, page) in enumerate((('História', 1080, reader), ('Sequência', 820, timeline)))]
    return {'id': 'p', 'name': 'Verificação local', 'enableVlibras': False, 'course': {'slides': slides}}


def test_reader_corrects_only_style_preserving_panel_markup_and_questions():
    fresh, legacy, _ = sources()
    assert 'banner count-2' in fresh
    assert upgrade_display_html(legacy) == fresh
    assert upgrade_display_html(fresh) == fresh
    assert '.banner .scene:nth-child(4)' in fresh
    assert len(BeautifulSoup(fresh, 'html.parser').select('.comic>.scene')) == 2
    impostor = legacy.replace('data-comic-reader="v4"', 'data-unrelated="v4"')
    assert upgrade_display_html(impostor) == impostor


def test_timeline_changes_only_compatible_styles_not_markup_or_scripts():
    _, _, raw = sources()
    actual = upgrade_display_html(raw)
    assert TIMELINE_ID in actual and actual != raw and upgrade_display_html(actual) == actual
    assert actual.split('</head>', 1)[1] == raw.split('</head>', 1)[1]
    for protected in (raw.replace('class="timeline"', 'data-resource-layout="study-resources-v1" class="timeline"'),
                      raw.replace('<div class="timeline">', '<aside>Other content</aside><div class="timeline">'),
                      raw.replace('display: flex', 'display: grid')):
        assert upgrade_display_html(protected) == protected


@pytest.mark.asyncio
async def test_editor_route_adjusts_returned_html_without_a_save(monkeypatch):
    from routes import projects_crud
    p = project()
    before = copy.deepcopy(p)
    save = AsyncMock()
    monkeypatch.setattr(projects_crud, 'load_authorized_project', AsyncMock(return_value=p))
    monkeypatch.setattr(projects_crud, 'update_project', save)
    response = await projects_crud.get_project('p', {'user_id': 'editor'})
    assert response['course'] == upgrade_course_display(p['course'])
    assert len(response['course']['slides']) == 2
    assert p == before
    save.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_exports_use_the_same_grid_for_existing_projects(tmp_path):
    p = project()
    before = copy.deepcopy(p)
    assets = tmp_path / 'p' / 'assets'
    assets.mkdir(parents=True)
    html = await generate_standalone_html(copy.deepcopy(p), str(assets))
    docs = [base64.b64decode(value).decode() for value in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', html)]
    assert any(TWO_PANEL_RULE in d and 'id="feedback"' in d for d in docs)
    assert any(TIMELINE_ID in d and 'classList.toggle("active")' in d for d in docs)
    package = export_scorm_package(Project(**p), str(tmp_path), str(tmp_path))
    with zipfile.ZipFile(package) as archive:
        data = json.loads(archive.read('course.json'))
    scorm_docs = [s['elements'][0]['htmlContent'] for s in data['slides']]
    decoded = [base64.b64decode(d[8:]).decode() if d.startswith('__B64__:') else d for d in scorm_docs]
    assert TWO_PANEL_RULE in decoded[0] and 'id="feedback"' in decoded[0]
    assert TIMELINE_ID in decoded[1] and 'classList.toggle("active")' in decoded[1]
    assert p == before
