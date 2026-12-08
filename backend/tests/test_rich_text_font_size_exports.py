import asyncio,base64,copy,json,zipfile
import pytest
from models import Project
from services.html_exporter import generate_standalone_html
from services.scorm_exporter import export_scorm_package
from services.single_page_exporter import generate_single_page_html

@pytest.mark.parametrize('size',[12,18,24,36,40,48,60,72])
def test_authored_rich_text_pixels_and_motion_survive_all_html_scorm_layouts(tmp_path,size):
    markup=f'<p style="color:#123456"><strong><span style="font-size: {size}px;">Texto grande</span></strong> <a href="https://example.com"><em>Link intacto</em></a></p>'
    rich={'id':'rte','type':'html','htmlContent':markup,'width':800,'height':300,'timelineMotion':{'version':1,'entrance':'fade','duration':.5}}
    project={'id':'rte-size-qa','name':'Texto formatado','enableVlibras':False,'course':{'slides':[{'id':'s','duration':10,'elements':[rich]}]}}
    before=copy.deepcopy(project)
    document=asyncio.run(generate_standalone_html(project,str(tmp_path)))
    exported=json.JSONDecoder().raw_decode(document.split('var courseData = ',1)[1])[0]
    content=exported['slides'][0]['elements'][0]['htmlContent']
    if content.startswith('__B64__:'):content=base64.b64decode(content[8:]).decode('utf-8')
    assert content==markup
    single=generate_single_page_html(project,str(tmp_path))
    assert markup in single
    archive=export_scorm_package(Project(**project),str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:data=json.loads(z.read('course.json'))
    assert data['slides'][0]['elements'][0]['htmlContent']==markup
    assert data['slides'][0]['elements'][0]['timelineMotion']==rich['timelineMotion']
    assert project==before
