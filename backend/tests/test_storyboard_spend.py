import base64,io,threading
from types import SimpleNamespace
from unittest.mock import Mock,AsyncMock
from concurrent.futures import ThreadPoolExecutor
import pytest
from services.storyboard_spend import StoryboardSpendBudget,callbacks
from services.agent_pilot_budget import active_pilot_budget

def approval():
 return {'id':'approval','ownerId':'u','ceilingBrl':'28.25','missingBatches':[1,2],
  'quote':{'maximumCalls':5,'exchange':{'rate':5.7407},'dispatchPlan':[
   {'batch':1,'maximumStages':1,'inputTokenCap':22000,'outputTokenCap':16000,'unitMicroUsd':215000,'validationFrames':False},
   {'batch':2,'maximumStages':4,'inputTokenCap':100000,'outputTokenCap':16000,'unitMicroUsd':410000,'validationFrames':True}]}}
def budget():return StoryboardSpendBudget(approval(),Mock(),Mock())

def test_conceptual_completion_blocks_simulator_calls_and_regeneration_of_content():
 b=StoryboardSpendBudget(approval(),Mock(),Mock(),conceptual_only=True)
 b.enter_batch(2,[{'type':'simulator'}])
 with pytest.raises(ValueError,match='somente regras salvas'):reserve(b,'rules-0')
 b.record.assert_not_called()
 b=StoryboardSpendBudget(approval(),Mock(),Mock(),conceptual_only=True)
 with pytest.raises(ValueError,match='outros lotes'):b.enter_batch(1,[{'type':'content'}])
 b.record.assert_not_called()
 b=StoryboardSpendBudget(approval(),Mock(),Mock(),conceptual_only=True)
 b.enter_batch(1,[{'type':'summary'}]);reserve(b)
 assert b.record.call_count==1

@pytest.mark.asyncio
async def test_conceptual_route_requires_explicit_choice_and_same_approval(monkeypatch):
 from routes import storyboard_inventory,agent
 from fastapi import APIRouter,HTTPException
 router=APIRouter();storyboard_inventory.register(router)
 endpoint=next(r.endpoint for r in router.routes if r.path.endswith('/complete-conceptual-storyboard-budgeted'))
 invoke=AsyncMock();monkeypatch.setattr(agent,'agent_generate_storyboard',invoke)
 with pytest.raises(HTTPException):await endpoint('s',storyboard_inventory.CompleteConceptualStoryboard(approvalId='a'*36),{'user_id':'u'})
 invoke.assert_not_called()
 await endpoint('s',storyboard_inventory.CompleteConceptualStoryboard(approvalId='a'*36,confirmConceptual=True),{'user_id':'u'})
 invoke.assert_awaited_once_with('s',None,user={'user_id':'u'},budget_approval_id='a'*36,budget_resume=True,budget_conceptual=True)
def reserve(b,op='request_r0',**kw):return b.reserve(op,kw.get('provider','openai'),kw.get('model','gpt-4o'),kw.get('messages',[{'content':'Ensinar com clareza'}]),kw.get('max_tokens',16000))

def test_single_send_per_batch_and_semantic_stage_no_retries():
 b=budget();b.enter_batch(1,[{'type':'quiz'}]);reserve(b)
 with pytest.raises(ValueError):reserve(b,'request_r1')
 assert b.record.call_count==1
 b=budget();b.enter_batch(2,[{'type':'simulator'}]);reserve(b,'sim-finite-rules-0')
 with pytest.raises(ValueError):reserve(b,'sim-finite-rules-1')
 assert b.record.call_count==1

def test_simulator_distinct_first_pass_stages_and_cap():
 b=budget();b.enter_batch(2,[{'type':'simulator'}])
 for stage in ('rules','guided-plan','guided-scene','guided-review'):reserve(b,'sim-'+stage+'-0')
 assert b.record.call_count==4
 with pytest.raises(ValueError):reserve(b,'sim-extra-0')
 assert b.record.call_count==4

