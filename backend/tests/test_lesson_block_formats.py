import base64,copy,json,zipfile
from bs4 import BeautifulSoup
from services.lesson_block_motion import changed,single_page_document,MARKER,CONFIG_ID
from services.single_page_exporter import generate_single_page_html
from services.scorm_single_page_exporter import export_single_page_scorm_package
from test_lesson_block_motion import lesson

def fixture():
    s=lesson();s['elements'][0]=changed(s,s['elements'][0],direction='left',duration=2,stagger=.6)
    return {'id':'local-block-formats','name':'QA pequenos blocos','enableVlibras':False,'course':{'slides':[s,{'id':'protected','title':'Interação','elements':[{'id':'widget','type':'html','htmlContent':'<button onclick="this.textContent=\'Mantida\'">Interação original</button>'}]}]}}

def test_html_and_scorm_single_page_preserve_settings_and_source(tmp_path):
    project=fixture();before=copy.deepcopy(project)
    html=generate_single_page_html(project,str(tmp_path))
    (tmp_path/'exports').mkdir();archive=export_single_page_scorm_package(project,str(tmp_path),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:scorm=z.read('index.html').decode()
    for raw in (html,scorm):
        soup=BeautifulSoup(raw,'html.parser');frame=soup.select_one('iframe[data-lesson-block-clock]');assert frame
        inner=BeautifulSoup(base64.b64decode(frame['src'].split(',',1)[1]).decode(),'html.parser')
        config=json.loads(inner.find('script',id=CONFIG_ID).get_text())
        assert config['duration']==2 and config['stagger']==.6 and config['direction']=='left'
        assert 'initialClock = {time:0,playing:false}' in inner.find('script',id=MARKER).get_text()
        assert soup.find('script',id='scormify-lesson-block-single-page')
        assert 'Interação original' in raw
    assert project==before

def test_unknown_scripts_not_upgraded_and_no_course_writes():
    p=fixture();raw=p['course']['slides'][0]['elements'][0]['htmlContent']
    bad=raw.replace("'use strict';","unknownFunction();")
    assert single_page_document(bad)==(bad,False)
    assert single_page_document('<p>Plain</p>')==('<p>Plain</p>',False)
    assert single_page_document(raw)[1] is True
