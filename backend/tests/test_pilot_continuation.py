import asyncio,base64,copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter,FastAPI,HTTPException
from fastapi.testclient import TestClient
from services import pilot_continuation as service
from services.didactic_structuring import build_structure
from test_pedagogical_review import draft,lesson
from test_agent_remaining_cost import FX,RATES
ENV={'OPENAI_API_KEY':'TEST_NEVER_SEND','OPENAI_TEXT_MODEL':'gpt-4o'}

def fixture():
    source=draft();source.update(id='source',companyId='c')
    blocks=source['didacticSources'][0]['blocks']
    h=copy.deepcopy(blocks[-2]);h.update(id='unit-three-heading',text='Unidade 3 LNT',html='<h2>Unidade 3 LNT</h2>')
    b=copy.deepcopy(blocks[-1]);b.update(id='unit-three-text',text='Classificar necessidades e organizar o planejamento.',html='<p>Classificar necessidades e organizar o planejamento.</p>')
    blocks.extend([h,b]);source['structure']=build_structure(source['didacticSources'],source['config'])
    first=next(m for m in source['structure']['modules'] if m['title'].startswith('Unidade 1'))
    base={**copy.deepcopy(source),'id':'base','projectId':'target','structure':{'modules':[first]},'pilot':{'sourceSessionId':'source'}}
    target={'id':'target','name':'Piloto BU','agentSessionId':'base','userId':'u','companyId':'c','updatedAt':'v1',
        'course':{'metadata':{'custom':'untouched'},'slides':[{'id':'original','title':'Aprovado','order':0,'elements':[{'id':'old-element','type':'html','htmlContent':'<p>Original</p>','animations':[{'type':'entrance','effect':'fade'}]}]}]}}
    return target,base,source

def ready():
    target,base,source=fixture();rows=service.catalog(target,base,source)[1]
    child,_=service.prepare(target,base,source,[rows[1]['key']],FX,RATES,ENV)
    child.update(projectId='stage',step='generated')
    url='/api/projects/stage/assets/image.webp'
    stage={'id':'stage','agentSessionId':child['id'],'userId':'u','companyId':'c','status':'draft',
        'course':{'metadata':{},'slides':[{'id':'new-lesson','title':'Nova lição','didacticSourceBlocks':child['continuation']['sourceRefs'],
            'elements':[{'id':'new-image','type':'image','src':url}]},
            {'id':'new-quiz','title':'Quiz','elements':[{'id':'quiz-e','type':'quiz','quizConfig':{'questionIds':['question-new-bank']}}]},
            {'id':'new-assessment','title':'Avaliação','elements':[{'id':'assessment-e','type':'html','agentAssessment':{'imagesEnabled':True},
                'assessmentConfig':{'questions':[{'id':'illustrated-new-bank','prompt':'Pergunta preservada','points':2,'media':{'url':url,'kind':'image'}}]},
                'htmlContent':'<script type="application/json">{"id":"illustrated-new-bank","url":"'+url+'"}</script>'}]}]}}
    return target,base,source,child,stage,rows

class Collection:
    def __init__(self,rows=()):self.rows=copy.deepcopy(list(rows));self.writes=[];self.fail_cas=False
    def find(self,query,*args):
        matches=[copy.deepcopy(r) for r in self.rows if self.matches(r,query)]
        return SimpleNamespace(to_list=AsyncMock(return_value=matches))
    @staticmethod
    def matches(row,query):
        def get(key):
            value=row
            for k in key.split('.'):value=value.get(k) if isinstance(value,dict) else None
            return value
        return all(get(k)==v for k,v in query.items())
    async def find_one(self,query,*args):return next((copy.deepcopy(r) for r in self.rows if self.matches(r,query)),None)
    async def update_one(self,query,changes,upsert=False):
        self.writes.append((copy.deepcopy(query),copy.deepcopy(changes)))
        found=next((r for r in self.rows if self.matches(r,query)),None)
        if found is None and upsert:
            found={**copy.deepcopy(query),**copy.deepcopy(changes.get('$setOnInsert',{}))};self.rows.append(found)
            return SimpleNamespace(matched_count=0,upserted_id=found.get('_id','new'))
        if found is not None and not self.fail_cas:
            for key,value in changes.get('$set',{}).items():
                target=found;parts=key.split('.')
                for k in parts[:-1]:target=target.setdefault(k,{})
                target[parts[-1]]=copy.deepcopy(value)
            for k,v in changes.get('$push',{}).items():found.setdefault(k,[]).append(copy.deepcopy(v))
            return SimpleNamespace(matched_count=1,upserted_id=None)
        return SimpleNamespace(matched_count=0,upserted_id=None)

