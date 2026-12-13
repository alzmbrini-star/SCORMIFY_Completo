import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from bs4 import BeautifulSoup
from fastapi import HTTPException
from test_original_slides_recovery import fixture
from services.original_slides_recovery import restored_slides
from services.didactic_structuring import digest
from services.source_visual_composition import compose, plan, apply, asset, normalized


def recovered():
    p,s=fixture();p['course']['slides']=restored_slides(p,s)
    p['originalSlidesRecovery']={'sessionId':s['id'],'slidesHash':digest(p['course']['slides'])}
    return p,s


def test_all_67_exact_text_and_non_html_fields_and_36_proposals():
    p,s=recovered();before=copy.deepcopy((p,s));slides,review=plan(p,s)
    assert (p,s)==before and review['sourceCount']==67 and review['pendingCount']==36
    assert [x['id'] for x in slides]==[x['id'] for x in p['course']['slides']]
    for old,new in zip(p['course']['slides'],slides):
        assert {k:v for k,v in old.items() if k!='elements'}=={k:v for k,v in new.items() if k!='elements'}
        assert {k:v for k,v in old['elements'][0].items() if k!='htmlContent'}=={k:v for k,v in new['elements'][0].items() if k!='htmlContent'}
        source=BeautifulSoup(old['elements'][0]['htmlContent'],'html.parser').select_one('article').get_text(' ',strip=True)
        visible=BeautifulSoup(new['elements'][0]['htmlContent'],'html.parser').select('[data-original-copy]')
        assert normalized(' '.join(x.get_text(' ',strip=True) for x in visible))==normalized(source)
    assert plan(p,s)[0]==slides


def test_long_text_manual_panels_exact_words_and_contain_images():
    text=' '.join('Palavra'+str(i) for i in range(1000))
    raw='<main><article><p>'+text+'</p><figure><img src="/existing.png"><figcaption>Origem</figcaption></figure></article></main>'
    result,count=compose(raw,1,67)
    assert count>2 and 'Próximo trecho' in result and '/existing.png' in result
    assert 'id="__scormify_fit_v3"' in result
    assert 'object-fit:contain' in asset('composition.css') and 'showModal' in result
    for forbidden in ('fetch(', 'setInterval(', 'setTimeout(', 'parent.', 'localStorage'):
        assert forbidden not in asset('composition.js')


def test_cover_reuses_existing_image_and_does_not_change_words():
    text='Guia de criação de conteúdos com SCORMIFY Agente Editor e produção híbrida Para autores. Edição de 24 de outubro de 2026.'
    result,count=compose('<main><article><p>'+text+'</p></article></main>',0,67,'/saved.jpg')
    assert '<h2>Guia de criação' in result and '/saved.jpg' in result and count==1
    assert '<h1>' not in result


def test_original_heading_is_retained_once_and_body_sentences_not_cut():
    text='GUIA DE CRIAÇÃO DE CONTEÚDOS COM SCORMIFY Como escolher o modo de produção Uma explicação original completa. Outro parágrafo importante.'
    result,count=compose('<main><article><p>'+text+'</p></article></main>',3,67,heading='Como escolher o modo de produção')
    soup=BeautifulSoup(result,'html.parser')
    assert soup.h2.get_text()=='Como escolher o modo de produção' and soup.h1 is None
    assert normalized(soup.select_one('[data-original-copy]').get_text(' ',strip=True))==text


def test_split_comparison_reassembled_into_same_two_slots_exactly():
    from services.source_visual_composition import comparison_group
    from services.didactic_structuring import source_html
    labels=['CAMINHO','MELHOR PONTO DE PARTIDA','PAPEL DO AUTOR']
    rows=[['Agente','Documento ou conteúdo a transformar em curso','Orientar o briefing e aprovar a proposta pedagógica'],
          ['Editor','Roteiro pronto ou layout que exige controle','Montar slides e configurar cada recurso'],
          ['Híbrido','Curso novo com exigências de qualidade e marca','Gerar uma base e refinar conteúdos e interações'],
          ['Tradicional integrado','PPT vídeos ilustrações e código já produzidos','Reaproveitar materiais e acrescentar interatividade']]
    text='Explicação original. '+' '.join(labels+sum(rows,[]))+' 02'
    parts=[text[:230],text[230:]]
    # Extraction splits at a space, never inside a word.
    cut=text.rfind(' ',0,230);parts=[text[:cut],text[cut:]]
    blocks={str(i):{'id':str(i),'kind':'text','text':part,'origin':{'sourceId':'pdf','page':2}} for i,part in enumerate(parts)}
    slides=[{'id':'a'},{'id':'b'}];originals=[{'didacticSourceBlocks':['0']},{'didacticSourceBlocks':['1']}]
    fixed,audit=comparison_group(slides,originals,blocks)
    assert len(fixed)==2 and audit[0]['slideIds']==['a','b']
    docs=[compose(fixed[i],i+3,67)[0] for i in range(2)]
    whole=normalized(' '.join(c.get_text(' ',strip=True) for doc in docs for c in BeautifulSoup(doc,'html.parser').select('[data-original-copy]')))
    assert whole==normalized(text) and 'sv-card-grid' in docs[1]
    assert 'ResizeObserver(fit)' in asset('composition.js')
    # Same words, corrupted reading order from wrapped PDF table columns.
    interleaved='Explicação original. '+' '.join(labels)+' '+' '.join(reversed(' '.join(sum(rows,[])).split()))+' 02'
    cut=interleaved.rfind(' ',0,230)
    blocks['0']['text'],blocks['1']['text']=interleaved[:cut],interleaved[cut:]
    fixed,audit=comparison_group(slides,originals,blocks)
    assert len(fixed)==2 and audit[0]['wordInventoryHash']
    assert 'Orientar o briefing e aprovar a proposta pedagógica' in fixed[1]
    blocks['1']['text']+=' palavra adicional'
    assert comparison_group(slides,originals,blocks)==({},[])


