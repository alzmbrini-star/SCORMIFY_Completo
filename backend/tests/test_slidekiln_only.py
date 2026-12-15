import io,json
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
from fastapi import HTTPException

@pytest.mark.asyncio
async def test_panel_checks_configuration_without_external_io_or_exposing_secret(monkeypatch):
    from routes import health
    network=Mock(side_effect=AssertionError('No provider request for this check'))
    monkeypatch.setattr(health.httpx,'AsyncClient',network)
    monkeypatch.delenv('SLIDEKILN_API_KEY',raising=False)
    assert (await health._check_slidekiln())['status']=='not_configured'
    monkeypatch.setenv('SLIDEKILN_API_KEY','private-test-key')
    value=await health._check_slidekiln()
    assert value['status']=='configured' and 'não consultados' in value['note']
    assert 'private-test-key' not in json.dumps(value);network.assert_not_called()

@pytest.mark.asyncio
async def test_health_replaces_retired_service_and_keeps_super_admin_gate(monkeypatch):
    from routes import health
    for name in ('mongodb','openai','leonardo','heygen','elevenlabs','resend','krea','kling','gemini'):
        monkeypatch.setattr(health,'_check_'+name,AsyncMock(return_value={'status':'ok'}))
    monkeypatch.setenv('SLIDEKILN_API_KEY','test-key')
    monkeypatch.setattr(health,'_CACHE',{'data':None,'at':0})
    with pytest.raises(HTTPException) as denied:
        await health.integrations_health(user={'role':'editor'})
    assert denied.value.status_code==403
    value=await health.integrations_health(user={'role':'super_admin'})
    assert value['overall']=='ok' and value['integrations']['slidekiln']['status']=='configured'
    assert len(value['integrations'])==10 and not hasattr(health,'_check_'+'convertapi')

@pytest.mark.asyncio
async def test_retired_uploads_never_read_files_write_projects_or_submit_jobs(monkeypatch):
    from routes import projects_crud as route
    from fastapi import BackgroundTasks,UploadFile
    db=Mock();monkeypatch.setattr(route,'db',db)
    request=SimpleNamespace(json=AsyncMock(side_effect=AssertionError('No upload initialization')))
    file=UploadFile(filename='legacy.pptx',file=io.BytesIO(b'not sent'))
    calls=[lambda:route.init_chunked_upload(request,user={'user_id':'u'}),
           lambda:route.upload_chunk('old',file,user={'user_id':'u'}),
           lambda:route.complete_chunked_upload('old',BackgroundTasks(),user={'user_id':'u'}),
           lambda:route.upload_ppt(request,BackgroundTasks(),file,user={'user_id':'u'})]
    for call in calls:
        with pytest.raises(HTTPException) as refused:await call()
        assert refused.value.status_code==410 and 'SlideKiln' in refused.value.detail
    assert not db.mock_calls and file.file.tell()==0;request.json.assert_not_awaited()

def test_agent_extracts_pptx_text_tables_and_notes_locally_without_cloud(monkeypatch):
    from pptx import Presentation
    from pptx.util import Inches
    from services.pptx_text import extract_text
    import httpx
    network=Mock(side_effect=AssertionError('No cloud conversion'))
    monkeypatch.setattr(httpx,'AsyncClient',network)
    deck=Presentation();slide=deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1),Inches(1),Inches(5),Inches(2)).text='Texto original preservado'
    table=slide.shapes.add_table(1,2,Inches(1),Inches(3),Inches(5),Inches(1)).table
    table.cell(0,0).text='Etapa';table.cell(0,1).text='Conferir'
    slide.notes_slide.notes_text_frame.text='Notas do autor'
    source=io.BytesIO();deck.save(source);raw=source.getvalue()
    result=extract_text(raw)
    for term in ('Texto original preservado','Etapa\tConferir','Notas do autor'):assert term in result
    assert source.getvalue()==raw;network.assert_not_called()
    with pytest.raises(ValueError):extract_text(b'not a pptx')

def test_local_parser_cannot_fall_back_to_cloud(monkeypatch,tmp_path):
    from services import ppt_image_parser as parser
    monkeypatch.setattr(parser,'get_libreoffice_path',lambda:None)
    assert parser.convert_pptx_to_images('missing.pptx',str(tmp_path))==[]
    assert not hasattr(parser,'convert_pptx_to_images_cloud')

@pytest.mark.asyncio
async def test_agent_upload_reads_modern_pptx_locally_and_rejects_legacy_without_updates(monkeypatch):
    from routes import agent
    from fastapi import UploadFile
    session={'id':'draft','userId':'u'};update=AsyncMock()
    monkeypatch.setattr(agent,'db',SimpleNamespace(agent_sessions=SimpleNamespace(find_one=AsyncMock(return_value=session),update_one=update)))
    extract=Mock(return_value='Texto integral lido localmente')
    monkeypatch.setattr('services.pptx_text.extract_text',extract)
    result=await agent._agent_upload_content_impl('draft',None,UploadFile(filename='source.pptx',file=io.BytesIO(b'bytes')),None,None,{'user_id':'u'})
    assert result['contentLength']==len('Texto integral lido localmente')
    extract.assert_called_once_with(b'bytes')
    assert update.call_args.args[1]['$set']['contentText']=='Texto integral lido localmente'
    update.reset_mock();extract.reset_mock()
    for filename in ('source.ppt','source.doc'):
        with pytest.raises(HTTPException) as rejected:
            await agent._agent_upload_content_impl('draft',None,UploadFile(filename=filename,file=io.BytesIO(b'bytes')),None,None,{'user_id':'u'})
        assert rejected.value.status_code==422
    update.assert_not_awaited();extract.assert_not_called()

def test_tutor_has_one_provider_and_preserves_existing_courses():
    from services.creator_guide import GUIDE
    text=' '.join(next(t for t in GUIDE if t['id']=='slidekiln-only-integration')['steps'])
    for term in ('somente SlideKiln','não confirma chave válida','não cancela assinaturas','preservadas'):
        assert term in text
    assert not any('convertapi' in json.dumps(topic,ensure_ascii=False).lower() for topic in GUIDE)
