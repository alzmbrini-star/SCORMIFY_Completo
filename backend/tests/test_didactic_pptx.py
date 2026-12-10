import base64,copy,io,hashlib,os
from pathlib import Path
import pytest
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from services.didactic_structuring import extract,public_source,build_structure,build_storyboard,validate,source_html,content_elements
from test_didactic_structuring import png

def deck(count=4,unsupported=False):
    p=Presentation()
    for number in range(count):
        s=p.slides.add_slide(p.slide_layouts[6])
        shape=s.shapes.add_shape(MSO_SHAPE.STAR_5_POINT if unsupported else MSO_SHAPE.ROUNDED_RECTANGLE,Inches(1),Inches(1),Inches(6),Inches(1))
        shape.fill.solid();shape.fill.fore_color.rgb=RGBColor(20,40,60)
        shape.text='Título original '+str(number+1)
        shape.text_frame.paragraphs[0].runs[0].font.size=Pt(32)
        text=s.shapes.add_textbox(Inches(1),Inches(3),Inches(5),Inches(1));text.text='Texto <original> & inalterado.'
        s.shapes.add_picture(io.BytesIO(png()),Inches(7),Inches(2))
        t=s.shapes.add_table(2,2,Inches(1),Inches(4),Inches(7),Inches(2)).table
        t.cell(0,0).text='Etapa';t.cell(0,1).text='Resultado';t.cell(1,0).text='Ouvir';t.cell(1,1).text='Compreender'
    stream=io.BytesIO();p.save(stream);return stream.getvalue()

def make(raw,ends=None):
    source=public_source(extract('original.pptx',raw));config={'contentMode':'didactic_structuring','didacticModuleEnds':ends or []}
    structure=build_structure([source],config);storyboard=build_storyboard(structure,[source],'assets_test')
    return {'config':config,'structure':structure,'storyboard':storyboard,'didacticSources':[source],'documentExtraction':{'assetProjectId':'assets_test'}}

def test_native_shapes_and_table_stay_with_their_source_slide_without_providers():
    raw=deck();before=hashlib.sha256(raw).hexdigest();s=make(raw,[2,4]);source=s['didacticSources'][0]
    assert not source['blocking']
    assert [len([sl for sl in m['slides'] if sl.get('pptxLayout')]) for m in s['structure']['modules']]==[2,2]
    lessons=[sl for sl in s['storyboard']['slides'] if sl.get('pptxLayout')]
    assert len(lessons)==4 and [sl['originalSlide'] for sl in lessons]==[1,2,3,4]
    for sl in lessons:
        body=sl['elements'][0]['content']
        assert 'data-pptx-shape="roundRect"' in body and 'background:#14283C' in body
        assert '<table' in body and '&lt;original&gt; &amp; inalterado.' in body
        assert '/api/projects/assets_test/assets/docx_' in body and '__DIDACTIC_ASSET__' not in body
        assert 'container-type:inline-size' in body and 'cqw' in body
    assert hashlib.sha256(raw).hexdigest()==before
    validate(s)
    from services.agent_remaining_cost import quote
    from test_agent_remaining_cost import FX,RATES
    quantities={item['kind']:item['quantity'] for item in quote(s,FX,RATES)['items']}
    assert quantities['content_image']==0 and quantities['assessment_text']==4
    assert quantities['assessment_image']==6 and quantities['scenario_text']==2 and quantities['scenario_image']==2
    rendered=content_elements(lessons[0],'new_project','assets_test')[0]['htmlContent']
    assert '/api/projects/new_project/assets/' in rendered and 'data-didactic-pptx' in rendered
    assert source['sha256']==before

def test_preview_and_export_use_identical_isolated_text_fit_runtime():
    from services.didactic_pptx import FIT_JS
    root=Path(__file__).resolve().parents[2]
    frontend=(root/'frontend/src/lib/didacticPptxFit.js').read_text(encoding='utf-8')
    assert frontend.split('String.raw`',1)[1].rsplit('`;',1)[0].strip()==FIT_JS.strip()
    s=make(deck(1));sl=s['storyboard']['slides'][0]
    rendered=content_elements(sl,'project','assets_test')[0]['htmlContent']
    assert FIT_JS in rendered and 'data-pptx-text' in rendered
    assert 'transform:scale' not in FIT_JS and 'requestAnimationFrame' in FIT_JS

def test_auto_modules_use_three_original_slides_not_object_count():
    s=make(deck(7));assert [len([sl for sl in m['slides'] if sl.get('pptxLayout')]) for m in s['structure']['modules']]==[3,3,1]
    validate(s)