class DB(dict):
    def __getattr__(self,key):return self[key]

def database(target,stage,source,base,child):
    return DB(projects=Collection([target,stage]),agent_sessions=Collection([source,base,child]),
        project_assets=Collection([{'project_id':'stage','filename':'image.webp','data':base64.b64encode(b'exact original bytes').decode(),'content_type':'image/webp'}]),
        questions=Collection([{'id':'question-new-bank','projectId':'stage','type':'multiple_choice','text':'Texto do Quiz','alternatives':[{'id':'op_0','text':'Correta','isCorrect':True}]}]),
        assessment_questions=Collection([{'id':'illustrated-new-bank','projectId':'stage','companyId':'c','prompt':'Pergunta preservada','points':2,'media':{'url':'/api/projects/stage/assets/image.webp','kind':'image'}}]),
        pilot_continuation_backups=Collection())

def test_curriculum_view_and_nonconsecutive_track_preserve_source_and_target():
    target,base,source=fixture();before=copy.deepcopy([target,base,source])
    _,rows,remaining,done=service.catalog(target,base,source)
    assert done==[1] and [r['unit'] for r in remaining]==[2,3]
    child,view=service.prepare(target,base,source,[rows[2]['key'],rows[0]['key']],FX,RATES,ENV,'track')
    assert child['continuation']['moduleNumbers']==[1,3] and view['omittedUnits']==[2]
    assert view['generated'] is False and view['aiCalls']==0 and view['teachingQuotes'] and view['totalBrl']>0
    assert [target,base,source]==before
    service.pilots.assert_scope(child)
    assert not child.get('projectId')
    again=service.prepare(target,base,source,[rows[0]['key'],rows[2]['key']],FX,RATES,ENV,'track')[1]
    assert again['previewId']==view['previewId']

def test_continuation_keeps_original_order_allows_omissions_but_not_backfill():
    target,base,source=fixture();rows=service.catalog(target,base,source)[1]
    child,view=service.prepare(target,base,source,[rows[2]['key']],FX,RATES,ENV)
    assert view['moduleNumbers']==[3] and view['omittedUnits']==[2]
    target['pilotContinuationHistory']=[{'sessionId':'other','moduleNumbers':[3]}]
    with pytest.raises(ValueError):service.prepare(target,base,source,[rows[1]['key']],FX,RATES,ENV)
    assert service.prepare(target,base,source,[rows[1]['key']],FX,RATES,ENV,'track')[1]['moduleNumbers']==[2]

@pytest.mark.parametrize('keys',[[],['foreign'],[{}],None])
def test_invalid_selection_is_blocked(keys):
    with pytest.raises(ValueError):service.prepare(*fixture(),keys,FX,RATES,ENV)

def test_missing_fx_is_not_free_and_new_teaching_scope_cannot_widen():
    target,base,source=fixture();rows=service.catalog(target,base,source)[1]
    child,view=service.prepare(target,base,source,[rows[1]['key']],{'available':False},RATES,ENV)
    assert view['complete'] is False and view['totalBrl'] is None
    proposal=copy.deepcopy(child['structure']);proposal['modules'][0]['slides'][0]['didacticSourceBlocks'].append('outside-selection')
    with pytest.raises(ValueError,match='cobertura'):service.teaching_scope(child,proposal)
    scope=service.teaching_scope(child,child['structure']);assert scope['structureHash']==child['pilot']['structureHash']

@pytest.mark.parametrize('change',['video','narration','per_slide_narration','global','game'])
def test_async_or_global_paid_contracts_fail_before_provider(change):
    target,base,source,child,stage,rows=ready()
    if change=='video':child['mediaConfig']={'0':{'type':'kling'}}
    if change=='narration':child['config']['narrationEnabled']=True
    if change=='per_slide_narration':child['mediaConfig']={'0':{'type':'none','narrationEnabled':True}}
    if change=='global':child['config']['practicePauses']=True
    if change=='game':
        child['structure']['modules'][0]['slides'][0]['type']='game'
        child['pilot']['structureHash']=service.digest(child['structure'])
    with pytest.raises(ValueError):service.generation_guard(child)

