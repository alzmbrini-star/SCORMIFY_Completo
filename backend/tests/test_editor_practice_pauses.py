import asyncio
import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from datetime import datetime,timezone
import pytest
from fastapi import HTTPException
from services.editor_practice_pauses import handle,sources,requested,creation_request,compose
from services.practice_pauses import course_plan

SPEC={'kind':'choice','prompt':'Qual frase descreve uma observação?','options':['Dani não se importa.','Dani respondeu depois vejo.'],'correct':1,'feedback':'Relatar o que foi dito é observar. Atribuir intenção sem confirmar é um julgamento.'}
USER={'user_id':'u','roles':['editor']}
TEXT='Observar é descrever o que aconteceu sem atribuir intenção. Pergunte e ouça antes de interpretar uma resposta curta.'
def project():return {'id':'p','name':'Empatia original','course':{'metadata':{'title':'Empatia'},'createdAt':datetime(2026,1,1,tzinfo=timezone.utc),'slides':[
 {'id':'s1','title':'Observar','order':0,'duration':8,'width':960,'height':540,'background':'#123456','elements':[{'id':'t1','type':'text','content':TEXT,'style':{'fontSize':36,'fontColor':'#ffffff'},'timelineMotion':{'version':1,'entrance':'left','exit':'none'}},{'id':'im','type':'image','src':'assets/saved.png'}]},
 {'id':'s2','title':'Ouvir','order':1,'duration':12,'elements':[{'id':'h','type':'html','htmlContent':'<h2>Ouvir</h2><p>'+TEXT+'</p>','x':20,'width':600}]},
 {'id':'q','title':'Avaliação','order':2,'elements':[{'id':'question','type':'html','assessmentConfig':{'questions':[{'id':'q1','correct':1,'points':3,'image':'saved.png'}]},'htmlContent':'<script>assessment()</script>'}]},
 {'id':'scenario','order':3,'elements':[{'id':'scene','type':'html','scenarioData':{'id':'original','choices':[1,2]},'htmlContent':'<button>Decidir</button>'}]}]}}

class Store:
 def __init__(self):self.doc=project();self.calls=[]
 async def find_one(self,*args):return copy.deepcopy(self.doc)
 async def update_one(self,query,update):
  self.calls.append((copy.deepcopy(query),copy.deepcopy(update)))
  missing=object()
  def value(path):
   node=self.doc
   for key in path.split('.'):
    if not isinstance(node,dict) or key not in node:return missing
    node=node[key]
   return node
  def matches(q):
   for key,want in q.items():
    if key=='$or':
     if not any(matches(part) for part in want):return False
     continue
    actual=value(key)
    if isinstance(want,dict) and '$exists' in want:
     if (actual is not missing)!=want['$exists']:return False
    elif isinstance(want,dict) and '$lt' in want:
     if actual is missing or not actual<want['$lt']:return False
    elif actual is missing or actual!=want:return False
   return True
  if not matches(query):return SimpleNamespace(modified_count=0)
  before=copy.deepcopy(self.doc)
  for op in ('$set','$unset'):
   for path,value_ in update.get(op,{}).items():
    node=self.doc;keys=path.split('.')
    for key in keys[:-1]:node=node.setdefault(key,{})
    if op=='$set':node[keys[-1]]=copy.deepcopy(value_)
    else:node.pop(keys[-1],None)
  return SimpleNamespace(modified_count=int(before!=self.doc))