@pytest.mark.parametrize('ends',[[0],[3,2],[99],[2,2],['2'],[True]])
def test_invalid_module_boundaries_do_not_drop_original_slides(ends):
    with pytest.raises(ValueError,match='limites'):make(deck(),ends)

def test_unknown_geometry_still_blocks_instead_of_being_replaced_with_rectangle():
    s=make(deck(1,True));assert s['didacticSources'][0]['blocking']
    with pytest.raises(ValueError,match='pendentes'):validate(s)

def test_model_cannot_split_the_objects_of_one_slide_into_different_modules():
    s=make(deck(2));source=s['didacticSources'][0];ids=[b['id'] for b in source['blocks']]
    with pytest.raises(ValueError,match='Não separe'):
        build_structure([source],s['config'],[{'title':'A','blockIds':ids[:1]},{'title':'B','blockIds':ids[1:]}])

REAL=Path(os.environ.get('DIDACTIC_PPTX_FIXTURE','__no_customer_fixture__'))
@pytest.mark.skipif(not REAL.is_file(),reason='Customer fixture is local and never committed')
def test_real_user_deck_ten_lessons_four_modules_all_objects_and_assets():
    raw=REAL.read_bytes();s=make(raw,[3,6,8,10]);source=s['didacticSources'][0];native=Presentation(io.BytesIO(raw))
    assert not source['blocking'] and len(source['blocks'])==94 and len(source['images'])==12
    assert len(s['storyboard']['slides'])==22
    assert [[sl['originalSlide'] for sl in m['slides'] if sl.get('pptxLayout')] for m in s['structure']['modules']]==[[1,2,3],[4,5,6],[7,8],[9,10]]
    for number,slide in enumerate(native.slides,1):
        original_text=[shape.text for shape in slide.shapes if getattr(shape,'has_text_frame',False) and shape.text]
        texts=[b['text'] for b in source['blocks'] if b['origin']['slide']==number and b['kind']=='text']
        assert texts==original_text
        assert sum(b['origin']['slide']==number for b in source['blocks'])==len(slide.shapes)
    parsed=extract('original.pptx',raw)
    assert [base64.b64decode(i['data']) for i in parsed['images']]==[shape.image.blob for sl in native.slides for shape in sl.shapes if int(shape.shape_type)==13]
    validate(s)

@pytest.mark.asyncio
async def test_native_layout_survives_html_and_scorm_packaging_without_ai(tmp_path,monkeypatch):
    import zipfile
    from services import ai_agent
    from services.agent_generation_budget import active_budget,PaidPlan
    from services.agent_remaining_cost import quote
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from models import Project
    from test_agent_remaining_cost import FX,RATES
    raw=deck(2);s=make(raw);s['config']['enabledResources']={'quiz':False,'interactive_assessment':False,'scenario':False}
    s['structure']=build_structure(s['didacticSources'],s['config']);s['storyboard']=build_storyboard(s['structure'],s['didacticSources'],'assets_test')
    before=copy.deepcopy(s)
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:(_ for _ in ()).throw(AssertionError('No provider')))
    q=quote(s,FX,RATES);token=active_budget.set(PaidPlan({'quote':q,'ceilingBrl':0},lambda e:(_ for _ in ()).throw(AssertionError('No paid work'))))
    try:course=await ai_agent.generate_course_from_storyboard('test',s['storyboard'],{**s['config'],'_sourceAssetProject':'assets_test'},project_id='native-course')
    finally:active_budget.reset(token)
    assert len(course['slides'])==2
    for sl in course['slides']:
        markup=sl['elements'][0]['htmlContent']
        assert 'data-didactic-pptx' in markup and 'roundRect' in markup and 'cqw' in markup and '<table' in markup
    assets=tmp_path/'storage/native-course/assets';assets.mkdir(parents=True)
    parsed=extract('source.pptx',raw)
    for i in parsed['images']:(assets/i['filename']).write_bytes(base64.b64decode(i['data']))
    project=Project(id='native-course',name='Native test',course=course,enableVlibras=False);saved=project.model_dump()
    output=tmp_path/'course.html';await generate_standalone_html(saved,str(assets),output_path=str(output))
    archive=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'))
    assert output.stat().st_size and project.model_dump()==saved and s==before
    with zipfile.ZipFile(archive) as z:
        assert 'imsmanifest.xml' in z.namelist()
        for i in parsed['images']:
            names=[name for name in z.namelist() if name.endswith('/'+i['filename'])]
            assert names and z.read(names[0])==base64.b64decode(i['data'])
