import asyncio
import copy
import json
from pathlib import Path
import subprocess
import zipfile
from models import Project
from services.html_exporter import generate_standalone_html
from services.scorm_exporter import export_scorm_package
from services.single_page_exporter import generate_single_page_html
from services.scorm_single_page_exporter import export_single_page_scorm_package
from services.creator_guide import GUIDE


def test_intensity_survives_all_exports_and_legacy_data_is_untouched(tmp_path):
    motion = {'version': 1, 'entrance': 'left', 'emphasis': 'pulse', 'exit': 'down', 'duration': 1, 'intensity': 2}
    project = {'id': 'intensity-qa', 'name': 'QA', 'enableVlibras': False, 'course': {'slides': [{
        'id': 's', 'duration': 5, 'width': 960, 'height': 540, 'elements': [
            {'id': 't', 'type': 'text', 'content': 'Ação 🤝', 'timelineMotion': motion},
            {'id': 'legacy', 'type': 'text', 'content': 'Original', 'timelineMotion': {k:v for k,v in motion.items() if k != 'intensity'}},
            {'id': 'rte', 'type': 'html', 'htmlContent': '<p><a href="https://example.com">Link preservado</a></p>', 'timelineMotion': motion},
            {'id': 'q', 'type': 'quiz', 'quizConfig': {'questions': [{'prompt': 'Original?', 'options': ['Sim', 'Não'], 'correctAnswer': 0}]}}
        ], 'annotations': [{'id': 'c', 'type': 'circle', 'points': [{'x': 20, 'y': 20}, {'x': 120, 'y': 120}],
                            'includeInExport': True, 'fillColor': '#123456', 'timelineMotion': motion}]
    }]}}
    before = copy.deepcopy(project)
    html = tmp_path / 'slides.html'
    asyncio.run(generate_standalone_html(project, str(tmp_path), output_path=str(html)))
    model = Project(**project); model_before = model.model_dump()
    scorm_archive = export_scorm_package(model, str(tmp_path), str(tmp_path / 'exports'))
    with zipfile.ZipFile(scorm_archive) as z:
        saved = json.loads(z.read('course.json'))
        scorm = tmp_path / 'scorm.html'; scorm.write_bytes(z.read('index.html'))
    assert saved['slides'][0]['elements'] == model_before['course']['slides'][0]['elements']
    assert saved['slides'][0]['annotations'] == model_before['course']['slides'][0]['annotations']
    assert model.model_dump() == model_before
    page = tmp_path / 'page.html'; page.write_text(generate_single_page_html(project, str(tmp_path)), encoding='utf-8')
    (tmp_path / 'sp-exports').mkdir()
    sp_archive = export_single_page_scorm_package(project, str(tmp_path), str(tmp_path / 'sp-exports'))
    with zipfile.ZipFile(sp_archive) as z:
        sp_scorm = tmp_path / 'page-scorm.html'; sp_scorm.write_bytes(z.read('index.html'))
    result = subprocess.run(['node', str(Path(__file__).with_name('check_timeline_intensity.cjs')), *map(str, [html, scorm, page, sp_scorm])], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert project == before


def test_tutor_describes_intensity_and_compatibility():
    text = str(GUIDE)
    for term in ['25% a 300%', '100%', 'saltos de 100 ms', 'Movimento reduzido', 'sem migração']:
        assert term in text
