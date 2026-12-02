import copy
import io
import uuid
import zipfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import AsyncMock,Mock,MagicMock
import pytest
from fastapi import BackgroundTasks,HTTPException
from services.ppt_assessment_source import extract
from services.ppt_assessment_apply import build
from routes import ppt_assessments as route

def user():return {'user_id':'owner','role':'super_admin','companyId':'company'}
def project():return {'id':'project','source':'ppt','companyId':'company','updatedAt':'original',
    'course':{'metadata':{'title':'Original'},'slides':[{'id':'s1','width':1280,'height':800,'elements':[
    {'id':'original','type':'html','htmlContent':'<a href="https://example.com">Original</a>','source':'slidekiln'}],
    'notes':'Notas preservadas','audio':[{'src':'original.mp4'}]}]}}
def source():return {'pages':[{'number':1,'text':'Questão 1: Qual a conduta?\nA) Ajudar a equipe\nB) Ignorar a equipe\nGabarito: A','notes':'','imageUrl':'/api/projects/project/assets/a.png'}],'warnings':[]}
def row(kind='quiz'):
    return {'id':uuid.uuid4().hex,'format':kind,'sourcePage':1,'prompt':'Qual a conduta?',
        'options':['Ajudar','Ignorar'],'correctIndex':0,'explanation':'A colaboração melhora a entrega.',
        'context':'A equipe enfrenta um prazo curto. Você decide como colaborar.',
        'consequences':['A equipe compartilha tarefas e consegue avançar.','Sem apoio, o atraso e a sobrecarga aumentam.'],
        'difficulty':2,'imageUrl':'/api/projects/project/assets/a.png','imageAlt':'Equipe colaborando'}
def draft():
    return {'id':str(uuid.uuid4()),'projectId':'project','ownerId':'owner','state':'review','revision':1,
        'formats':['quiz','interactive_assessment','scenario'],'sourcePages':source()['pages'],
        'options':{'adaptiveMode':True},'sourceFingerprint':route.fingerprint(project()),'updatedAt':route.now(),
        'rows':[row('quiz'),row('interactive_assessment'),row('scenario')]}

class Collection:
    def __init__(self,record=None):self.record=copy.deepcopy(record);self.writes=[]
    async def find_one(self,query,*args):
        if self.record is None:return None
        if any(k in self.record and self.record[k]!=v for k,v in query.items() if not isinstance(v,dict)):return None
        return copy.deepcopy(self.record)
    async def insert_one(self,value):self.record=copy.deepcopy(value);self.writes.append(('insert',copy.deepcopy(value)))
    async def update_one(self,query,update,**kwargs):
        for key,value in query.items():
            current=self.record.get('course',{}).get('slides') if key=='course.slides' else (self.record or {}).get(key)
            if isinstance(value,dict) and '$ne' in value and value['$ne'] in (current or []):return Mock(modified_count=0)
            if not isinstance(value,dict) and self.record is not None and current!=value:return Mock(modified_count=0)
        self.writes.append((copy.deepcopy(query),copy.deepcopy(update)))
        if self.record is None:self.record={**query,**copy.deepcopy(update.get('$setOnInsert',{}))}
        for key,value in update.get('$set',{}).items():
            if key=='course.updatedAt':self.record['course']['updatedAt']=value
            else:self.record[key]=copy.deepcopy(value)
        for key,value in update.get('$inc',{}).items():self.record[key]=self.record.get(key,0)+value
        for key,value in update.get('$push',{}).items():
            assert key=='course.slides';self.record['course']['slides'].extend(copy.deepcopy(value['$each']))
        for key,value in update.get('$addToSet',{}).items():
            if value not in self.record.setdefault(key,[]):self.record[key].append(value)
        return Mock(modified_count=1)

def setup(monkeypatch,item=None):
    database=MagicMock()
    for key,value in [('projects',project()),('ppt_assessment_sources',source()),('ppt_assessment_drafts',item),
                      ('questions',None),('assessment_questions',None),('scenarios',None)]:
        setattr(database,key,Collection(value))
    database.__getitem__.side_effect=lambda name:getattr(database,name)
    monkeypatch.setattr(route.deps,'db',database)
    monkeypatch.setattr(route,'load_authorized_project',AsyncMock(side_effect=lambda *_a:database.projects.find_one({'id':'project'})))
    # AsyncMock does not await a coroutine returned by side_effect.
    async def load(*_a):return await database.projects.find_one({'id':'project'})
    monkeypatch.setattr(route,'load_authorized_project',load)
    return database

