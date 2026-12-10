import base64, copy, json, re, zipfile
from pathlib import Path
import pytest
from services.didactic_pptx_viewport import fit_pptx_document, pptx_geometry, CSS, MARKER
from services.didactic_structuring import content_elements
from test_didactic_pptx import deck, make


def legacy(illustration=False):
    session=make(deck(1));slide=session['storyboard']['slides'][0]
    added={'type':'image','url':'/api/projects/p/assets/additional.png'} if illustration else None
    document=content_elements(slide,'p','assets_test',added)[0]['htmlContent']
    return re.sub(r'<style id="'+MARKER+r'">[\s\S]*?</style>','',document)


@pytest.mark.parametrize('illustration',[False,True])
def test_saved_documents_get_only_an_idempotent_style_without_replacing_objects(illustration):
    original=legacy(illustration);fixed=fit_pptx_document(original)
    style=re.search(r'<style id="'+MARKER+r'">[\s\S]*?</style>',fixed)[0]
    assert fixed.replace(style,'')==original and fit_pptx_document(fixed)==fixed
    assert 'container-type:size' in fixed and '100cqh' in fixed and 'object-fit:contain' in fixed
    assert fixed.count('data-pptx-shape=')==original.count('data-pptx-shape=')
    assert fixed.count('<img')==original.count('<img') and fixed.count('<table')==original.count('<table')
    assert fixed.count('class="additional"')==int(illustration)
    assert '.additional>figcaption{display:none!important}' in fixed


def test_other_html_and_activities_are_exactly_unchanged():
    for raw in [None,'','<html><p>Texto</p></html>','<html><script id="assessment-data">{}</script></html>',
                '<html><div data-didactic-pptx="1" style="aspect-ratio:1920/1080"></div></html>']:
        assert fit_pptx_document(raw)==raw

def test_previous_viewport_style_is_updated_without_touching_illustration_or_source():
    fixed=fit_pptx_document(legacy(True))
    old=fixed.replace('.additional>figcaption{display:none!important}', '.additional>figcaption{font-size:20px}')
    assert fit_pptx_document(old)==fixed


def test_frontend_and_export_styles_are_identical():
    root=Path(__file__).resolve().parents[2]
    frontend=(root/'frontend/src/utils/didacticPptxViewport.js').read_text(encoding='utf-8')
    assert frontend.split('String.raw`',1)[1].split('`;',1)[0].strip()==CSS.strip()
    # Generic page/fit wrappers must not undo the bounded native viewport.
    for path in ['frontend/src/utils/htmlUtils.js','backend/services/html_exporter.py','backend/services/export_assets/player.js']:
        assert MARKER in (root/path).read_text(encoding='utf-8')

def test_legacy_full_slide_element_fits_shorter_slide_without_mutating_or_overriding_authored_small_boxes():
    element={'type':'html','htmlContent':legacy(),'x':0,'y':0,'width':1920,'height':1080}
    before=copy.deepcopy(element)
    assert pptx_geometry(element,1920,820)=={'x':0,'y':0,'width':1920,'height':820,'objectFit':'cover','htmlDisplayMode':'page'}
    assert element==before
    assert pptx_geometry({**element,'width':600},1920,820)=={}
    assert pptx_geometry({**element,'htmlContent':'<p>Quiz</p>'},1920,820)=={}


@pytest.mark.asyncio
async def test_old_course_exports_contain_fix_without_mutating_saved_content_or_using_providers(tmp_path,monkeypatch):
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from services import ai_agent
    from models import Project
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:(_ for _ in ()).throw(AssertionError('No AI')))
    raw=legacy(True)
    project=Project(id='p',name='Viewport test',enableVlibras=False)
    # Use model validation to mirror a pre-existing generated course.
    saved=project.model_dump()
    saved['course']['slides']=[{'id':'s','title':'Original','width':1920,'height':820,'elements':[
        {'id':'e','type':'html','htmlContent':raw,'x':0,'y':0,'width':1920,'height':1080,'didacticSourceBlocks':['original']}]}]
    project=Project.model_validate(saved);before=copy.deepcopy(project.model_dump())
    assets=tmp_path/'storage/p/assets';assets.mkdir(parents=True)
    # Extract source image bytes used by the synthetic deck. No network is needed.
    from services.didactic_structuring import extract
    parsed=extract('source.pptx',deck(1))
    for image in parsed['images']:(assets/image['filename']).write_bytes(base64.b64decode(image['data']))
    from test_didactic_structuring import png
    (assets/'additional.png').write_bytes(png())
    out=tmp_path/'test.html'
    await generate_standalone_html(project.model_dump(),str(assets),output_path=str(out))
    html=out.read_text(encoding='utf-8')
    payload=json.JSONDecoder().raw_decode(html.split('var courseData = ',1)[1])[0]
    content=payload['slides'][0]['elements'][0]['htmlContent']
    assert payload['slides'][0]['elements'][0]['height']==820
    if content.startswith('__B64__:'):content=base64.b64decode(content[8:]).decode('utf-8')
    assert MARKER in content and 'object-fit:contain' in content and 'Ilustração adicional' in content
    archive=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:
        courses=[n for n in z.namelist() if n.endswith('course.json')]
        assert courses
        course=json.loads(z.read(courses[0]))
        exported=course['slides'][0]['elements'][0]['htmlContent']
        assert course['slides'][0]['elements'][0]['height']==820
        assert MARKER in exported and 'Ilustração adicional' in exported and 'class="additional"' in exported
        assert 'data:image/png;base64,' in exported
    assert project.model_dump()==before and MARKER not in before['course']['slides'][0]['elements'][0]['htmlContent']
