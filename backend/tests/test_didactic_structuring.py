import asyncio,base64,copy,io,json,subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from PIL import Image
from services.didactic_structuring import *

def png():
    stream=io.BytesIO();Image.new('RGB',(32,24),(12,34,56)).save(stream,format='PNG');return stream.getvalue()

def docx():
    from docx import Document
    document=Document();document.add_heading('Escuta e empatia',0)
    document.add_paragraph('Escute antes de julgar. Não complete conceitos com informações externas.')
    document.add_paragraph('Mesmo exemplo original.');document.add_paragraph('Mesmo exemplo original.')
    table=document.add_table(rows=1,cols=2);table.cell(0,0).text='Etapa';table.cell(0,1).text='Ouvir'
    document.add_picture(io.BytesIO(png()))
    stream=io.BytesIO();document.save(stream);return stream.getvalue()

def session(resources=None):
    source=public_source(extract('Empatia.docx',docx()))
    config={'contentMode':MODE,'title':'Empatia','enabledResources':resources if resources is not None else {'quiz':True,'interactive_assessment':True,'scenario':True},'assessmentQuestionCount':3}
    structure=build_structure([source],config)
    return {'id':'draft','userId':'u','config':config,'didacticSources':[source],'documentExtraction':{'assetProjectId':'docximport_test'},
            'structure':structure,'storyboard':build_storyboard(structure,[source],'docximport_test')}

def test_docx_exact_text_table_image_bytes_duplicates_and_origin():
    raw=docx();source=extract('Empatia.docx',raw)
    assert source['sha256']==hashlib.sha256(raw).hexdigest()
    assert base64.b64decode(source['images'][0]['data'])==png()
    assert any(b['kind']=='table' and 'Ouvir' in b['text'] for b in source['blocks'])
    assert all(b['origin']['filename']=='Empatia.docx' and b['origin']['page'] is None for b in source['blocks'])
    assert source['blocks'][-1]['contextText']
    s=session();assert s['structure']['duplicates'];validate(s)
    assert len([b for b in s['didacticSources'][0]['blocks'] if b['text']=='Mesmo exemplo original.'])==2

@pytest.mark.parametrize('legacy',[False,True])
def test_composed_docx_with_images_approves_without_source_changes(legacy):
    s=session();s['config']['pedagogyComposition']=True
    s['structure']=build_structure(s['didacticSources'],s['config'])
    s['storyboard']=build_storyboard(s['structure'],s['didacticSources'],s['documentExtraction']['assetProjectId'])
    lookup={b['id']:b for source in s['didacticSources'] for b in source['blocks']}
    if legacy:
        for slide in s['storyboard']['slides']:
            if slide.get('derivedActivity'):
                slide['sourceExcerpt']='\n\n'.join(lookup[r]['text'] for r in slide['sourceRefs'])
    before=copy.deepcopy(s);validate(s);assert s==before
    s['didacticSourceApproval']={'revision':review_revision(s)};validate(s,approved=True)
    activity=next(sl for sl in s['storyboard']['slides'] if sl.get('derivedActivity'))
    activity['sourceExcerpt']+=' Texto que não pertence à fonte.'
    with pytest.raises(ValueError,match='fonte da atividade mudou'):validate(s)

def test_composition_still_rejects_changed_original_text_and_invalid_activity_reference():
    s=session();s['config']['pedagogyComposition']=True
    s['structure']=build_structure(s['didacticSources'],s['config'])
    s['storyboard']=build_storyboard(s['structure'],s['didacticSources'],s['documentExtraction']['assetProjectId'])
    broken=copy.deepcopy(s);broken['didacticSources'][0]['blocks'][0]['text']+=' Alterado'
    with pytest.raises(ValueError):validate(broken)
    activity=next(sl for sl in s['storyboard']['slides'] if sl.get('derivedActivity'))
    activity['sourceRefs'].append('referencia-inexistente')
    with pytest.raises(ValueError,match='referências válidas'):validate(s)

def test_tutor_explains_safe_confirmation_without_paid_generation():
    from services.creator_guide import GUIDE
    topic=next(t for t in GUIDE if t['id']=='didactic-source-empty-image-blocks')
    text=' '.join(topic['steps'])
    for term in ('Storyboard','Confirmar prévia','representação antiga exata','alterações reais','orçamento','Cursos existentes permanecem intactos'):
        assert term in text

def test_pdf_keeps_page_context_native_image_and_all_text():
    import fitz
    document=fitz.open();page=document.new_page();page.insert_text((30,30),'Existing instructional text.');page.draw_rect(fitz.Rect(20,50,200,150));page.insert_image(fitz.Rect(30,60,62,84),stream=png())
    source=extract('material.pdf',document.tobytes());document.close()
    assert any('Existing instructional text.' in b['text'] for b in source['blocks'])
    assert len(source['images'])>=2
    assert all(b['origin']['page']==1 for b in source['blocks'])
    assert not source['blocking']

