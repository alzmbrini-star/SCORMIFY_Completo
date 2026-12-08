import asyncio
import copy
import json
from pathlib import Path
import subprocess
from unittest.mock import AsyncMock
import zipfile
from services.single_page_exporter import generate_single_page_html
from services.scorm_single_page_exporter import export_single_page_scorm_package
from services.annotation_shapes import single_page_shapes

ROOT=Path(__file__).resolve().parents[2]

def fixture():
    return {'id':'shape-formats-qa','name':'Formas','enableVlibras':False,'course':{'slides':[{'id':'s','width':960,'height':540,'duration':6,'background':'#102035','elements':[
        {'id':'text','type':'text','content':'Conteúdo preservado','x':40,'y':20,'width':800,'height':50,'style':{'fontSize':24}},
        {'id':'html','type':'html','x':40,'y':400,'width':800,'height':100,'htmlContent':'<button id="preserved" onclick="this.textContent=\'Interação preservada\'">Testar interação</button>'}
    ],'annotations':[
        {'id':'r','type':'rectangle','points':[{'x':100,'y':130},{'x':400,'y':330}],'fillColor':'#2563eb','color':'#ffffff','strokeWidth':4,'includeInExport':True,'startTime':1,'endTime':5,'timelineMotion':{'version':1,'entrance':'zoom','emphasis':'pulse','exit':'fade','duration':1}},
        {'id':'c','type':'circle','points':[{'x':500,'y':130},{'x':700,'y':330}],'fillColor':'#0891b2','color':'#67e8f9','includeInExport':True},
        {'id':'square','type':'rectangle','points':[{'x':750,'y':130},{'x':900,'y':280}],'fillColor':'#eab308','color':'#fbbf24','includeInExport':True},
        {'id':'excluded','type':'rectangle','points':[{'x':0,'y':0},{'x':10,'y':10}],'includeInExport':False}
    ]}]}}

def test_single_page_html_and_scorm_replay_without_course_or_interaction_changes(tmp_path):
    project=fixture();before=copy.deepcopy(project)
    html=tmp_path/'shapes.html';html.write_text(generate_single_page_html(project,str(tmp_path)),encoding='utf-8')
    (tmp_path/'exports').mkdir()
    archive=export_single_page_scorm_package(project,str(tmp_path),str(tmp_path/'exports'))
    scorm=tmp_path/'scorm.html'
    with zipfile.ZipFile(archive) as z:scorm.write_bytes(z.read('index.html'))
    for file in (html,scorm):
        text=file.read_text(encoding='utf-8')
        assert 'class="sp-drawing-shapes"' in text and 'aspect-ratio:960/540' in text
        assert 'id="scormify-timeline-motion"' in text and 'Conteúdo preservado' in text
    result=subprocess.run(['node',str(ROOT/'backend/tests/check_single_page_shapes.cjs'),str(html),str(scorm)],capture_output=True,text=True,encoding='utf-8',timeout=30)
    assert result.returncode==0,result.stdout+result.stderr
    assert project==before

def test_no_shapes_retains_old_single_page_layout_and_does_not_install_motion(tmp_path):
    project=fixture();project['course']['slides'][0]['annotations']=[]
    html=generate_single_page_html(project,str(tmp_path))
    assert 'class="sp-drawing-shapes"' not in html and 'id="scormify-timeline-motion"' not in html
    assert 'class="sp-bg-element"' not in html

def test_invalid_shape_attributes_are_not_injected_and_background_geometry_survives(tmp_path):
    project=fixture();slide=project['course']['slides'][0]
    slide['annotations'][0]['fillColor']='url(javascript:evil)'
    assert 'url(javascript:evil)' not in single_page_shapes(slide)
    slide['backgroundImage']='data:image/png;base64,iVBORw0KGgo='
    html=generate_single_page_html(project,str(tmp_path))
    assert 'class="sp-drawing-shapes"' in html and html.count('data-sp-annotation="')==3
    assert 'background-image:url(data:image/png;base64,iVBORw0KGgo=)' in html

def test_video_endpoint_retains_original_shapes_without_mutation(monkeypatch):
    from routes import export as route
    project=fixture();before=copy.deepcopy(project)
    monkeypatch.setattr(route,'load_authorized_project',AsyncMock(return_value=project))
    data=asyncio.run(route.get_slides_data('shape-formats-qa',5,{'id':'u'}))
    assert data['slides'][0]['annotations']==before['course']['slides'][0]['annotations']
    assert data['slides'][0]['elements']==before['course']['slides'][0]['elements']
    assert project==before