def test_extract_authored_order_notes_questions_and_image_without_changing_ppt(tmp_path):
    from PIL import Image
    image=io.BytesIO();Image.new('RGB',(40,20),'red').save(image,'PNG')
    payload=io.BytesIO()
    with zipfile.ZipFile(payload,'w') as z:
        z.writestr('ppt/presentation.xml','<p:presentation xmlns:p="p" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst><p:sldId r:id="second"/><p:sldId r:id="first"/></p:sldIdLst></p:presentation>')
        z.writestr('ppt/_rels/presentation.xml.rels','<Relationships><Relationship Id="first" Target="slides/slide1.xml"/><Relationship Id="second" Target="slides/slide2.xml"/></Relationships>')
        for n in (1,2):z.writestr(f'ppt/slides/slide{n}.xml',f'<p:sld xmlns:p="p" xmlns:a="a" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><a:p><a:t>Texto {n}</a:t></a:p><a:blip r:embed="pic"/></p:sld>')
        z.writestr('ppt/slides/_rels/slide2.xml.rels','<Relationships><Relationship Id="pic" Target="../media/a.png"/><Relationship Id="note" Target="../notesSlides/notesSlide2.xml"/></Relationships>')
        z.writestr('ppt/notesSlides/notesSlide2.xml','<p:notes xmlns:p="p" xmlns:a="a"><a:p><a:t>Nota de apoio</a:t></a:p></p:notes>')
        z.writestr('ppt/media/a.png',image.getvalue())
    raw=payload.getvalue();result=extract(raw,'p',tmp_path)
    assert [p['text'] for p in result['pages']]==['Texto 2','Texto 1']
    assert result['pages'][0]['notes']=='Nota de apoio'
    assert result['pages'][0]['imageUrl'].startswith('/api/projects/p/assets/ppt_context_')
    assert payload.getvalue()==raw

def test_extract_never_invents_missing_answer_and_respects_counts():
    rows=route.extracted(source()['pages'],['quiz'])
    assert len(rows)==1 and rows[0]['correctIndex']==0
    pages=copy.deepcopy(source()['pages']);pages[0]['text']=pages[0]['text'].replace('Gabarito: A','')
    rows=route.extracted(pages,['quiz']);assert rows[0]['correctIndex'] is None
    with pytest.raises(ValueError,match='gabarito'):route.normalize_rows(rows,draft(),True)

@pytest.mark.parametrize('change',[{'sourcePage':999},{'imageUrl':'https://external.invalid/a.png'},
    {'imageUrl':'/api/projects/other/assets/a.png'},{'correctIndex':100},{'format':'arbitrary_html'}])
def test_draft_validation_refuses_foreign_sources_and_answers(change):
    with pytest.raises(ValueError):route.normalize_rows([{**row(),**change}],draft(),True)

def test_build_native_illustrated_and_branching_scenario_preserves_original_and_geometry():
    original=project();before=copy.deepcopy(original);d=draft()
    slides,questions,assessments,scenarios=build(d['rows'],d,original)
    assert original==before and len(slides)==3
    assert [s['elements'][0]['type'] for s in slides]==['quiz','html','scenario']
    assert all(s['width']==1280 and s['height']==800 for s in slides)
    assert slides[0]['elements'][0]['quizConfig']['adaptiveMode']
    assert assessments[0]['media']['url']==source()['pages'][0]['imageUrl']
    assert len(scenarios[0]['nodes'])==3 and scenarios[0]['start_node_id']=='node_1'
    assert {c['next_node_id'] for c in scenarios[0]['nodes'][0]['choices']}=={'ending_0','ending_1'}
    again=build(d['rows'],d,original)
    assert [s['id'] for s in again[0]]==[s['id'] for s in slides]
    assert questions[0]['id']==again[1][0]['id']