def test_append_preserves_existing_content_metadata_and_old_bank_with_exact_asset_bytes():
    target,base,source,child,stage,rows=ready();before=copy.deepcopy([target,base,source,stage])
    db=database(target,stage,source,base,child);remaining=service.catalog(target,base,source)[2]
    p=asyncio.run(service.review_append(db,target,stage,child,remaining))
    assert p['existingSlides']==1 and p['newSlides']==3 and p['aiCalls']==0
    result=asyncio.run(service.append(db,target,stage,child,remaining,p['previewId'],'u'))
    saved=asyncio.run(db.projects.find_one({'id':'target'}))
    assert result['applied'] and len(saved['course']['slides'])==4
    assert saved['course']['slides'][:1]==target['course']['slides'] and saved['course']['metadata']==target['course']['metadata']
    assert [target,base,source,stage]==before
    copied=[r for r in db.project_assets.rows if r['project_id']=='target'];assert len(copied)==1
    assert base64.b64decode(copied[0]['data'])==b'exact original bytes'
    assert db.questions.rows[0]['projectId']=='stage' and db.assessment_questions.rows[0]['projectId']=='stage'
    new_q=next(r for r in db.questions.rows if r['projectId']=='target')
    assert new_q['id']!='question-new-bank' and new_q['text']=='Texto do Quiz'
    assert saved['course']['slides'][2]['elements'][0]['quizConfig']['questionIds']==[new_q['id']]
    new_eval=saved['course']['slides'][3]['elements'][0]
    assert new_eval['assessmentConfig']['questions'][0]['points']==2 and '/api/projects/target/assets/' in new_eval['assessmentConfig']['questions'][0]['media']['url']
    assert new_eval['assessmentConfig']['questions'][0]['id'] in new_eval['htmlContent']
    writes=len(db.projects.writes)
    assert asyncio.run(service.append(db,saved,stage,child,[],p['previewId'],'u'))['alreadyIncluded']
    assert len(db.projects.writes)==writes and db.pilot_continuation_backups.rows[0]['course']==target['course']

@pytest.mark.parametrize('kind',['stale','collision','missing','cas','scope','empty_image','track'])
def test_append_blocks_unsafe_changes_and_preserves_original(kind):
    target,base,source,child,stage,rows=ready();db=database(target,stage,source,base,child);remaining=service.catalog(target,base,source)[2]
    plan=asyncio.run(service.review_append(db,target,stage,child,remaining));token=plan['previewId']
    if kind=='stale':token='stale'
    if kind=='collision':stage['course']['slides'][0]['id']='original'
    if kind=='missing':db.project_assets.rows=[]
    if kind=='cas':db.projects.fail_cas=True
    if kind=='scope':stage['course']['slides'][0]['didacticSourceBlocks']=[]
    if kind=='empty_image':stage['course']['slides'][2]['elements'][0]['assessmentConfig']['questions'][0]['media']=None
    if kind=='track':child['continuation']['mode']='track'
    with pytest.raises((HTTPException,ValueError)):asyncio.run(service.append(db,target,stage,child,remaining,token,'u'))
    assert asyncio.run(db.projects.find_one({'id':'target'}))==target

@pytest.fixture
def client(monkeypatch):
    from routes import pilot_continuation as route
    from routes.auth import require_agent_access
    target,base,source,child,stage,rows=ready();db=database(target,stage,source,base,child)
    # Preview/create tests start without a generated child; no actual provider or database is used.
    db.agent_sessions.rows=[source,base]
    async def owned(ident,user):
        row=await db.agent_sessions.find_one({'id':ident,'userId':user['user_id']})
        if not row:raise HTTPException(404,'Not found')
        return row
    async def project(ident,user):
        row=await db.projects.find_one({'id':ident,'userId':user['user_id']})
        if not row:raise HTTPException(404,'Not found')
        return row
    monkeypatch.setattr(route,'owned',owned);monkeypatch.setattr(route,'load_authorized_project',project);monkeypatch.setattr(route,'db',db)
    monkeypatch.setattr(route,'configured_rates',lambda _:RATES);monkeypatch.setattr(route,'usd_brl_reference',AsyncMock(return_value=FX));monkeypatch.setenv('OPENAI_API_KEY','NEVER_SEND')
    app=FastAPI();router=APIRouter();route.register(router);app.include_router(router)
    app.dependency_overrides[require_agent_access]=lambda:{'user_id':'u'}
    return TestClient(app),db,rows

