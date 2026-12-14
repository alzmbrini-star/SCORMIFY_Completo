import asyncio,copy,io
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI,APIRouter,HTTPException
from fastapi.testclient import TestClient
from services import pedagogical_review as review
from services.didactic_structuring import extract,public_source,build_structure,build_storyboard,validate
from test_agent_remaining_cost import FX

def draft():
    from docx import Document
    doc=Document();doc.add_heading('Ementa do curso',0);doc.add_paragraph('Orientação ao instrutor.')
    doc.add_heading('Unidade 1 BU Business Unit',1);doc.add_paragraph('Carga sugerida: 30 minutos')
    doc.add_heading('Conteúdos e funcionalidades',2)
    doc.add_paragraph('Consultar indicadores e localizar unidades por código e nome.')
    doc.add_paragraph('Distinguir classificação da unidade de negócio e vínculo de colaboradores.')
    doc.add_heading('Unidade 2 Requisitos',1);doc.add_paragraph('Organizar requisitos para planejar o ensino.')
    stream=io.BytesIO();doc.save(stream)
    source=public_source(extract('Ementa.docx',stream.getvalue()))
    config={'contentMode':'didactic_structuring','enabledResources':{'quiz':True,'interactive_assessment':True,'scenario':True}}
    structure=build_structure([source],config)
    return {'id':'d','userId':'u','step':'structured','config':config,'structure':structure,'storyboard':None,'didacticSources':[source],'documentExtraction':{'assetProjectId':'original'}}

def grouped():
    s=draft();s['structure']=review.grouping_preview(s);return s

def lesson(s):
    m=next(m for m in s['structure']['modules'] if m['title'].startswith('Unidade 1'))
    _,blocks=review.source_input(s,m['id'])
    p=' '.join(['Explicação conectada aos conceitos fornecidos, distinguindo a classificação e os vínculos sem acrescentar regras operacionais.']*3)
    return m,{'title':'Consultar uma unidade de negócio','sourceRefs':[b['id'] for b in blocks],
        'explanation':[p,p],'example':' '.join(['Uma equipe fictícia compara duas unidades para identificar a classificação adequada ao trabalho, sem supor vínculos automáticos.']*2),
        'practice':'Compare dois cadastros fictícios e descreva por escrito qual critério da fonte permite distinguir a classificação do vínculo de colaboradores.',
        'checkpoints':['Distinguir classificação e vínculo.','Não inventar regras ausentes.'],'limitations':['A fonte não descreve permissões operacionais.']}

def test_grouping_preserves_source_order_keeps_child_heading_and_separates_formats():
    s=draft();before=copy.deepcopy(s);p=review.grouping_preview(s)
    assert s==before and len(p['modules'])==3
    assert p['modules'][0]['pedagogyRole']=='orientation'
    assert not any(x.get('derivedActivity') for x in p['modules'][0]['slides'])
    bu=p['modules'][1];assert bu['title']=='Unidade 1 BU Business Unit'
    assert len([x for x in bu['slides'] if x.get('didacticSourceBlocks')])==1
    assert 'Conteúdos e funcionalidades' in bu['slides'][0]['sourceExcerpt']
    quiz=next(x for x in bu['slides'] if x.get('derivedActivity')=='quiz')
    assessment=next(x for x in bu['slides'] if x.get('derivedActivity')=='image_assessment')
    assert quiz['assessmentRequest']['presentation']=='traditional'
    assert quiz['assessmentRequest']['images'] is False and assessment['assessmentRequest']['images'] is True
    assert [r for m in p['modules'] for x in m['slides'] for r in x.get('didacticSourceBlocks',[])]==[b['id'] for b in s['didacticSources'][0]['blocks']]

def test_density_is_not_learner_score_and_only_enforces_explicit_new_policy():
    s=grouped();before=copy.deepcopy(s);r=review.report(s)
    assert r['needsTeaching']==2 and not r['modules'][0]['needsTeaching'] and s==before
    review.require_ready(s)
    s['pedagogyPolicyVersion']=1
    with pytest.raises(ValueError,match='antes de gastar'):review.require_ready(s)

