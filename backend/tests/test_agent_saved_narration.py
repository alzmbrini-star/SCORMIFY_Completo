import copy,hashlib
from types import SimpleNamespace
from unittest.mock import Mock,AsyncMock
import pytest
from services.agent_narration import plan,queued_tasks,synthesis_args,MODEL
from services.agent_remaining_cost import quote,configured_rates


def course():
 types=['content','scenario','content','quiz','content','game','content','quiz','flashcard','content','case_study','quiz','content','simulator','summary']
 lengths={0:358,2:241,4:198,5:795,6:348,9:203,10:625,12:469,13:521,14:246}
 return {'id':'synthetic','config':{'narrationEnabled':True,'narrationVoiceId':'saved-voice'},'storyboard':{'slides':[
  {'id':str(i),'title':'Slide '+str(i),'type':kind,'narrationScript':'á'*lengths.get(i,0),
   'elements':[{'type':'html','content':'<script>DO NOT NARRATE</script><style>CSS</style>'}]} for i,kind in enumerate(types)]}}


def test_exact_4004_characters_ten_tasks_same_quote_and_no_course_mutation():
 s=course();before=copy.deepcopy(s);media={str(i):{'type':'ai_image' if i in (0,2,4,6,9,12) else 'none'} for i in range(15)}
 tasks=plan(s['storyboard'],s['config'],media)
 q=quote(s,{'available':True,'rate':5.7407},configured_rates({'OPENAI_API_KEY':'test-only'}),media)
 assert len(tasks)==10 and sum(len(t['text']) for t in tasks)==4004
 assert q['complete'] and q['estimatedBrl']==4.41 and q['narration']['characters']==4004 and q['narration']['slides']==10
 assert next(i for i in q['items'] if i['kind']=='narration_character')['brl']==1.84
 assert s==before and 'DO NOT NARRATE' not in str(tasks)


def test_explicit_selection_overrides_global_once_and_selected_script_counts_exactly():
 s=course();s['config']['narrationSlides']={'0':True,'2':False}
 media={'0':{'narration':{'enabled':False}},'2':{'narration':{'enabled':True,'selectedScript':'Roteiro escolhido ✅','voiceId':'special'}}}
 tasks=plan(s['storyboard'],s['config'],media)
 assert len(tasks)==1 and tasks[0]['sourceIndex']==2 and tasks[0]['voiceId']=='special'
 assert tasks[0]['text']=='Roteiro escolhido ✅'
 q=quote(s,{'available':True,'rate':1},configured_rates({'OPENAI_API_KEY':'fake'}),media)
 assert q['narration']['characters']==len('Roteiro escolhido ✅')


def test_full_text_over_1500_sent_without_truncation_no_sdk_retry():
 text='á😀 Texto salvo. '*400
 sb={'slides':[{'id':'s','narrationScript':text}]}
 task=plan(sb,{'narrationEnabled':True,'narrationVoiceId':'voice'})[0]
 args=synthesis_args(task,'fallback','settings')
 client=SimpleNamespace(text_to_speech=SimpleNamespace(convert=Mock(return_value=[])))
 client.text_to_speech.convert(**args)
 assert args['text']==text and len(args['text'])>1500 and args['voice_id']=='voice'
 assert args['model_id']==MODEL and args['request_options']['max_retries']==0
 assert client.text_to_speech.convert.call_count==1
 task['text']='modified'
 with pytest.raises(ValueError):synthesis_args(task,'fallback',None)
 assert client.text_to_speech.convert.call_count==1


def test_limits_and_absence_block_quote_not_silent_truncation_or_html_fallback():
 s=course();s['storyboard']['slides'][0]['narrationScript']='x'*10001
 before=copy.deepcopy(s)
 with pytest.raises(ValueError,match='10.000'):plan(s['storyboard'],s['config'])
 q=quote(s,{'available':True,'rate':1},configured_rates({'OPENAI_API_KEY':'fake'}))
 assert not q['complete'] and q['estimatedBrl'] is None and s==before
 assert plan({'slides':[{'elements':[{'htmlContent':'Text on canvas'}]}]},{'narrationEnabled':True})==[]


def test_queue_preserves_script_voice_identity_and_rejects_duplicates():
 source=plan({'slides':[{'id':'source','narrationScript':'Saved script'}]},{'narrationEnabled':True,'narrationVoiceId':'voice'})[0]
 item={**source,'script':source['text'],'slideId':'project-slide','slideIndex':3};item.pop('text')
 result=queued_tasks([item]);assert result[0]['text']=='Saved script' and result[0]['slideIndex']==3
 assert synthesis_args(result[0],'fallback',None)['voice_id']=='voice'
 with pytest.raises(ValueError,match='duplicada'):queued_tasks([item,item])