def test_pptx_native_text_and_picture_without_converter():
    from pptx import Presentation
    from pptx.util import Inches
    presentation=Presentation();slide=presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1),Inches(1),Inches(3),Inches(1)).text='Original slide content'
    slide.shapes.add_picture(io.BytesIO(png()),Inches(1),Inches(3))
    stream=io.BytesIO();presentation.save(stream)
    source=extract('treinamento.pptx',stream.getvalue())
    assert source['blocks'][0]['text']=='Original slide content'
    assert base64.b64decode(source['images'][0]['data'])==png()
    assert all(b['origin']['slide']==1 for b in source['blocks'])

def test_scanned_pdf_local_ocr_failure_blocks_instead_of_silent_loss(monkeypatch):
    import fitz
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:(_ for _ in ()).throw(FileNotFoundError('test only')))
    document=fitz.open();document.new_page()
    source=extract('scan.pdf',document.tobytes());document.close()
    assert source['images'] and source['blocking']
    s=session();s['didacticSources'][0]['blocking']=['OCR pendente']
    with pytest.raises(ValueError,match='pendentes'):validate(s)

def test_long_text_chunks_keep_every_character():
    from docx import Document
    document=Document();text=('Texto original com espaços. '*300)+'Fim preservado.'
    document.add_paragraph(text);stream=io.BytesIO();document.save(stream)
    source=extract('longo.docx',stream.getvalue())
    assert ''.join(b['text'] for b in source['blocks'])==text
    assert max(len(b['text']) for b in source['blocks'])<=1200

def test_source_and_activity_tampering_or_missing_blocks_invalidates_preview():
    s=session();before=copy.deepcopy(s);validate(s);assert s==before
    with pytest.raises(ValueError,match='confirme'):validate(s,approved=True)
    s['didacticSourceApproval']={'revision':review_revision(s)};validate(s,approved=True)
    s['storyboard']['slides'][0]['elements'][0]['content']+='<p>New unsupported knowledge</p>'
    with pytest.raises(ValueError,match='original mudou'):validate(s)
    s=session();s['storyboard']['slides'].pop(0)
    with pytest.raises(ValueError,match='todos os blocos'):validate(s)
    s=session();next(sl for sl in s['storyboard']['slides'] if sl.get('derivedActivity'))['sourceExcerpt']='Invented facts'
    with pytest.raises(ValueError,match='fonte da atividade'):validate(s)

def test_quote_contains_only_derived_work_and_no_content_ai():
    from services.agent_remaining_cost import quote
    from test_agent_remaining_cost import FX,RATES,counts
    s=session();before=copy.deepcopy(s);q=quote(s,FX,RATES)
    c=counts(q)
    assert c['content_image']==0 and c['assessment_text']>0 and c['assessment_image']==3*c['assessment_text']/2
    assert c['scenario_text']==c['scenario_image']>0
    assert q['complete'] and s==before

def test_optional_illustrations_are_explicit_additions_and_budget_revisions_follow_prompts():
    from services.agent_remaining_cost import quote
    from services.agent_generation_budget import revision
    from test_agent_remaining_cost import FX,RATES,counts
    s=session();before=copy.deepcopy(s)
    assert counts(quote(s,FX,RATES))['content_image']==0
    media={'0':{'type':'ai_image','didacticImagePrompt':'Ilustração conceitual de escuta.'}}
    assert counts(quote(s,FX,RATES,media))['content_image']==1
    revised=copy.deepcopy(media);revised['0']['didacticImagePrompt']='Outra direção visual.'
    assert revision(s,media)!=revision(s,revised)
    image_slide=next(sl for sl in s['storyboard']['slides'] if sl.get('didacticSourceBlocks') and '<img ' in sl['elements'][0]['content'])
    original=image_slide['elements'][0]['content']
    result=content_elements(image_slide,'new','docximport_test',{'type':'image','url':'/api/projects/docximport_test/assets/client.png','source':'client_upload'})
    assert original.replace('/api/projects/docximport_test/','/api/projects/new/') in result[0]['htmlContent']
    assert result[0]['htmlContent'].count('<img ')==2 and 'Imagem adicional enviada pelo cliente.' in result[0]['htmlContent']
    assert s==before

def test_free_source_only_plan_does_not_require_a_fake_image_tariff():
    from services.agent_generation_budget import PaidPlan
    from services.agent_remaining_cost import quote
    from test_agent_remaining_cost import FX
    s=session({'quiz':False,'interactive_assessment':False,'scenario':False})
    q=quote(s,FX,{})
    assert q['complete'] and q['estimatedBrl']==0
    assert all(item['quantity']==0 for item in q['items'])
    plan=PaidPlan({'quote':q,'ceilingBrl':0},lambda event:(_ for _ in ()).throw(AssertionError('No paid work')))
    assert plan.limits['image']==0