def database():store=Store();return store,SimpleNamespace(projects=store)
async def call(store,db,data,ask,user=USER):return await handle(db,copy.deepcopy(store.doc),user,data,ask)
async def prepare(store,db,ask,message='Prepare Pausas para praticar em todo o curso'):
 offer=await call(store,db,{'message':message,'currentSlideId':'s1'},ask)
 return await call(store,db,{'practiceAction':'prepare','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask)
def ask_for(*ids):return AsyncMock(return_value=json.dumps({'pauses':[{'sourceSlideId':i,'topic':'Empatia','spec':SPEC} for i in ids]}))

@pytest.mark.asyncio
async def test_offer_is_free_consent_is_required_and_only_one_ai_call_is_allowed():
 store,db=database();before=copy.deepcopy(store.doc['course']);ask=ask_for('s1','s2')
 offer=await call(store,db,{'message':'Prepare Pausas para praticar em todo o curso'},ask)
 assert len(offer['practiceOffer']['sources'])==2 and store.doc['course']==before;ask.assert_not_awaited()
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'prepare','offerId':offer['practiceOffer']['id'],'aiConsent':False},ask)
 result=await call(store,db,{'practiceAction':'prepare','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask)
 assert result['ops']==[] and result['textPreview']['kind']=='practice' and len(result['textPreview']['rows'])==2
 assert ask.await_count==1 and store.doc['course']==before and store.doc['editorPracticeOffer']['state']=='used'
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'prepare','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask)
 assert ask.await_count==1 and 'editorPracticeFlight' not in store.doc

@pytest.mark.asyncio
async def test_confirm_is_atomic_append_only_and_idempotent_preserving_questions_media_and_layout():
 store,db=database();before=copy.deepcopy(store.doc);ask=ask_for('s1','s2');p=await prepare(store,db,ask);ident=p['textPreview']['id']
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'confirm','previewId':ident,'confirm':'true'},ask)
 result=await call(store,db,{'practiceAction':'confirm','previewId':ident,'confirm':True},ask)
 assert result['refreshRequired'] and len(store.doc['course']['slides'])==7 and ask.await_count==1
 for old in before['course']['slides']:
  now=next(s for s in store.doc['course']['slides'] if s['id']==old['id'])
  assert {k:v for k,v in old.items() if k!='order'}=={k:v for k,v in now.items() if k!='order'}
 assert store.doc['course']['metadata']==before['course']['metadata'] and store.doc['name']==before['name']
 first=copy.deepcopy(store.doc['course']);writes=len(store.calls)
 duplicate=await call(store,db,{'practiceAction':'confirm','previewId':ident,'confirm':True},ask)
 assert duplicate['ops']==[] and store.doc['course']==first and len(store.calls)==writes
 again=await call(store,db,{'message':'Prepare Pausas para praticar em todo o curso'},ask)
 assert again['ops']==[] and 'Não há conceitos' in again['reply'] and ask.await_count==1

@pytest.mark.asyncio
async def test_local_revision_edits_no_ai_and_old_preview_cannot_apply():
 store,db=database();ask=ask_for('s1','s2');p=await prepare(store,db,ask)
 r=p['textPreview']['rows'][0]
 revised=await call(store,db,{'practiceAction':'revise','previewId':p['textPreview']['id'],'rows':[{'sourceSlideId':r['sourceSlideId'],'topic':'Observação','spec':{**SPEC,'feedback':'Explique fatos antes de atribuir intenção ao interlocutor.'}}]},ask)
 assert len(revised['textPreview']['rows'])==1 and ask.await_count==1
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'confirm','previewId':p['textPreview']['id'],'confirm':True},ask)
 assert len(store.doc['course']['slides'])==4
 await call(store,db,{'practiceAction':'cancel','previewId':revised['textPreview']['id']},ask)
 assert len(store.doc['course']['slides'])==4

@pytest.mark.asyncio
async def test_stale_course_and_expiration_block_before_writes_or_paid_call():
 store,db=database();ask=ask_for('s1');p=await prepare(store,db,ask,'Prepare Pausas para praticar no slide atual')
 store.doc['course']['slides'][0]['elements'][0]['content']='Edição recente'
 with pytest.raises(HTTPException) as err:await call(store,db,{'practiceAction':'confirm','previewId':p['textPreview']['id'],'confirm':True},ask)
 assert err.value.status_code==409 and len(store.doc['course']['slides'])==4 and ask.await_count==1
 store,db=database();ask=ask_for('s1');offer=await call(store,db,{'message':'Prepare Pausas para praticar no slide 1'},ask)
 store.doc['editorPracticeOffer']['expiresAt']='2000-01-01'
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'prepare','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask)
 ask.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize('raw',['bad JSON',json.dumps({'pauses':[]}),json.dumps({'pauses':[{'sourceSlideId':'q','topic':'Bad','spec':SPEC}]}),json.dumps({'pauses':[{'sourceSlideId':'s1','topic':'OK','spec':{**SPEC,'correct':True}}]})])
async def test_invalid_ai_output_never_changes_course_or_retries(raw):
 store,db=database();ask=AsyncMock(return_value=raw);before=copy.deepcopy(store.doc['course'])
 with pytest.raises(HTTPException):await prepare(store,db,ask,'Prepare Pausas para praticar no slide atual')
 assert ask.await_count==1 and store.doc['course']==before and 'editorPracticeFlight' not in store.doc

@pytest.mark.asyncio
async def test_timeout_concurrent_prepare_and_wrong_owner_never_duplicate_ai():
 store,db=database();ask=AsyncMock(side_effect=asyncio.TimeoutError)
 with pytest.raises(HTTPException) as err:await prepare(store,db,ask,'Prepare Pausas para praticar no slide atual')
 assert err.value.status_code==504 and ask.await_count==1
 store,db=database();ask=ask_for('s1');offer=await call(store,db,{'message':'Prepare Pausas para praticar no slide 1'},ask)
 store.doc['editorPracticeFlight']={'id':'other','until':'2999-01-01'}
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'prepare','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask)
 ask.assert_not_awaited()
 for user in ({'user_id':'reader','roles':['viewer']},{'roles':['editor']},{'user_id':'other','roles':['editor']}):
  with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'prepare','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask,user)