def test_routes_read_only_previews_explicit_create_idempotent_and_authorized(client):
    c,db,rows=client;url='/agent/pilot-continuation/target/'
    options=c.get(url+'options');assert options.status_code==200 and len(options.json()['modules'])==3
    payload={'mode':'continue','moduleKeys':[rows[1]['key']]}
    p=c.post(url+'preview',json=payload).json();assert p['generated'] is False
    assert not db.agent_sessions.writes and not db.projects.writes
    assert c.post(url+'create',json={**payload,'previewId':p['previewId']}).status_code==409
    first=c.post(url+'create',json={**payload,'previewId':p['previewId'],'confirm':True});assert first.status_code==200
    second=c.post(url+'create',json={**payload,'previewId':p['previewId'],'confirm':True});assert second.json()['id']==first.json()['id']
    assert len(db.agent_sessions.rows)==3 and not db.projects.writes
    assert not db.agent_sessions.rows[-1].get('generationBudgetApproval') and not db.agent_sessions.rows[-1].get('projectId')
    for path in ('options','preview','create','append-preview','append'):
        response=c.get('/agent/pilot-continuation/foreign/'+path) if path=='options' else c.post('/agent/pilot-continuation/foreign/'+path,json={'confirm':True})
        assert response.status_code==404

def test_tutor_describes_full_view_independent_tracks_and_no_implicit_spend():
    from services.creator_guide import GUIDE
    text=' '.join(next(t for t in GUIDE if t['id']=='pilot-module-continuation')['steps'])
    for term in ('Módulos e trilhas','não consecutivas','reais','pré-requisitos','rascunho separado','cópia de segurança','HTML/SCORM','não migra'):
        if term=='não migra':assert 'não são migrados' in text
        else:assert term in text

@pytest.mark.parametrize('change',['bank_after_preview','missing_classic_bank','asset_collision'])
def test_prepared_append_rejects_changed_dependencies_without_touching_existing_course(change):
    target,base,source,child,stage,rows=ready();db=database(target,stage,source,base,child)
    remaining=service.catalog(target,base,source)[2]
    preview=asyncio.run(service.review_append(db,target,stage,child,remaining))
    if change=='bank_after_preview':db.questions.rows[0]['text']='Alterado depois da prévia'
    if change=='missing_classic_bank':
        db.questions.rows=[]
        preview=asyncio.run(service.review_append(db,target,stage,child,remaining))
    if change=='asset_collision':
        db.project_assets.rows.append({'project_id':'target','filename':'cont_'+service.digest(child['id'])[:12]+'_image.webp','data':'Y29saXNpb24=','content_type':'image/webp'})
    with pytest.raises((ValueError,HTTPException)):
        asyncio.run(service.append(db,target,stage,child,remaining,preview['previewId'],'u'))
    assert asyncio.run(db.projects.find_one({'id':'target'}))==target
    assert not db.projects.writes

@pytest.mark.asyncio
async def test_appended_slides_export_html_and_scorm_without_live_providers(tmp_path):
    import json,zipfile
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    target,base,source,child,stage,rows=ready();db=database(target,stage,source,base,child)
    remaining=service.catalog(target,base,source)[2]
    plan=await service.review_append(db,target,stage,child,remaining)
    await service.append(db,target,stage,child,remaining,plan['previewId'],'u')
    merged=await db.projects.find_one({'id':'target'})
    # Use a valid fixture image locally, never a provider, conversion or customer file.
    from PIL import Image
    assets=tmp_path/'storage/target/assets';assets.mkdir(parents=True)
    for asset in db.project_assets.rows:
        if asset['project_id']=='target':Image.new('RGB',(4,4),'white').save(assets/asset['filename'],format='WEBP')
    project=Project(id='target',name='Piloto ampliado',course=merged['course'],enableVlibras=False)
    before=project.model_dump();bank=[q for q in db.questions.rows if q['projectId']=='target']
    html=tmp_path/'continued.html'
    await generate_standalone_html(before,str(assets),questions=bank,output_path=str(html))
    raw=html.read_text(encoding='utf-8')
    payload=json.JSONDecoder().raw_decode(raw.split('var courseData = ',1)[1])[0]
    assert len(payload['slides'])==4 and payload['slides'][0]['id']=='original'
    assert any(e['type']=='quiz' for s in payload['slides'] for e in s['elements'])
    package=export_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'exports'),questions=bank)
    with zipfile.ZipFile(package) as archive:
        names=archive.namelist();assert any(n.endswith('imsmanifest.xml') for n in names)
        course=json.loads(archive.read(next(n for n in names if n.endswith('course.json'))))
        assert [s['id'] for s in course['slides']]==['original','new-lesson','new-quiz','new-assessment']
        assert any('cont_' in n and n.endswith('.webp') for n in names)
    assert project.model_dump()==before and merged['course']['slides'][0]==target['course']['slides'][0]
