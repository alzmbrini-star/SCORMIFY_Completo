import copy
import json
import zipfile
import subprocess
from pathlib import Path
from services.timeline_effects import install_motion,install_fonts,font_css
from services.html_exporter import generate_html_template

ROOT=Path(__file__).resolve().parents[2]

def fixture():
    return {'slides':[{'id':'s','width':960,'height':540,'duration':4,'elements':[
        {'id':'t','type':'text','content':'Ação e cooperação','width':500,'height':100,'style':{'fontFamily':'Indie Flower','fontSize':36},'startTime':.4,'endTime':3.8,
         'timelineMotion':{'version':1,'entrance':'left','exit':'fade','emphasis':'pulse','duration':.5}},
        {'id':'q','type':'quiz','quizConfig':{'questions':[{'id':'original','prompt':'Pergunta intacta?','options':['Sim','Não'],'correctAnswer':0}]}}
    ]}]}

def test_frontend_and_all_export_players_use_identical_runtime():
    runtime=(ROOT/'backend/services/export_assets/timeline-motion.js').read_text(encoding='utf-8')
    assert runtime==(ROOT/'frontend/src/lib/timelineMotion.js').read_text(encoding='utf-8')
    for path in ['backend/services/export_assets/player.js','backend/services/html_exporter.py','backend/services/export_assets/video-quiz-host.js']:
        assert 'ScormifyTimelineMotion' in (ROOT/path).read_text(encoding='utf-8')
    for path in ['frontend/src/utils/clientVideoExport.js','frontend/src/components/editor/CoursePreview.jsx','frontend/src/components/editor/SlideCanvas.jsx']:
        assert 'timelineMotion' in (ROOT/path).read_text(encoding='utf-8')

def test_formatted_html_survives_html_and_scorm_exports_without_rewriting(tmp_path):
    import base64
    from models import Project
    from services.scorm_exporter import export_scorm_package
    data=fixture()
    markup='<p style="font-size:26px;color:#123456"><strong>Ação</strong> <a href="https://example.com">link</a></p>'
    rich={'id':'rich','type':'html','htmlContent':markup,'timelineMotion':{'version':1,'entrance':'left','duration':.5}}
    data['slides'][0]['elements'].append(rich);before=copy.deepcopy(data)
    html=generate_html_template('RTE',data,960,540,enable_vlibras=False)
    exported=json.JSONDecoder().raw_decode(html.split('var courseData = ',1)[1])[0]
    actual=exported['slides'][0]['elements'][-1]
    content=actual['htmlContent']
    if content.startswith('__B64__:'):content=base64.b64decode(content[8:]).decode()
    assert content==markup and actual['timelineMotion']==rich['timelineMotion']
    p=Project(id='rte-qa',name='RTE',enableVlibras=False,course=data)
    out=export_scorm_package(p,str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(out) as z:scorm=json.loads(z.read('course.json'))
    assert scorm['slides'][0]['elements'][-1]['htmlContent']==markup
    assert scorm['slides'][0]['elements'][1]['quizConfig']==before['slides'][0]['elements'][1]['quizConfig']
    assert data==before

def test_html_embeds_only_selected_font_and_keeps_course_data():
    data=fixture();before=copy.deepcopy(data)
    html=generate_html_template('Teste',data,960,540,enable_vlibras=False)
    assert 'id="scormify-timeline-motion"' in html
    assert '@font-face{font-family:"Indie Flower"' in html
    assert '@font-face{font-family:"Architects Daughter"' not in html
    assert 'data:font/ttf;base64,' in html and 'SIL OPEN FONT LICENSE' in html
    exported=json.JSONDecoder().raw_decode(html.split('var courseData = ',1)[1])[0]
    assert exported['slides']==before['slides']
    assert data==before

def test_scorm_embeds_runtime_font_and_keeps_quiz(tmp_path):
    from models import Project
    from services.scorm_exporter import export_scorm_package
    p=Project(id='qa-motion',name='Motion',enableVlibras=False,course=fixture());before=p.model_dump()
    out=export_scorm_package(p,str(tmp_path/'storage'),str(tmp_path/'export'))
    with zipfile.ZipFile(out) as z:
        html=z.read('index.html').decode()
        data=json.loads(z.read('course.json'))
    assert 'id="scormify-timeline-motion"' in html and 'data:font/ttf;base64,' in html
    assert data['slides'][0]['elements'][0]['timelineMotion']==before['course']['slides'][0]['elements'][0]['timelineMotion']
    assert p.model_dump()==before

def test_installers_idempotent_no_font_for_legacy_courses():
    h='<html><head></head><body>intact</body></html>'
    assert install_motion(install_motion(h))==install_motion(h)
    assert install_fonts(h,{'slides':[]})==h
    css=font_css();assert css.count('@font-face')==3 and 'http' not in css.split('@font-face',1)[1]

def test_single_page_fonts_remain_offline_without_hiding_reading_content(tmp_path):
    from services.single_page_exporter import generate_single_page_html
    data=fixture();before=copy.deepcopy(data)
    document=generate_single_page_html({'id':'qa','name':'QA','course':data},str(tmp_path))
    assert '@font-face{font-family:"Indie Flower"' in document
    assert 'ScormifyTimelineMotion.mount' not in document
    assert 'Ação e cooperação' in document
    assert data==before

def test_emphasis_budget_and_new_presets_in_actual_html_scorm_without_course_edits(tmp_path):
    import asyncio
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    data=fixture()
    for emphasis in ['pulse','float','sway']:
        data['slides'][0]['elements'].append({'id':emphasis,'type':'html','htmlContent':'<p><strong>Texto original</strong></p>',
          'startTime':1.8,'endTime':5,'timelineMotion':{'version':1,'entrance':'diagonal','emphasis':emphasis,'exit':'up','duration':2.8}})
    data['slides'][0]['duration']=5;before=copy.deepcopy(data)
    project={'id':'budget-qa','name':'QA','enableVlibras':False,'course':data}
    legacy=tmp_path/'legacy.html';legacy.write_text(generate_html_template('QA',data,960,540,enable_vlibras=False),encoding='utf-8')
    streamed=tmp_path/'streamed.html'
    asyncio.run(generate_standalone_html(project,str(tmp_path),questions=data.get('questions',[]),output_path=str(streamed)))
    archive=export_scorm_package(Project(**project),str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:
        scorm=tmp_path/'scorm.html';scorm.write_bytes(z.read('index.html'));saved=json.loads(z.read('course.json'))
    assert [e['timelineMotion'] for e in saved['slides'][0]['elements'][-3:]]==[e['timelineMotion'] for e in data['slides'][0]['elements'][-3:]]
    assert saved['slides'][0]['elements'][1]['quizConfig']==before['slides'][0]['elements'][1]['quizConfig']
    result=subprocess.run(['node',str(Path(__file__).with_name('check_timeline_budgets.cjs')),str(legacy),str(streamed),str(scorm)],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stdout+result.stderr
    assert data==before