def test_sources_reuse_notes_but_skip_image_only_and_all_activities_and_numeric_links():
 p=project();p['course']['slides'].append({'id':'ppt','title':'PPT','backgroundImage':'original.png','extractedText':TEXT,'elements':[]})
 p['course']['slides'].append({'id':'image','title':'Imagem','backgroundImage':'original2.png','elements':[]})
 before=copy.deepcopy(p);items,skips=sources(p['course'],'em todo o curso')
 assert [r['sourceSlideId'] for r in items]==['s1','s2','ppt'] and items[-1]['sourceKind']=='texto extraído/notas do slide'
 assert p==before and any('sem texto' in s for s in skips)
 p['course']['slides'][1]['elements'][0]['htmlContent']+='<script>parent.Player.goTo(3)</script>'
 with pytest.raises(ValueError,match='navegação personalizada'):sources(p['course'],'curso')
 assert requested('Como funcionam as Pausas para praticar?') and not creation_request('Como incluir Pausas para praticar?')
 assert not creation_request('Não inclua Pausas para praticar') and creation_request('Pode incluir Pausas para praticar?')

@pytest.mark.asyncio
async def test_second_inclusion_reuses_existing_summary_and_keeps_old_pauses_identical():
 store,db=database();ask=ask_for('s1');p=await prepare(store,db,ask,'Prepare Pausas para praticar no slide 1')
 await call(store,db,{'practiceAction':'confirm','previewId':p['textPreview']['id'],'confirm':True},ask)
 old=[copy.deepcopy(s) for s in store.doc['course']['slides'] if any(e.get('practicePause') for e in s['elements'])]
 ask=ask_for('s2');p=await prepare(store,db,ask,'Prepare Pausas para praticar no slide 3')
 await call(store,db,{'practiceAction':'confirm','previewId':p['textPreview']['id'],'confirm':True},ask)
 assert len(course_plan(store.doc['course'])['rows'])==3
 for saved in old:
  now=next(s for s in store.doc['course']['slides'] if s['id']==saved['id'])
  assert {k:v for k,v in now.items() if k!='order'}=={k:v for k,v in saved.items() if k!='order'}

@pytest.mark.asyncio
async def test_help_never_writes_or_calls_ai_and_route_uses_raw_project():
 store,db=database();ask=ask_for('s1')
 result=await call(store,db,{'message':'Como incluir Pausas para praticar?'},ask)
 assert not store.calls and result['ops']==[];ask.assert_not_awaited()
 from routes import editor_chat as route
 raw=project();dispatch=AsyncMock(return_value={'ops':[],'reply':'Fontes'})
 from routes import projects_common
 with patch.object(projects_common,'load_authorized_project',AsyncMock(return_value=copy.deepcopy(raw))),patch.object(projects_common,'can_access_project',return_value=True),patch.object(route,'db',SimpleNamespace(projects=SimpleNamespace(find_one=AsyncMock(return_value=raw)))),patch('services.editor_practice_pauses.handle',dispatch),patch.object(route,'_call_llm',ask):
  await route.editor_chat('p',{'message':'Prepare Pausas para praticar no slide atual'},USER)
 assert dispatch.call_args.args[1] is raw;ask.assert_not_awaited()

@pytest.mark.asyncio
async def test_expired_preview_and_course_edit_during_ai_are_not_applied():
 store,db=database();ask=ask_for('s1');p=await prepare(store,db,ask,'Prepare Pausas para praticar no slide 1')
 store.doc['editorPracticePreview']['expiresAt']='2000-01-01'
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'confirm','previewId':p['textPreview']['id'],'confirm':True},ask)
 assert len(store.doc['course']['slides'])==4 and ask.await_count==1
 store,db=database()
 async def concurrent_edit(*args):
  store.doc['course']['slides'][0]['title']='Edição preservada'
  return json.dumps({'pauses':[{'sourceSlideId':'s1','topic':'Observar','spec':SPEC}]})
 ask=AsyncMock(side_effect=concurrent_edit)
 with pytest.raises(HTTPException) as err:await prepare(store,db,ask,'Prepare Pausas para praticar no slide 1')
 assert err.value.status_code==409 and len(store.doc['course']['slides'])==4 and store.doc['course']['slides'][0]['title']=='Edição preservada'
 assert ask.await_count==1 and store.doc['editorPracticeOffer']['state']=='used'

def test_editor_tutor_explains_actual_consent_and_preservation():
 from services.creator_guide import GUIDE
 guide=' '.join(next(e for e in GUIDE if e['id']=='editor-practice-pauses')['steps'])
 for term in ('Chat','consulta','confirma','20','HTML','SCORM','vídeo','primeira','não','imagem'):
  assert term.lower() in guide.lower()