@pytest.mark.parametrize('bad',['omit','duplicate','reorder','unknown','invalid','thin'])
def test_incomplete_or_invented_references_never_apply(bad):
    s=grouped();m,row=lesson(s);before=copy.deepcopy(s)
    if bad=='omit':row['sourceRefs'].pop()
    if bad=='duplicate':row['sourceRefs']+=row['sourceRefs'][:1]
    if bad=='reorder':row['sourceRefs'].reverse()
    if bad=='unknown':row['sourceRefs']+=['foreign']
    if bad=='invalid':row='invalid'
    if bad=='thin':row['explanation']=['Uma frase.']
    with pytest.raises(ValueError):review.apply_teaching(s,m['id'],[row])
    assert s==before

def test_teaching_preserves_activities_originals_and_escapes_generated_markup():
    s=grouped();m,row=lesson(s);row['title']='<script>alert(1)</script> Exemplo proposto'
    p=review.apply_teaching(s,m['id'],[row]);target=next(x for x in p['modules'] if x['id']==m['id'])
    assert target['slides'][1:]==m['slides'][1:]
    board=build_storyboard(p,s['didacticSources'],'original')
    validate({**s,'structure':p,'storyboard':board})
    body=next(x for x in board['slides'] if x.get('pedagogyTeaching'))['elements'][0]['content']
    assert '&lt;script&gt;' in body and '<script>' not in body
    assert 'Consultar conteúdo original integral' in body and 'Conteúdos e funcionalidades' in body
    assert review.report({**s,'structure':p})['needsTeaching']==1

def test_quote_requires_verified_tariff_and_never_calls_provider(monkeypatch):
    from services.pedagogy_drafting import quote
    s=grouped();m,_=lesson(s)
    assert not quote(s,m['id'],FX,environ={})['complete']
    q=quote(s,m['id'],FX,environ={'OPENAI_API_KEY':'NEVER_SEND'})
    assert q['complete'] and q['unitUsd']==.07 and q['estimatedBrl']>0
    assert q['id']==quote(s,m['id'],{**FX,'cacheHit':True},environ={'OPENAI_API_KEY':'NEVER_SEND'})['id']
    assert not quote(s,m['id'],{'available':False},environ={'OPENAI_API_KEY':'NEVER_SEND'})['complete']

@pytest.fixture
def client(monkeypatch):
    from routes import pedagogy
    from routes.auth import require_agent_access
    s=grouped();s['step']='structured';runs={};writes=[]
    async def find(query,*args):
        row=runs.get(query.get('_id'))
        return copy.deepcopy(row) if row and all(row.get(k)==v for k,v in query.items()) else None
    async def update(query,changes,upsert=False):
        ident=query['_id'];created=ident not in runs
        if created and upsert:runs[ident]=copy.deepcopy(changes['$setOnInsert']);writes.append('reserve')
        if ident in runs and all(runs[ident].get(k)==v for k,v in query.items()):runs[ident].update(changes.get('$set',{}))
        return SimpleNamespace(upserted_id=ident if created and upsert else None,matched_count=1)
    change=AsyncMock(return_value=SimpleNamespace(matched_count=1))
    monkeypatch.setattr(pedagogy,'owned',AsyncMock(return_value=s))
    monkeypatch.setattr(pedagogy,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=change),agent_pedagogy_runs=SimpleNamespace(find_one=find,update_one=update)))
    monkeypatch.setenv('OPENAI_API_KEY','TEST_NEVER_SEND')
    monkeypatch.setattr('services.film_exchange.usd_brl_reference',AsyncMock(return_value=FX))
    app=FastAPI();router=APIRouter();pedagogy.register(router);app.include_router(router)
    app.dependency_overrides[require_agent_access]=lambda:{'user_id':'u'}
    return TestClient(app),s,change,runs,writes

def test_read_only_preview_confirmation_and_protected_course(client):
    c,s,change,_,_=client;before=copy.deepcopy(s)
    assert c.get('/agent/sessions/d/pedagogy-review').status_code==200
    p=c.post('/agent/sessions/d/pedagogy-grouping',json={}).json()
    assert not p['applied'] and s==before;change.assert_not_awaited()
    assert c.post('/agent/sessions/d/pedagogy-grouping',json={'confirm':True,'previewId':'stale'}).status_code==409
    result=c.post('/agent/sessions/d/pedagogy-grouping',json={'confirm':True,'previewId':p['previewId']})
    assert result.status_code==200 and result.json()['applied']
    assert change.call_args.args[0]['didacticSources']==s['didacticSources']
    change.reset_mock();s['projectId']='saved-course'
    assert c.post('/agent/sessions/d/pedagogy-grouping',json={}).status_code==409
    change.assert_not_awaited()