@pytest.mark.asyncio
async def test_local_extraction_quote_never_uses_fx_or_ai_and_never_modifies_course(monkeypatch):
    database=setup(monkeypatch)
    fx=AsyncMock(side_effect=AssertionError('no currency/API call for local extraction'))
    monkeypatch.setattr(route,'usd_brl_reference',fx)
    result=await route.quote('project',route.Options(mode='extract',quizCount=1,imageCount=0,scenarioCount=0,pages=[1]),user())
    assert result['state']=='review' and result['budget']['maxBrl']==0 and len(result['rows'])==1
    assert not database.projects.writes and not database.questions.writes
    fx.assert_not_awaited()

@pytest.mark.asyncio
async def test_ai_quote_does_not_generate_and_approval_claims_once(monkeypatch):
    database=setup(monkeypatch);monkeypatch.setenv('OPENAI_API_KEY','test-not-real')
    monkeypatch.setattr(route,'usd_brl_reference',AsyncMock(return_value={'available':True,'rate':5.5,'asOfDate':'2026-12-02'}))
    result=await route.quote('project',route.Options(mode='generate',quizCount=1,imageCount=0,scenarioCount=0,pages=[1]),user())
    assert result['state']=='awaiting_approval' and result['budget']['maxBrl']>0
    background=BackgroundTasks()
    with pytest.raises(HTTPException):await route.approve('project',result['id'],route.Approval(),background,user())
    assert not background.tasks
    approval=route.Approval(approveCost=True,confirmRights=True,maxBrl=result['budget']['maxBrl'])
    await route.approve('project',result['id'],approval,background,user())
    await route.approve('project',result['id'],approval,background,user())
    assert len(background.tasks)==1 and not database.projects.writes

@pytest.mark.asyncio
async def test_apply_only_pushes_at_end_and_is_idempotent(monkeypatch):
    d=draft();database=setup(monkeypatch,d);before=copy.deepcopy(database.projects.record)
    result=await route.apply('project',d['id'],route.Apply(revision=1,confirmReview=True),user())
    assert result['addedSlides']==3
    saved=database.projects.record
    assert saved['course']['slides'][:1]==before['course']['slides']
    assert len(saved['course']['slides'])==4
    assert database.projects.writes[0][1]['$push']['course.slides']['$each']
    count=len(database.questions.writes)
    result=await route.apply('project',d['id'],route.Apply(revision=1,confirmReview=True),user())
    assert result['applied'] and len(saved['course']['slides'])==4 and len(database.questions.writes)==count

@pytest.mark.asyncio
async def test_unreviewed_or_stale_preview_never_changes_course(monkeypatch):
    d=draft();database=setup(monkeypatch,d)
    with pytest.raises(HTTPException):await route.apply('project',d['id'],route.Apply(revision=1),user())
    database.projects.record['course']['slides'][0]['notes']='User edit'
    with pytest.raises(HTTPException):await route.apply('project',d['id'],route.Apply(revision=1,confirmReview=True),user())
    assert not database.projects.writes and not database.questions.writes

@pytest.mark.asyncio
async def test_authorization_is_checked_before_draft_or_source_access(monkeypatch):
    database=setup(monkeypatch)
    async def denied(*_a):raise HTTPException(404,'Not found')
    monkeypatch.setattr(route,'load_authorized_project',denied)
    with pytest.raises(HTTPException):await route.quote('project',route.Options(pages=[1]),user())
    assert not database.ppt_assessment_drafts.writes

def test_old_generating_draft_is_reported_without_retry_or_source_secrets():
    d=draft();d.update(state='generating',updatedAt=(datetime.now(timezone.utc)-timedelta(minutes=11)).isoformat())
    result=route.public(d)
    assert result['state']=='attention' and 'automaticamente' in result['message']
    assert 'ownerId' not in result and 'sourceFingerprint' not in result