@pytest.mark.parametrize('mutation',['edit','order','activity','draft','changed_source'])
def test_changes_and_protected_content_block(mutation):
    p,s=recovered()
    if mutation=='edit':p['course']['slides'][0]['title']='changed'
    if mutation=='order':p['course']['slides'].reverse();p['originalSlidesRecovery']['slidesHash']=digest(p['course']['slides'])
    if mutation=='activity':p['course']['slides'][0]['annotations']=[{'type':'circle'}];p['originalSlidesRecovery']['slidesHash']=digest(p['course']['slides'])
    if mutation=='draft':s['projectId']='other'
    if mutation=='changed_source':s['storyboard']['slides'][0]['elements'][0]['content']='changed'
    with pytest.raises(ValueError):plan(p,s)


def test_backup_cas_idempotency_and_only_target_writes():
    p,s=recovered();slides,review=plan(p,s)
    db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1))))
    backup=AsyncMock(return_value='backup');reload=AsyncMock(return_value=s)
    result=asyncio.run(apply(db,p,s,review['fingerprint'],'u',reload,backup))
    guard,update=db.projects.update_one.call_args.args
    assert guard['id']=='target' and guard['course']==p['course']
    assert set(update['$set'])=={'course.slides','course.updatedAt','updatedAt','sourceVisualComposition'}
    assert result['pendingCount']==36 and result['backupId']=='backup'
    p['course']['slides']=update['$set']['course.slides'];p['sourceVisualComposition']=update['$set']['sourceVisualComposition']
    db.projects.update_one.reset_mock();backup.reset_mock()
    assert asyncio.run(apply(db,p,s,review['fingerprint'],'u',reload,backup))['alreadyApplied']
    backup.assert_not_awaited();db.projects.update_one.assert_not_awaited()


def test_stale_preview_concurrent_edits_and_backup_failure_abort():
    p,s=recovered();_,review=plan(p,s)
    backup=AsyncMock(return_value='backup')
    db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=0))))
    with pytest.raises(HTTPException):asyncio.run(apply(db,p,s,'stale','u',AsyncMock(return_value=s),backup))
    backup.assert_not_awaited()
    with pytest.raises(HTTPException):asyncio.run(apply(db,p,s,review['fingerprint'],'u',AsyncMock(return_value=s),backup))
    changed=copy.deepcopy(s);changed['updatedAt']='changed'
    db.projects.update_one.reset_mock()
    with pytest.raises(HTTPException):asyncio.run(apply(db,p,s,review['fingerprint'],'u',AsyncMock(return_value=changed),backup))
    db.projects.update_one.assert_not_awaited()
    with pytest.raises(RuntimeError):asyncio.run(apply(db,p,s,review['fingerprint'],'u',AsyncMock(return_value=s),AsyncMock(side_effect=RuntimeError('backup'))))
    db.projects.update_one.assert_not_awaited()


def test_scorm_and_html_packaged_source_without_providers(tmp_path):
    from services.html_exporter import generate_html_template
    from services.scorm_exporter import export_scorm_package
    from models import Project
    import zipfile,base64,re
    p,s=recovered();p['course']['slides']=plan(p,s)[0][:2]
    p['course']['id']='course';p['course']['title']='Teste';p['name']='Teste'
    p.pop('updatedAt',None)
    html=generate_html_template('Teste',p['course'],1920,1080,enable_vlibras=False)
    decoded=''.join(base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',html))
    assert 'source-visual-v1' in decoded and 'Original 0' in decoded and 'Original 1' in decoded
    zipped=export_scorm_package(Project(**p),str(tmp_path),str(tmp_path))
    with zipfile.ZipFile(zipped) as archive:
        data=''.join(archive.read(n).decode('utf-8',errors='ignore') for n in archive.namelist() if n.endswith(('.js','.json','.html')))
        decoded=''.join(base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',data))
        assert 'source-visual-v1' in data+decoded