def test_one_explicit_proposal_reserves_before_call_reopen_does_not_repeat_and_apply_is_separate(client,monkeypatch):
    c,s,change,runs,writes=client;m,row=lesson(s);before=copy.deepcopy(s)
    async def answer(_):writes.append('provider');return {'lessons':[row]}
    provider=AsyncMock(side_effect=answer);monkeypatch.setattr('services.pedagogy_drafting.ask',provider)
    url='/agent/sessions/d/pedagogy-draft-'
    q=c.post(url+'quote',json={'moduleId':m['id']}).json()['quote']
    provider.assert_not_awaited();change.assert_not_awaited()
    payload={'moduleId':m['id'],'quoteId':q['id'],'ceilingBrl':q['estimatedBrl']}
    assert c.post(url+'propose',json=payload).status_code==409
    response=c.post(url+'propose',json={**payload,'confirm':True});ident=response.json()['runId']
    assert writes==['reserve','provider'] and runs[ident]['status']=='completed' and s==before
    assert c.post(url+'propose',json={**payload,'confirm':True}).json()['runId']==ident
    assert provider.await_count==1;change.assert_not_awaited()
    assert c.post(url+'apply',json={'runId':ident}).status_code==409
    assert c.post(url+'apply',json={'runId':ident,'confirm':True}).status_code==200
    assert change.call_args.args[1]['$set']['storyboard'] is None and s==before
    change.reset_mock();s['config']['title']='New revision'
    assert c.post(url+'apply',json={'runId':ident,'confirm':True}).status_code==409
    change.assert_not_awaited()

def test_failed_provider_is_not_retried_and_ownership_is_required(client,monkeypatch):
    c,s,change,runs,_=client;m,_=lesson(s);provider=AsyncMock(side_effect=TimeoutError())
    monkeypatch.setattr('services.pedagogy_drafting.ask',provider)
    url='/agent/sessions/d/pedagogy-draft-';q=c.post(url+'quote',json={'moduleId':m['id']}).json()['quote']
    data={'confirm':True,'moduleId':m['id'],'quoteId':q['id'],'ceilingBrl':q['estimatedBrl']}
    ident=c.post(url+'propose',json=data).json()['runId']
    assert runs[ident]['status']=='failed'
    c.post(url+'propose',json=data);assert provider.await_count==1;change.assert_not_awaited()
    monkeypatch.setattr('routes.pedagogy.owned',AsyncMock(side_effect=HTTPException(403,'Denied')))
    assert c.get('/agent/sessions/d/pedagogy-review').status_code==403
    assert c.get(url+'status/'+ident).status_code==403

def test_written_recovery_preserves_failed_run_uses_no_provider_and_requires_separate_apply(client,monkeypatch):
    c,s,change,runs,_=client;m,row=lesson(s);before=copy.deepcopy(s)
    provider=AsyncMock(side_effect=AssertionError('No provider in written recovery'))
    monkeypatch.setattr('services.pedagogy_drafting.ask',provider)
    runs['failed-paid']={'_id':'failed-paid','id':'failed-paid','status':'failed','reservedUsd':.07,'error':'old immutable error'}
    old=copy.deepcopy(runs['failed-paid']);url='/agent/sessions/d/pedagogy-draft-'
    payload={'moduleId':m['id'],'revision':review.fingerprint(s),'lessons':[row]}
    assert c.post(url+'import',json=payload).status_code==409
    result=c.post(url+'import',json={**payload,'confirm':True})
    assert result.status_code==200 and result.json()['aiCalls']==0 and result.json()['costBrl']==0
    ident=result.json()['run']['id'];assert ident.startswith('written_') and runs[ident]['status']=='completed'
    assert c.post(url+'import',json={**payload,'confirm':True}).json()['run']['id']==ident
    assert runs['failed-paid']==old and s==before;provider.assert_not_awaited();change.assert_not_awaited()
    assert c.post(url+'apply',json={'runId':ident}).status_code==409
    assert c.post(url+'apply',json={'runId':ident,'confirm':True}).status_code==200
    assert change.call_args.args[1]['$set']['storyboard'] is None