def import_body():return {'version':1,'courseTitle':'Empatia','slideCount':4,'pauses':[{'slideNumber':1,'sourceTitle':'Observar','topic':'Mensagem e Julgamento','spec':SPEC}]}

@pytest.mark.asyncio
async def test_manual_import_and_recovery_preserve_full_course_and_never_call_ai():
 store,db=database();ask=ask_for('s1');before=copy.deepcopy(store.doc['course'])
 offer=await call(store,db,{'message':'Prepare Pausas para praticar em todo o curso'},ask)
 data={'practiceAction':'import','offerId':offer['practiceOffer']['id'],'proposal':import_body()}
 result=await call(store,db,data,ask);ident=result['textPreview']['id']
 assert len(result['textPreview']['rows'])==1 and store.doc['course']==before
 duplicate=await call(store,db,data,ask);assert duplicate['textPreview']['id']==ident
 store.doc['editorPracticePreview']['expiresAt']='2000-01-01'
 recovered=await call(store,db,{'practiceAction':'status'},ask)
 assert recovered['textPreview']['id']==ident and store.doc['course']==before
 ask.assert_not_awaited()
 store.doc['course']['slides'][0]['title']='Edição posterior'
 with pytest.raises(HTTPException) as exc:await call(store,db,{'practiceAction':'status'},ask)
 assert exc.value.status_code==409

@pytest.mark.asyncio
@pytest.mark.parametrize('mutation',[lambda b:b.update(courseTitle='Outro curso'),lambda b:b.update(slideCount=5),lambda b:b['pauses'][0].update(sourceTitle='Outro título'),lambda b:b['pauses'][0].update(slideNumber=3),lambda b:b['pauses'][0]['spec'].update(correct=True)])
async def test_import_rejects_wrong_course_source_or_schema_without_ai(mutation):
 store,db=database();ask=ask_for('s1');before=copy.deepcopy(store.doc['course']);offer=await call(store,db,{'message':'Prepare Pausas para praticar em todo o curso'},ask)
 body=copy.deepcopy(import_body());mutation(body)
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'import','offerId':offer['practiceOffer']['id'],'proposal':body},ask)
 ask.assert_not_awaited();assert store.doc['course']==before

@pytest.mark.asyncio
async def test_async_start_returns_before_ai_then_status_recovers_without_restart():
 from services.editor_practice_jobs import TASKS
 store,db=database();gate=asyncio.Event()
 async def slow(*a):await gate.wait();return ask_for('s1').return_value
 ask=AsyncMock(side_effect=slow);offer=await call(store,db,{'message':'Prepare Pausas para praticar no slide 1'},ask)
 started=await call(store,db,{'practiceAction':'start','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask)
 assert started['practiceJob']['state']=='running'
 assert (await call(store,db,{'practiceAction':'status'},ask))['practiceJob']['state']=='running'
 gate.set();await asyncio.gather(*list(TASKS))
 assert (await call(store,db,{'practiceAction':'status'},ask))['textPreview']['kind']=='practice'
 assert ask.await_count==1 and len(store.doc['course']['slides'])==4
 with pytest.raises(HTTPException):await call(store,db,{'practiceAction':'start','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask)

@pytest.mark.asyncio
async def test_failed_or_lost_async_job_is_never_replayed_by_status():
 from services.editor_practice_jobs import TASKS
 store,db=database();ask=AsyncMock(side_effect=asyncio.TimeoutError);offer=await call(store,db,{'message':'Prepare Pausas para praticar no slide 1'},ask)
 await call(store,db,{'practiceAction':'start','offerId':offer['practiceOffer']['id'],'aiConsent':True},ask);await asyncio.gather(*list(TASKS))
 assert (await call(store,db,{'practiceAction':'status'},ask))['practiceJob']['state']=='failed'
 store.doc['editorPracticeJob'].update(state='running',until='2000-01-01')
 assert (await call(store,db,{'practiceAction':'status'},ask))['practiceJob']['state']=='interrupted'
 assert ask.await_count==1 and len(store.doc['course']['slides'])==4

@pytest.mark.asyncio
async def test_lightweight_provider_one_async_request_no_retry_or_litellm(monkeypatch):
 import httpx
 from services import editor_practice_jobs as jobs
 monkeypatch.setenv('OPENAI_API_KEY','test-not-real');monkeypatch.setenv('OPENAI_TEXT_MODEL','gpt-4o')
 count=[]
 def transport(request):
  count.append(json.loads(request.content));return httpx.Response(429,json={'error':'synthetic'})
 original=httpx.AsyncClient
 with patch.object(jobs.httpx,'AsyncClient',side_effect=lambda **kw:original(timeout=kw['timeout'],transport=httpx.MockTransport(transport))):
  with pytest.raises(HTTPException):await jobs.single_text('system','user','test')
 assert len(count)==1 and count[0]['response_format']=={'type':'json_object'}
