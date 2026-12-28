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
MAP_ID = 'scormify-problem-map-v1'


def problem_map():
    nodes = ''.join(
        f"<circle class='node' cx='{x}' cy='{y}' r='30'></circle><text x='{x}' y='{y}' "
        f"text-anchor='middle' dominant-baseline='middle'>{label}</text>"
        for label, x, y in [('Problema',480,270),('Causa',380,150),('Impacto',580,150),('Contexto',480,400)])
    return ("<!doctype html><html><head><style>.node{fill:#e0f7fa;stroke:#006064}</style></head>"
            "<body><svg width='960' height='540'><g class='nodes'>" + nodes + "</g>"
            "<text class='details' x='60' y='500'>Clique nos nós para explorar detalhes sobre cada aspecto "
            "da definição de problemas.</text></svg><script>document.querySelectorAll('.node').forEach(function(node)"
            "{node.onclick = function(){alert('Detalhes do ' + this.querySelector('text').textContent);}});"
            "</script></body></html>")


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
              for i, (title, height, page) in enumerate(
                  (('História', 1080, reader), ('Sequência', 820, timeline), ('Mapa', 820, problem_map())))]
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


def test_map_fixes_only_the_legacy_stub():
    raw = problem_map()
    updated = upgrade_display_html(raw)
    assert MAP_ID in updated and 'alert(' not in updated
    assert upgrade_display_html(updated) == updated
    doc = BeautifulSoup(updated, 'html.parser')
    buttons = doc.select('svg g[role=button][tabindex="0"]')
    assert [node['aria-label'] for node in buttons] == ['Problema', 'Causa', 'Impacto', 'Contexto']
    assert all(node['data-detail'] and node.circle and node.text == node['aria-label'] for node in buttons)
    assert doc.select_one('aside[role=status]')
    for protected in (raw.replace('.node\'','button\''), raw.replace('>Causa<','>Outra causa<'),
                      raw.replace('width=\'960\'', 'width=\'1000\''), raw.replace('alert(', 'customDetails(')):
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
    assert len(response['course']['slides']) == 3
    assert MAP_ID in response['course']['slides'][2]['elements'][0]['htmlContent']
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
    assert any(MAP_ID in d and 'alert(' not in d for d in docs)
    package = export_scorm_package(Project(**p), str(tmp_path), str(tmp_path))
    with zipfile.ZipFile(package) as archive:
        data = json.loads(archive.read('course.json'))
    scorm_docs = [s['elements'][0]['htmlContent'] for s in data['slides']]
    decoded = [base64.b64decode(d[8:]).decode() if d.startswith('__B64__:') else d for d in scorm_docs]
    assert TWO_PANEL_RULE in decoded[0] and 'id="feedback"' in decoded[0]
    assert TIMELINE_ID in decoded[1] and 'classList.toggle("active")' in decoded[1]
    assert MAP_ID in decoded[2] and 'alert(' not in decoded[2]
    assert p == before