@pytest.mark.asyncio
async def test_disabled_derived_activities_do_not_leave_empty_quizzes_or_create_paid_work():
    from services.agent_assessments import apply_media_assessments
    from services.agent_remaining_cost import quote
    from test_agent_remaining_cost import FX,RATES,counts
    s=session();slides=s['storyboard']['slides'];media={}
    for i,slide in enumerate(slides):
        if slide.get('assessmentRequest'):media[str(i)]={'interactiveAssessment':{'enabled':False,'images':False,'questionCount':3}}
        elif slide.get('derivedActivity')=='scenario':media[str(i)]={'scenarioEnabled':False}
    q=counts(quote(s,FX,RATES,media))
    assert all(q[k]==0 for k in ('content_image','assessment_text','assessment_image','scenario_text','scenario_image'))
    ask=AsyncMock(side_effect=AssertionError('No paid call when disabled'))
    project=[{'id':sl['id'],'elements':[]} for sl in slides]
    result=await apply_media_assessments(project,slides,media,ask)
    assert len(result)==sum(bool(sl.get('didacticSourceBlocks')) for sl in slides)
    ask.assert_not_awaited()

def test_docx_lists_and_hyperlinks_remain_source_content_not_new_copy():
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.opc.constants import RELATIONSHIP_TYPE
    document=Document();document.add_paragraph('Primeiro passo original',style='List Number');document.add_paragraph('Segundo passo original',style='List Number')
    paragraph=document.add_paragraph('Referência: ')
    link=OxmlElement('w:hyperlink');link.set(qn('r:id'),document.part.relate_to('https://example.com/original',RELATIONSHIP_TYPE.HYPERLINK,is_external=True))
    run=OxmlElement('w:r');text=OxmlElement('w:t');text.text='Material original';run.append(text);link.append(run);paragraph._p.append(link)
    stream=io.BytesIO();document.save(stream);source=extract('lista.docx',stream.getvalue())
    listing=next(b for b in source['blocks'] if b['kind']=='list')
    assert '<ol>' in listing['html'] and listing['text']=='Primeiro passo original\nSegundo passo original'
    assert any('href="https://example.com/original"' in b['html'] for b in source['blocks'])

@pytest.mark.asyncio
async def test_new_course_source_html_and_exports_never_call_ai(tmp_path,monkeypatch):
    from services import ai_agent
    from services.agent_generation_budget import active_budget,PaidPlan
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from models import Project
    from test_agent_remaining_cost import FX,RATES
    from services.agent_remaining_cost import quote
    s=session({'quiz':False,'interactive_assessment':False,'scenario':False});before=copy.deepcopy(s)
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:(_ for _ in ()).throw(AssertionError('No AI for source organization')))
    with pytest.raises(ValueError,match='plano de custos'):await ai_agent.generate_course_from_storyboard('draft',s['storyboard'],s['config'])
    q=quote(s,FX,RATES)
    token=active_budget.set(PaidPlan({'quote':q,'ceilingBrl':0},lambda e:(_ for _ in ()).throw(AssertionError('No paid operation'))))
    try:course=await ai_agent.generate_course_from_storyboard('draft',s['storyboard'],{**s['config'],'_sourceAssetProject':'docximport_test'},project_id='new-course')
    finally:active_budget.reset(token)
    assert len(course['slides'])==len(s['storyboard']['slides'])
    assert all(sl['didacticSourceBlocks'] for sl in course['slides'])
    asset_dir=tmp_path/'storage/new-course/assets';asset_dir.mkdir(parents=True)
    for image in s['didacticSources'][0]['images']:(asset_dir/image['filename']).write_bytes(png())
    project=Project(id='new-course',name='Empatia',course=course,enableVlibras=False)
    saved=project.model_dump()
    html_file=tmp_path/'course.html'
    await generate_standalone_html(saved,str(asset_dir),output_path=str(html_file))
    archive=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'))
    assert html_file.stat().st_size>0 and Path(archive).is_file() and project.model_dump()==saved and s==before
    assert all('New unsupported knowledge' not in e['htmlContent'] for slide in course['slides'] for e in slide['elements'])

def test_tutor_documents_actual_entry_cost_gate_limits_and_existing_courses():
    from services.creator_guide import GUIDE
    text=' '.join(next(t for t in GUIDE if t['id']=='didactic-structuring')['steps'])
    for phrase in ('Conteúdo','orçamento em reais','não substitui cursos existentes','OCR','JSON','sem eliminação automática'):
        assert phrase in text
