import copy
import json
import subprocess
import zipfile
from pathlib import Path

from services.export_sidebar import install_sidebar_thumbnails
from services.html_exporter import generate_html_template


def test_shared_thumbnail_runtime_and_both_actual_sidebar_renderers(tmp_path):
    html=generate_html_template('Teste',{'slides':[]},960,540,enable_vlibras=False)
    path=tmp_path/'index.html';path.write_text(html,encoding='utf-8')
    result=subprocess.run(['node',str(Path(__file__).with_name('sidebar_thumbnails.cjs')),str(path)],capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr


def test_install_is_idempotent_and_in_head():
    original='<html><head></head><body>untouched</body></html>'
    html=install_sidebar_thumbnails(original)
    assert html==install_sidebar_thumbnails(html)
    assert html.index('ScormifySidebarThumbnails')<html.index('</head>')
    assert '<body>untouched</body>' in html
    assert 'object-fit:contain' in html


def test_real_scorm_package_keeps_31_slides_and_5_questions(tmp_path):
    from models import Project
    from services.scorm_exporter import export_scorm_package
    image='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='
    slides=[{'id':f's{i}','title':f'Slide {i+1}','elements':[{'id':f'e{i}','type':'image','src':image,'width':960,'height':540}]} for i in range(30)]
    questions=[{'id':f'q{i}','prompt':f'Pergunta {i}','media':{'kind':'image','url':image},'options':['A','B'],'correctAnswer':0} for i in range(5)]
    slides.append({'id':'assessment','title':'Avaliação','elements':[{'id':'a','type':'html','htmlContent':'<p>Avaliação preservada</p>','assessmentConfig':{'questions':questions}}]})
    project=Project(id='thumb-test',name='Teste',enableVlibras=False,course={'slides':slides})
    before=copy.deepcopy(project.model_dump())
    package=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(package) as archive:
        html=archive.read('index.html').decode('utf-8')
        player=archive.read('scripts/player.js').decode('utf-8')
        data=json.loads(archive.read('course.json'))
    assert 'scormify-sidebar-thumbnails' in html
    assert 'ScormifySidebarThumbnails.create(slide)' in player
    assert len(data['slides'])==31
    assert len(data['slides'][-1]['elements'][0]['assessmentConfig']['questions'])==5
    assert project.model_dump()==before