@pytest.mark.parametrize('bad',['stale','omit','invalid','protected','thin'])
def test_written_import_blocks_unsafe_proposals_without_writes(client,bad):
    c,s,change,runs,_=client;m,row=lesson(s)
    data={'confirm':True,'moduleId':m['id'],'revision':review.fingerprint(s),'lessons':[row]}
    if bad=='stale':data['revision']='stale'
    if bad=='omit':row['sourceRefs'].pop()
    if bad=='invalid':row['sourceRefs'].append('foreign')
    if bad=='protected':s['projectId']='existing'
    if bad=='thin':row['explanation']=['Frase solta.']
    assert c.post('/agent/sessions/d/pedagogy-draft-import',json=data).status_code in (409,422)
    assert not runs;change.assert_not_awaited()

def test_below_quote_never_reserves_or_sends_and_tutor_describes_written_recovery(client,monkeypatch):
    c,s,change,runs,writes=client;m,_=lesson(s)
    provider=AsyncMock();monkeypatch.setattr('services.pedagogy_drafting.ask',provider)
    q=c.post('/agent/sessions/d/pedagogy-draft-quote',json={'moduleId':m['id']}).json()['quote']
    response=c.post('/agent/sessions/d/pedagogy-draft-propose',json={'confirm':True,'moduleId':m['id'],'quoteId':q['id'],'ceilingBrl':0})
    assert response.status_code==409 and not runs and not writes
    provider.assert_not_awaited();change.assert_not_awaited()
    from services.creator_guide import GUIDE
    topic=next(t for t in GUIDE if t['id']=='pedagogy-written-recovery')
    content=' '.join(topic['steps'])
    for term in ('antes da reserva','sourceRefs','não reseta','inclusão final'):
        assert term in content

def test_traditional_renderer_is_real_quiz_with_bank_and_no_image_column():
    from services.agent_assessments import apply_media_assessments
    source={'id':'s','type':'quiz','title':'Quiz tradicional','derivedActivity':'quiz','sourceExcerpt':'Conceitos ensinados.',
            'assessmentRequest':{'presentation':'traditional','questionCount':3,'images':False}}
    answer={'title':'Quiz','instructions':'Escolha','questions':[{'title':'Questão','prompt':'Qual opção?','options':['Primeira','Segunda'],'correct':0,'explanation':'Critério da fonte.'} for _ in range(3)]}
    ask=AsyncMock(return_value=answer);bank=[]
    result=asyncio.run(apply_media_assessments([{'id':'s','elements':[]}],[source],{},ask,traditional_questions=bank))
    element=result[0]['elements'][0]
    assert element['type']=='quiz' and element['quizConfig']['fontSize']==24
    assert len(bank)==3 and element['quizConfig']['questionIds']==[q['id'] for q in bank]
    assert all(q['alternatives'][0]['isCorrect'] and q['points']==1 for q in bank)
    assert 'assessmentConfig' not in element and 'htmlContent' not in element
    assert ask.await_count==1
    ask.reset_mock()
    with pytest.raises(ValueError,match='antes de qualquer chamada'):asyncio.run(apply_media_assessments([{}],[source],{},ask))
    ask.assert_not_awaited()

def test_disabled_assessment_images_are_not_counted_as_missing_or_generated(monkeypatch):
    from services.guided_path import populate_assessments
    from services.agent_assessments import generate_assessment,render_assessment
    source={'id':'assessment','title':'Avaliação','assessmentRequest':{'questionCount':1,'images':False}}
    answer={'title':'Avaliação','instructions':'Escolha','questions':[{'title':'Questão','prompt':'Qual opção?','options':['Uma','Outra'],'correct':0,'explanation':'Critério.'}]}
    spec=asyncio.run(generate_assessment(source,'Fonte',AsyncMock(return_value=answer)))
    course={'slides':[{'elements':[render_assessment(spec)]}]}
    database=SimpleNamespace(assessment_questions=SimpleNamespace(find_one=AsyncMock(return_value=None),update_one=AsyncMock()))
    image=AsyncMock();monkeypatch.setattr('services.assessment_images.create_support_image',image)
    assert asyncio.run(populate_assessments(course,{'id':'p'},database,'.'))=={'total':0,'ready':0,'failed':0,'disabled':1,'questionsTotal':1}
    image.assert_not_awaited()

