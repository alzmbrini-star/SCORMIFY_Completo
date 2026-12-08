import asyncio
import copy
import json
from pathlib import Path
import subprocess
from unittest.mock import AsyncMock
import zipfile
from models import Project
from services.html_exporter import generate_standalone_html, generate_html_template
from services.scorm_exporter import export_scorm_package
from services.creator_guide import GUIDE


def fixture():
    return {'id': 'video-motion-qa', 'name': 'Video QA', 'enableVlibras': False, 'course': {'slides': [{
        'id': 's', 'duration': 6, 'width': 960, 'height': 540, 'elements': [
            {'id': 'file', 'type': 'video', 'src': 'data:video/mp4;base64,AAAA', 'muted': False, 'controls': True,
             'x': 100, 'y': 60, 'width': 400, 'height': 225, 'startTime': 1, 'endTime': 5,
             'timelineMotion': {'version': 1, 'entrance': 'left', 'emphasis': 'pulse', 'exit': 'right', 'duration': 1, 'intensity': 2}},
            {'id': 'embed', 'type': 'video', 'embedUrl': 'https://iframe.mediadelivery.net/embed/1/2?token=fixture-only&expires=123',
             'timelineMotion': {'version': 1, 'entrance': 'zoom', 'duration': 1}},
            {'id': 'quiz', 'type': 'quiz', 'quizConfig': {'questions': [{'prompt': 'Preservada?', 'options': ['Sim', 'Não'], 'correctAnswer': 0}]}}
        ]
    }]}}


def test_video_motion_is_preserved_in_html_and_scorm_without_recreating_media(tmp_path):
    data = fixture(); before = copy.deepcopy(data)
    legacy = tmp_path / 'legacy.html'; legacy.write_text(generate_html_template('Video QA', data['course'], 960, 540, enable_vlibras=False), encoding='utf-8')
    streamed = tmp_path / 'streamed.html'
    asyncio.run(generate_standalone_html(data, str(tmp_path), output_path=str(streamed)))
    model = Project(**data); expected = model.model_dump()
    archive = export_scorm_package(model, str(tmp_path), str(tmp_path / 'exports'))
    with zipfile.ZipFile(archive) as z:
        saved = json.loads(z.read('course.json'))
        scorm = tmp_path / 'scorm.html'; scorm.write_bytes(z.read('index.html'))
        assert 'ScormifyTimelineMotion.mount(el,element,slideDuration)' in z.read('scripts/player.js').decode()
    assert saved['slides'][0]['elements'] == expected['course']['slides'][0]['elements']
    result = subprocess.run(['node', str(Path(__file__).with_name('check_video_timeline.cjs')), str(legacy), str(streamed), str(scorm)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert data == before and model.model_dump() == expected


def test_video_recording_endpoint_keeps_original_motion_metadata_and_does_not_save(monkeypatch):
    from routes import export as route
    data = fixture(); before = copy.deepcopy(data)
    monkeypatch.setattr(route, 'load_authorized_project', AsyncMock(return_value=data))
    result = asyncio.run(route.get_slides_data(data['id'], 5, {'id': 'u'}))
    videos = result['slides'][0]['videoElements']
    assert videos[0]['element'] == data['course']['slides'][0]['elements'][0]
    assert videos[1]['element']['embedUrl'] == data['course']['slides'][0]['elements'][1]['embedUrl']
    assert data == before


def test_tutor_explains_video_motion_and_provider_limits():
    text = str(GUIDE)
    for term in ['selecione Vídeo N', 'iframes de YouTube/Vimeo/Bunny', 'Vídeos com quiz', 'não recortam o arquivo original']:
        assert term in text
