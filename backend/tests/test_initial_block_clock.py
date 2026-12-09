import asyncio,base64,copy,json,subprocess,zipfile
from pathlib import Path
from services.lesson_block_motion import slides_export_element,MARKER
from services.html_exporter import generate_standalone_html
from services.scorm_exporter import export_scorm_package
from models import Project
from test_lesson_block_formats import fixture

def test_export_copy_only_and_guarded_runtime():
    element=fixture()['course']['slides'][0]['elements'][0];before=copy.deepcopy(element)
    result=slides_export_element(element)
    assert result['_lessonBlockClock'] and result['didacticRichText']
    assert 'initialClock = {time:0,playing:false}' in result['htmlContent']
    assert 'scormify-lesson-motion-ready' in result['htmlContent']
    assert element==before
    for patch in ({'assessmentConfig':{'questions':[1]}},{'source':'slidekiln'},{'htmlContent':element['htmlContent']+'<script>unknown()</script>'},{'htmlContent':element['htmlContent'].replace("'use strict';","unknown();")}):
        candidate={**element,**patch}
        assert slides_export_element(candidate)==candidate

def test_both_exports_clock_owned_blocks_only_and_preserve_source(tmp_path):
    data=fixture();before=copy.deepcopy(data)
    html=asyncio.run(generate_standalone_html(data,str(tmp_path)))
    exported=json.JSONDecoder().raw_decode(html.split('var courseData = ',1)[1])[0]
    project=Project(**data);saved=project.model_dump()
    archive=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:scorm=json.loads(z.read('course.json'))
    for course in (exported,scorm):
        e=course['slides'][0]['elements'][0]
        assert e['_lessonBlockClock'] and e['didacticRichText']
        assert e['lessonBlockMotion']==before['course']['slides'][0]['elements'][0]['lessonBlockMotion']
        assert '_lessonBlockClock' not in course['slides'][1]['elements'][0]
        raw=course['slides'][1]['elements'][0]['htmlContent']
        if raw.startswith('__B64__:'):raw=base64.b64decode(raw[8:]).decode()
        assert 'Interação original' in raw
    assert data==before and project.model_dump()==saved

def test_initial_clock_runtime():
    subprocess.run(['node',str(Path(__file__).with_name('check_initial_block_clock.cjs'))],check=True,capture_output=True,text=True)