@pytest.mark.asyncio
async def test_resume_replays_received_text_without_sdk_or_resetting_counters(monkeypatch):
 import hashlib,litellm
 from emergentintegrations.llm.chat import LlmChat,UserMessage
 send=AsyncMock();monkeypatch.setattr(litellm,'acompletion',send)
 a=approval();op=hashlib.sha256(b'2:sim-rules').hexdigest()
 a.update(operations=[op],dispatches=[{'batch':2,'stage':'sim-rules'}],reservedCalls=1,reservedMicroUsd=410000)
 b=StoryboardSpendBudget(a,Mock(),Mock(),lambda key:'saved-rules' if key==op else None)
 b.enter_batch(2,[{'type':'simulator'}]);token=active_pilot_budget.set(b)
 try:assert await LlmChat('fake','sim-rules-0').with_model('openai','gpt-4o').send_message(UserMessage('Same inputs'))=='saved-rules'
 finally:active_pilot_budget.reset(token)
 send.assert_not_called();b.record.assert_not_called();b.result_record.assert_not_called()
 assert a['reservedCalls']==1 and a['reservedMicroUsd']==410000
 for stage in ('guided-plan','guided-scene','guided-review'):reserve(b,'sim-'+stage+'-0')
 assert b.record.call_count==3
 with pytest.raises(ValueError):reserve(b,'sim-extra-0')

def test_previously_sent_without_response_fails_closed():
 import hashlib
 a=approval();a['operations']=[hashlib.sha256(b'2:sim-rules').hexdigest()]
 a['dispatches']=[{'batch':2,'stage':'sim-rules'}]
 b=StoryboardSpendBudget(a,Mock(),Mock(),lambda key:None);b.enter_batch(2,[{'type':'simulator'}])
 with pytest.raises(ValueError,match='sem resposta'):b.cached('sim-rules-0','openai','gpt-4o')
 b.record.assert_not_called()

@pytest.mark.asyncio
async def test_resume_route_uses_existing_approval_and_explicit_resume_flag(monkeypatch):
 from routes import storyboard_inventory,agent
 from fastapi import APIRouter
 router=APIRouter();storyboard_inventory.register(router)
 endpoint=next(r.endpoint for r in router.routes if r.path.endswith('/resume-storyboard-budgeted'))
 invoke=AsyncMock();monkeypatch.setattr(agent,'agent_generate_storyboard',invoke)
 await endpoint('s',storyboard_inventory.StartStoryboardSpend(approvalId='a'*36),{'user_id':'u'})
 invoke.assert_awaited_once_with('s',None,user={'user_id':'u'},budget_approval_id='a'*36,budget_resume=True)

@pytest.mark.parametrize('kwargs',[{'model':'other'},{'provider':'gemini'},{'max_tokens':16001},{'messages':[{'content':'x '*150000}]}])
def test_unapproved_request_is_blocked_before_record_or_sdk(kwargs):
 b=budget();b.enter_batch(1,[{'type':'content'}])
 with pytest.raises(ValueError):reserve(b,**kwargs)
 b.record.assert_not_called()

def test_only_inline_validation_frames_are_permitted_not_generated_media():
 from PIL import Image
 stream=io.BytesIO();Image.new('RGB',(64,64)).save(stream,format='PNG')
 url='data:image/png;base64,'+base64.b64encode(stream.getvalue()).decode()
 messages=[{'content':[{'type':'text','text':'Revisar a prévia'},{'type':'image_url','image_url':{'url':url}}]}]
 b=budget();b.enter_batch(2,[{'type':'simulator'}]);reserve(b,'review-0',messages=messages)
 assert b.record.call_count==1
 b=budget();b.enter_batch(1,[{'type':'content'}])
 with pytest.raises(ValueError):reserve(b,messages=messages)
 b.record.assert_not_called()

class AtomicSessions:
 def __init__(self):self.lock=threading.Lock();self.ops=set();self.used=0;self.calls=0
 def update_one(self,query,update):
  assert query['userId']=='u' and query['storyboardRunId']=='run' and query['structure']=={'unchanged':True}
  with self.lock:
   op=query['storyboardSpendApproval.operations']['$ne']
   if op in self.ops or self.used>query['storyboardSpendApproval.reservedMicroUsd']['$lte'] or self.calls>=query['storyboardSpendApproval.reservedCalls']['$lt']:
    return SimpleNamespace(matched_count=0)
   self.ops.add(op);self.used+=update['$inc']['storyboardSpendApproval.reservedMicroUsd'];self.calls+=1
   return SimpleNamespace(matched_count=1)

def test_atomic_persistent_reservation_prevents_duplicate_and_overspend():
 sessions=AtomicSessions();db=SimpleNamespace(agent_sessions=sessions)
 a=approval();a['ceilingBrl']='1.24'
 record,_=callbacks(db,'s',a,'run',{'unchanged':True})
 def attempt(_):
  try:record('same',{'reservedMicroUsd':215000});return True
  except ValueError:return False
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,range(2)))
 assert results.count(True)==1 and sessions.calls==1
 with pytest.raises(ValueError):record('next',{'reservedMicroUsd':215000})
 assert sessions.calls==1

