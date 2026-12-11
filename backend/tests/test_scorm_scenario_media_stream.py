"""Regress the real exporter: deferred base64 was expanded after externalization."""
import base64,copy,json,zipfile
from pathlib import Path
import pytest
from services.export_media_stream import CURRENT,MediaStream
from services.scorm_initial_loading import externalize_scorm_images

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z7V8AAAAASUVORK5CYII=')
URI='data:image/png;base64,'+base64.b64encode(PNG).decode()

@pytest.mark.parametrize('kind',['file','literal_file','plain'])
def test_deferred_or_plain_bytes_deduplicate_without_touching_rules(tmp_path,kind):
    image=tmp_path/'source.png';image.write_bytes(PNG)
    stream=MediaStream();token=CURRENT.set(stream)
    try:
        value=stream.file(image) if kind=='file' else stream.compact(URI) if kind=='literal_file' else URI
        original={'scenarioData':{'nodes':[{'id':'a','imageUrl':value,'text':'Texto original','choices':[{'target':'b','score':3}]},{'id':'b','imageUrl':value}]},'motion':{'entrance':'left'},'htmlContent':'<img src="'+URI+'">'}
        course=copy.deepcopy(original)
        stats=externalize_scorm_images(course,tmp_path/'assets')
        refs=[n['imageUrl'] for n in course['scenarioData']['nodes']]
        assert refs[0]==refs[1] and refs[0].startswith('assets/')
        assert (tmp_path/refs[0]).read_bytes()==PNG
        assert stats['references']==2 and stats['newFiles']==1
        for node in course['scenarioData']['nodes']:node['imageUrl']=value
        assert course==original
        assert not list((tmp_path/'assets').glob('*.part'))
    finally:CURRENT.reset(token);stream.close()

def test_invalid_media_and_non_raster_are_not_rewritten(tmp_path):
    course={'bad':'data:image/png;base64,INVALID!','svg':'data:image/svg+xml;base64,PHN2Zy8+','text':'<img src="'+URI+'">'}
    before=copy.deepcopy(course);externalize_scorm_images(course,tmp_path)
    assert course==before and not list(tmp_path.iterdir())

def test_scorm_export_separates_streamed_scenario_images_and_preserves_history(tmp_path,monkeypatch):
    from models import Project
    from services.scorm_exporter import export_scorm_package
    from services.practice_pauses import apply,course_plan
    from services.export_integrity import validate_export
    image=tmp_path/'source.png';image.write_bytes(PNG)
    def deferred(*args):
        assert CURRENT.get() is not None
        return CURRENT.get().file(image)
    monkeypatch.setattr('services.scorm_exporter._read_image_as_data_uri',deferred)
    scenario={'title':'Decisão','startNodeId':'a','config':{'contrast':'dark'},'nodes':[{'id':'a','type':'scene','imageUrl':'/api/projects/p/assets/source.png','text':'O que fazer?','choices':[{'id':'c','text':'Ouvir','target':'b','score':2}]},{'id':'b','type':'ending','imageUrl':'/api/projects/p/assets/source.png','text':'Conclusão'}]}
    original_slide={'id':'s','title':'Cenário','contentType':'scenario','width':960,'height':540,'duration':60,'elements':[{'id':'e','type':'scenario','scenarioData':scenario,'timelineMotion':{'enabled':True,'entrance':'fade'},'x':0,'y':0,'width':960,'height':540}]}
    rows=[{'index':0,'topic':'Empatia','spec':{'kind':'choice','prompt':'Como ouvir?','options':['Interromper','Escutar'],'correct':1,'feedback':'Ouça antes de responder.'}}]
    slides=apply([original_slide],{'s':0},rows,'same-course')
    project=Project(**{'id':'p','name':'QA cenário','enableVlibras':False,'course':{'metadata':{'title':'QA cenário'},'slides':slides}})
    before=project.model_dump();plan=course_plan(before['course'])
    archive=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'packages'))
    validate_export(archive,3)
    with zipfile.ZipFile(archive) as package:
        saved=json.loads(package.read('course.json'));nodes=saved['slides'][0]['elements'][0]['scenarioData']['nodes']
        assert nodes[0]['imageUrl']==nodes[1]['imageUrl']
        assert package.read(nodes[0]['imageUrl'])==PNG
        assert nodes[0]['imageUrl'] in package.read('imsmanifest.xml').decode()
        restored=copy.deepcopy(saved['slides'][0]['elements'][0]['scenarioData'])
        for node in restored['nodes']:node['imageUrl']='/api/projects/p/assets/source.png'
        assert restored==scenario
        assert saved['slides'][0]['elements'][0]['timelineMotion']==before['course']['slides'][0]['elements'][0]['timelineMotion']
        assert course_plan(saved)==plan
        assert '__SCORMIFY_' not in package.read('course.json').decode()
    assert project.model_dump()==before