def test_tutor_keeps_three_formats_and_explicit_approvals():
    from services.creator_guide import topics_for
    topic=next(t for t in topics_for({'role':'super_admin'}) if t['id']=='agent-pedagogical-density')
    content=' '.join(topic['steps'])
    for term in ['Quiz tradicional','Avaliação com Imagens','Cenário','confirmação','sem IA','custo separado','não percentual de assimilação']:
        assert term in content

def test_legacy_pilot_selection_hash_is_unchanged_and_new_policy_is_bound():
    from services.agent_pilot import source_revision
    s=draft()
    previous=review.digest({k:s.get(k) for k in ('id','userId','companyId','contentText','fileName','config','structure','storyboard','mediaConfig','didacticSources','documentExtraction','updatedAt','step','projectId')})
    assert source_revision(s)==previous
    s['pedagogyPolicyVersion']=1
    assert source_revision(s)!=previous

@pytest.mark.asyncio
async def test_configure_retains_confirmed_composition_without_enabling_on_legacy_draft(monkeypatch):
    from routes import agent
    s=draft();change=AsyncMock()
    monkeypatch.setattr(agent,'_owned_diagnostic_session',AsyncMock(return_value=s))
    monkeypatch.setattr(agent,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=change)))
    data=agent.AgentConfigUpdate(contentMode='didactic_structuring')
    result=await agent.agent_configure('d',data,{'user_id':'u','role':'super_admin'})
    assert not result['config'].get('pedagogyComposition')
    s['config']['pedagogyComposition']=True
    result=await agent.agent_configure('d',data,{'user_id':'u','role':'super_admin'})
    assert result['config']['pedagogyComposition'] is True

@pytest.mark.asyncio
async def test_traditional_quiz_compiles_and_exports_separately_without_live_providers(monkeypatch,tmp_path):
    import json,zipfile
    from pathlib import Path
    from services import ai_agent,agent_assessments
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from models import Project
    source={'id':'quiz','type':'quiz','title':'Quiz tradicional','moduleName':'Unidade BU','derivedActivity':'quiz',
        'sourceExcerpt':'Conceitos ensinados na fonte.','assessmentRequest':{'presentation':'traditional','questionCount':3,'images':False},'quizQuestions':[]}
    answer={'title':'Quiz','instructions':'Escolha','questions':[{'title':'Questão','prompt':'Qual conceito da fonte?','options':['Classificação','Outro'],'correct':0,'explanation':'Classificação da fonte.'} for _ in range(3)]}
    spec=await agent_assessments.generate_assessment(source,'Fonte',AsyncMock(return_value=answer))
    generate=AsyncMock(return_value=spec);monkeypatch.setattr(agent_assessments,'generate_assessment',generate)
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:pytest.fail('No live providers in export test'))
    course=await ai_agent.generate_course_from_storyboard('test',{'slides':[source]}, {'title':'BU','narrationEnabled':False},project_id='p',media_config={'0':{'type':'none'}})
    bank=course['quizQuestions'];assert len(bank)==3 and generate.await_count==1
    quiz=next(e for s in course['slides'] for e in s['elements'] if e['type']=='quiz')
    assert quiz['quizConfig']['questionIds']==[q['id'] for q in bank]
    assert not any(e.get('assessmentConfig') for s in course['slides'] for e in s['elements'])
    project=Project(id='p',name='BU',course=course,enableVlibras=False);before=project.model_dump()
    assets=tmp_path/'storage/p/assets';assets.mkdir(parents=True)
    html=tmp_path/'quiz.html'
    await generate_standalone_html(before,str(assets),questions=bank,output_path=str(html))
    raw=html.read_text(encoding='utf-8');data=json.JSONDecoder().raw_decode(raw.split('var courseData = ',1)[1])[0]
    assert any(e['type']=='quiz' and e['quizConfig']['fontSize']==24 for s in data['slides'] for e in s['elements'])
    package=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'),questions=bank)
    with zipfile.ZipFile(package) as archive:
        names=archive.namelist();assert any(n.endswith('imsmanifest.xml') for n in names)
        payload=json.loads(archive.read(next(n for n in names if n.endswith('course.json'))))
        assert any(e['type']=='quiz' and e['quizConfig']['fontSize']==24 for s in payload['slides'] for e in s['elements'])
    assert project.model_dump()==before