@pytest.mark.asyncio
async def test_transport_disables_sdk_retries_and_records_received_text(monkeypatch):
 import litellm
 from emergentintegrations.llm.chat import LlmChat,UserMessage
 send=AsyncMock(return_value=SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='Resposta salva'))]))
 monkeypatch.setattr(litellm,'acompletion',send)
 b=budget();b.enter_batch(1,[{'type':'quiz'}]);token=active_pilot_budget.set(b)
 try:
  chat=LlmChat('fake-test-key','request').with_model('openai','gpt-4o')
  assert await chat.send_message(UserMessage('Conceito'))=='Resposta salva'
  with pytest.raises(ValueError):await chat.send_message(UserMessage('Não repetir'))
 finally:active_pilot_budget.reset(token)
 assert send.await_count==1
 assert send.await_args.kwargs['num_retries']==0 and send.await_args.kwargs['max_retries']==0
 assert b.result_record.call_count==1

@pytest.mark.asyncio
async def test_raster_image_generation_is_suppressed_without_changing_result():
 from services.simulator_object_images import enrich
 b=budget();token=active_pilot_budget.set(b);result={'spec':{'unchanged':True}}
 try:assert await enrich(result,'prompt','{"simulatorOptions":{"objectImages":true}}','s') is result
 finally:active_pilot_budget.reset(token)

@pytest.mark.asyncio
async def test_budget_start_route_requires_own_approval(monkeypatch):
 from routes import storyboard_inventory,agent
 from fastapi import APIRouter
 router=APIRouter();storyboard_inventory.register(router)
 start=next(r.endpoint for r in router.routes if r.path.endswith('/generate-storyboard-budgeted'))
 invoke=AsyncMock(return_value={'status':'processing'});monkeypatch.setattr(agent,'agent_generate_storyboard',invoke)
 data=storyboard_inventory.StartStoryboardSpend(approvalId='a'*36)
 await start('s',data,{'user_id':'u'})
 invoke.assert_awaited_once_with('s',None,user={'user_id':'u'},budget_approval_id='a'*36)

@pytest.mark.asyncio
async def test_approval_below_price_or_stale_revision_never_writes_or_dispatches(monkeypatch):
 from routes import storyboard_inventory as route,agent
 from services import storyboard_inventory as service,film_exchange
 from fastapi import APIRouter,HTTPException
 from decimal import Decimal
 saved={'id':'s','userId':'u','step':'structured','updatedAt':'now','config':{},'structure':{'modules':[]}}
 monkeypatch.setattr(agent,'_owned_diagnostic_session',AsyncMock(return_value=saved))
 quote={'complete':True,'brl':20.53,'maximumCalls':13,'exchange':{'rate':5.7407}}
 monkeypatch.setattr(service,'inventory',AsyncMock(return_value={'revision':'a'*64,'quote':quote,'inputFingerprint':'fp','rows':[]}))
 monkeypatch.setattr(film_exchange,'usd_brl_reference',AsyncMock(return_value={'available':True,'rate':5.7407}))
 update=AsyncMock(return_value=SimpleNamespace(matched_count=1));monkeypatch.setattr(route,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update)))
 router=APIRouter();route.register(router)
 approve=next(r.endpoint for r in router.routes if r.path.endswith('/approve-storyboard-spend'))
 for revision,limit in [('b'*64,'28.25'),('a'*64,'1.00')]:
  with pytest.raises(HTTPException):await approve('s',route.ApproveStoryboardSpend(revision=revision,ceilingBrl=Decimal(limit),confirm=True),{'user_id':'u'})
 update.assert_not_called()
 approved=await approve('s',route.ApproveStoryboardSpend(revision='a'*64,ceilingBrl=Decimal('28.25'),confirm=True),{'user_id':'u'})
 assert approved['approved'] and not approved['generated']
 payload=update.await_args.args[1]['$set']['storyboardSpendApproval']
 assert payload['ceilingBrl']=='28.25' and payload['reservedCalls']==0 and payload['ownerId']=='u'

@pytest.mark.asyncio
async def test_output_media_is_blocked_before_transport(monkeypatch):
 import litellm
 from emergentintegrations.llm.chat import LlmChat,UserMessage
 send=AsyncMock();monkeypatch.setattr(litellm,'acompletion',send)
 b=budget();b.enter_batch(1,[{'type':'content'}]);token=active_pilot_budget.set(b)
 try:
  with pytest.raises(ValueError):await LlmChat('fake','request').with_params(modalities=['image']).send_message(UserMessage('Sem gerar imagem'))
 finally:active_pilot_budget.reset(token)
 send.assert_not_called();b.record.assert_not_called()