@pytest.mark.asyncio
async def test_narration_reference_authenticated_handler_only_reads_public_fx(monkeypatch):
 from routes import agent
 from services import film_exchange
 monkeypatch.setattr(film_exchange,'usd_brl_reference',AsyncMock(return_value={'available':True,'rate':5.7407}))
 monkeypatch.setattr(agent,'db',SimpleNamespace())
 result=await agent.narration_reference({'user_id':'owner'})
 assert result['generated'] is False and result['model']==MODEL and result['rate']['unitUsd']==.00008


@pytest.mark.asyncio
async def test_legacy_pending_queue_never_scrapes_html_or_launches_audio(monkeypatch):
 from routes import agent
 from fastapi import BackgroundTasks,HTTPException
 monkeypatch.setattr(agent,'load_authorized_project',AsyncMock(return_value={'id':'p','course':{'slides':[{'elements':[{'htmlContent':'NEVER NARRATE'}]}]}}))
 monkeypatch.setattr(agent,'db',SimpleNamespace())
 monkeypatch.setattr(agent,'ELEVENLABS_API_KEY','fake')
 # No session means no voice; still exits before touching HTML or queue writes.
 bg=BackgroundTasks()
 with pytest.raises(HTTPException):await agent.agent_generate_narration('p',bg,{'user_id':'u'})
 assert bg.tasks==[]


@pytest.mark.asyncio
async def test_compiled_course_queues_full_scripts_once_and_preserves_source(monkeypatch):
 from test_astryx_agent import storyboard
 from services import ai_agent
 sb=storyboard('Synthetic only');sb['slides'][1]['narrationScript']='Roteiro completo. '*150
 sb['slides'][5]['narrationScript']='Resumo salvo.'
 before=copy.deepcopy(sb)
 monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:pytest.fail('No provider calls'))
 out=await ai_agent.generate_course_from_storyboard('synthetic',sb,{'narrationEnabled':True,'narrationVoiceId':'voice'},
  media_config={str(i):{'type':'none'} for i in range(len(sb['slides']))},design_template_id='astryx',project_id='synthetic-only')
 assert sb==before and len(out['slides'])>=len(sb['slides'])
 tasks=queued_tasks(out['narrationPending']);assert len(tasks)==2
 assert tasks[0]['text']==before['slides'][1]['narrationScript'] and len(tasks[0]['text'])>1500
 for task in tasks:assert out['slides'][task['slideIndex']]['id']==task['slideId']


@pytest.mark.asyncio
async def test_worker_does_not_send_when_task_already_claimed(monkeypatch):
 from routes import agent
 import elevenlabs
 task={**plan({'slides':[{'id':'s','narrationScript':'Saved exact script'}]},{'narrationEnabled':True,'narrationVoiceId':'voice'})[0],
       'slideId':'project-slide','slideIndex':0}
 convert=Mock(side_effect=AssertionError('No duplicate send'))
 monkeypatch.setattr(elevenlabs,'ElevenLabs',lambda **kw:SimpleNamespace(text_to_speech=SimpleNamespace(convert=convert)))
 database=SimpleNamespace(projects=SimpleNamespace(find_one=AsyncMock(return_value=None),update_one=AsyncMock(return_value=SimpleNamespace(matched_count=0))))
 client=SimpleNamespace(close=Mock())
 monkeypatch.setattr(agent,'_new_narration_db',AsyncMock(return_value=(client,database)))
 await agent._generate_narrations('p',[task],'voice')
 convert.assert_not_called()
 assert database.projects.update_one.await_count==1
 client.close.assert_called_once()


def test_audio_workers_create_independent_clients_in_independent_loops(monkeypatch):
 import asyncio
 import motor.motor_asyncio
 from routes import agent
 clients=[]
 class Client:
  def __init__(self,*args,**kwargs):self.loop=asyncio.get_running_loop();clients.append(self)
  def __getitem__(self,name):return SimpleNamespace(client=self,name=name)
 monkeypatch.setattr(motor.motor_asyncio,'AsyncIOMotorClient',Client)
 monkeypatch.setenv('MONGO_URL','mongodb://synthetic-not-contacted')
 a=asyncio.run(agent._new_narration_db());b=asyncio.run(agent._new_narration_db())
 assert len(clients)==2 and a[0] is not b[0] and a[0].loop is not b[0].loop
