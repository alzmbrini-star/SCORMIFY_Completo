import asyncio
import copy
import json
import subprocess
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock

from models import Project
from services.html_exporter import generate_html_template, generate_standalone_html
from services.scorm_exporter import export_scorm_package

ROOT = Path(__file__).resolve().parents[2]

def course():
    return {'slides':[{'id':'s','width':960,'height':540,'duration':6,'elements':[], 'annotations':[
        {'id':'rect','type':'rectangle','points':[{'x':100,'y':80},{'x':300,'y':200}], 'color':'#abcdef','strokeWidth':4,'fillColor':'#123456','includeInExport':True,'startTime':0,'endTime':6,'timelineMotion':{'version':1,'entrance':'zoom','duration':1}},
        {'id':'circle','type':'circle','points':[{'x':350,'y':80},{'x':450,'y':180}],'color':'#123456','fillColor':'#abcdef','includeInExport':True},
        {'id':'excluded','type':'rectangle','points':[{'x':500,'y':80},{'x':600,'y':180}],'includeInExport':False}
    ]}]}

def test_clear_motion_preserves_fill_geometry_and_other_content(monkeypatch):
    from routes import projects_annotations as route
    data=course();before=copy.deepcopy(data);persist=AsyncMock()
    monkeypatch.setattr(route,'load_authorized_project',AsyncMock(return_value={'course':data}))
    monkeypatch.setattr(route,'update_project',persist)
    result=asyncio.run(route.update_annotation('p','s','rect',{'timelineMotion':None,'fillColor':'none'},{'id':'u'}))
    assert result['timelineMotion'] is None and result['fillColor']=='none'
    before['slides'][0]['annotations'][0].update(timelineMotion=None,fillColor='none')
    assert data==before
    persist.assert_awaited_once()

def test_shapes_in_actual_html_and_scorm_without_provider_calls(tmp_path):
    data=course();before=copy.deepcopy(data)
    html=tmp_path/'shapes.html'
    html.write_text(generate_html_template('Shapes',data,960,540,enable_vlibras=False),encoding='utf-8')
    project=Project(id='qa-shapes',name='Shapes',enableVlibras=False,course=data)
    normalized=project.model_dump()
    streamed=tmp_path/'streamed.html'
    asyncio.run(generate_standalone_html(normalized,str(tmp_path),questions=[],output_path=str(streamed)))
    package=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'))
    extracted=tmp_path/'scorm';extracted.mkdir()
    with zipfile.ZipFile(package) as z:
        z.extractall(extracted)
        assert json.loads(z.read('course.json'))['slides'][0]['annotations']==normalized['course']['slides'][0]['annotations']
    check=subprocess.run(['node',str(ROOT/'backend/tests/check_annotation_shapes.cjs'),str(html),str(streamed),str(extracted/'index.html')],capture_output=True,text=True,encoding='utf-8',timeout=40)
    assert check.returncode==0,check.stdout+check.stderr
    assert data==before

def test_move_existing_shape_updates_only_points_and_preserves_motion_and_questions(monkeypatch):
    from routes import projects_annotations as route
    data=course()
    data['slides'][0]['elements']=[{'id':'quiz','type':'quiz','quizConfig':{'questions':[{'id':'q1','prompt':'Preservada?','options':['Sim','Não'],'correctAnswer':0}]}}]
    before=copy.deepcopy(data);persist=AsyncMock()
    monkeypatch.setattr(route,'load_authorized_project',AsyncMock(return_value={'course':data}))
    monkeypatch.setattr(route,'update_project',persist)
    points=[{'x':160,'y':120},{'x':360,'y':240}]
    result=asyncio.run(route.update_annotation('p','s','rect',{'points':points},{'id':'u'}))
    before['slides'][0]['annotations'][0]['points']=points
    assert data==before and result['timelineMotion']==before['slides'][0]['annotations'][0]['timelineMotion']
    persist.assert_awaited_once_with('p',{'course':data})