@pytest.mark.asyncio
async def test_paid_worker_uses_approved_model_once_and_never_applies(monkeypatch):
    import openai
    d=draft();d.update(state='generating',formats=['quiz'],budget={'pricing':{'model':route.MODEL},'outputTokenCeiling':6000})
    database=setup(monkeypatch,d);monkeypatch.setenv('OPENAI_API_KEY','test-not-real')
    response=Mock(choices=[Mock(message=Mock(content=__import__('json').dumps({'questions':[
        {'prompt':'Qual a conduta?','options':['Ajudar','Ignorar'],'correctIndex':0,'sourcePage':1,'difficulty':1}]})))],usage=None)
    send=AsyncMock(return_value=response)
    client=MagicMock();client.chat.completions.create=send
    client.__aenter__=AsyncMock(return_value=client);client.__aexit__=AsyncMock(return_value=None)
    factory=Mock(return_value=client);monkeypatch.setattr(openai,'AsyncOpenAI',factory)
    await route.generate(d['id']);await route.generate(d['id'])
    send.assert_awaited_once();assert factory.call_args.kwargs['max_retries']==0
    assert send.call_args.kwargs['model']==route.MODEL and send.call_args.kwargs['max_tokens']==6000
    assert database.ppt_assessment_drafts.record['state']=='review'
    assert not database.projects.writes and not database.questions.writes

@pytest.mark.asyncio
async def test_failed_paid_worker_does_not_retry(monkeypatch):
    import openai
    d=draft();d.update(state='generating',budget={'pricing':{'model':route.MODEL},'outputTokenCeiling':6000})
    database=setup(monkeypatch,d);monkeypatch.setenv('OPENAI_API_KEY','test-not-real')
    send=AsyncMock(side_effect=TimeoutError('unknown provider outcome'))
    client=MagicMock();client.chat.completions.create=send
    client.__aenter__=AsyncMock(return_value=client);client.__aexit__=AsyncMock(return_value=None)
    monkeypatch.setattr(openai,'AsyncOpenAI',Mock(return_value=client))
    await route.generate(d['id']);await route.generate(d['id'])
    send.assert_awaited_once();assert database.ppt_assessment_drafts.record['state']=='attention'
    assert not database.projects.writes

@pytest.mark.asyncio
async def test_preview_player_build_does_not_persist_questions_or_course(monkeypatch):
    d=draft();database=setup(monkeypatch,d)
    result=await route.preview('project',d['id'],user())
    assert len(result['slides'])==3 and len(result['questions'])==1
    for collection in ('projects','questions','assessment_questions','scenarios'):
        assert not getattr(database,collection).writes

@pytest.mark.asyncio
async def test_final_assessments_export_to_html_scorm_and_single_page_without_source_changes(tmp_path,monkeypatch):
    import json
    from PIL import Image
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from services.single_page_exporter import generate_single_page_html
    monkeypatch.delenv('MONGO_URL',raising=False)
    p=project();p['name']='PPT preservado';p['updatedAt']=route.now();p['course']['slides'][0]['audio']=[]
    assets=tmp_path/'project'/'assets';assets.mkdir(parents=True)
    Image.new('RGB',(40,30),'blue').save(assets/'a.png')
    d=draft();slides,questions,_,_=build(d['rows'],d,p)
    p['course']['slides'].extend(slides);before=copy.deepcopy(p)
    output=tmp_path/'course.html'
    await generate_standalone_html(p,str(assets),questions=questions,output_path=str(output))
    raw=output.read_text(encoding='utf-8')
    course=json.JSONDecoder().raw_decode(raw.split('var courseData = ',1)[1])[0]
    assert len(course['slides'])==4 and course['questions'][0]['id']==questions[0]['id']
    for scorm in (False,True):
        path=tmp_path/('single-scorm.html' if scorm else 'single.html')
        generate_single_page_html(p,str(assets),questions=questions,scorm_mode=scorm,output_path=path)
        document=path.read_text(encoding='utf-8')
        assert '__SCORMIFY_' not in document and 'example.com' in document
        assert 'data:image/png;base64,' in document
    package=export_scorm_package(Project.model_validate(p),str(tmp_path),str(tmp_path/'output'),questions=questions)
    with zipfile.ZipFile(package) as archive:
        course=json.loads(archive.read('course.json'))
        assert len(course['slides'])==4 and len(course['questions'])==1
        assert course['slides'][0]['notes']=='Notas preservadas'
        assert 'imsmanifest.xml' in archive.namelist()
        assert course['slides'][3]['elements'][0]['scenarioData']['nodes'][0]['choices'][0]['next_node_id']=='ending_0'
    assert p==before
