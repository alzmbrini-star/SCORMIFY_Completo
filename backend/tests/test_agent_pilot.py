import asyncio
import copy
import json
import sys
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from services.agent_pilot import catalog,scoped,preview,estimate,create,assert_scope,storyboard_revision
from services.agent_pilot_budget import PilotTextBudget,consume_storyboard,active_pilot_budget

FX={'available':True,'rate':5,'asOfDate':'2026-12-14','source':'test'}
ENV={'OPENAI_API_KEY':'test-not-a-key','OPENAI_TEXT_MODEL':'gpt-4o'}
RATES={k:{'model':'test','unitUsd':p,'source':'test'} for k,p in [('contextual_image',.05),('scenario_text',.09),('assessment_text',.07)]}


def source():
    return {'id':'original','userId':'owner','companyId':'company','step':'structured','updatedAt':'v1',
        'contentText':'Conteúdo original completo de todos os módulos. '*15,'fileName':'original.docx',
        'config':{'title':'Curso completo','narrationEnabled':False},
        'structure':{'courseTitle':'Curso completo','sourceCoverage':{'items':100},'modules':[
          {'id':'m'+str(i),'title':'Tema '+str(i),'slides':[
            {'id':'s'+str(i),'title':'Conceito '+str(i),'type':'content','purpose':'Conceito original'},
            {'id':'q'+str(i),'title':'Quiz '+str(i),'type':'quiz'}]} for i in range(4)]}}


def test_scoped_preview_exact_selected_modules_parent_immutable_no_providers():
    s=source();before=copy.deepcopy(s);keys=[catalog(s)[2]['key'],catalog(s)[0]['key']]
    child,view=preview(s,keys,FX,RATES,ENV)
    assert s==before and view['aiCalls']==0 and not view['generated']
    assert [m['id'] for m in child['structure']['modules']]==['m0','m2']
    assert child['pilot']['slideIds']==['s0','q0','s2','q2']
    assert child['pilot']['originalSlides']==8 and child['pilot']['selectedSlides']==4
    assert child['contentText']==s['contentText'] and child['companyId']=='company'
    assert not child.get('projectId') and 'generationBudgetApproval' not in child
    assert_scope(child)


@pytest.mark.parametrize('selection',[[],['bad'],['0','0'],None,[{}]])
def test_invalid_selection_fails_closed(selection):
    with pytest.raises((ValueError,TypeError)):scoped(source(),selection)


def test_reuse_complete_selected_storyboard_and_remap_media_without_copying_approvals():
    s=source();s['storyboard']={'slides':[copy.deepcopy(x) for m in s['structure']['modules'] for x in m['slides']]}
    s['mediaConfig']={'2':{'type':'none'},'3':{'type':'youtube','url':'https://example.com/saved'}}
    s['generationBudgetApproval']={'consumedAt':'before'};before=copy.deepcopy(s)
    child,_=scoped(s,[catalog(s)[1]['key']])
    assert child['pilot']['reusedStoryboard']==2 and child['step']=='storyboarded'
    assert [x['id'] for x in child['storyboard']['slides']]==['s1','q1']
    assert child['mediaConfig']=={'0':{'type':'none'},'1':{'type':'youtube','url':'https://example.com/saved'}}
    assert 'generationBudgetApproval' not in child and s==before
    result=estimate(child,FX,RATES,ENV)
    assert result['storyboard']['quantity']==0 and result['storyboard']['brl']==0


def test_missing_prices_not_free_and_totals_reconcile_in_brl():
    child,_=scoped(source(),[catalog(source())[0]['key']])
    result=estimate(child,FX,RATES,ENV)
    assert result['complete'] and result['estimatedBrl']==result['storyboard']['brl']+result['media']['estimatedBrl']
    missing=estimate(child,FX,{},ENV)
    assert not missing['complete'] and missing['estimatedBrl'] is None and missing['missing']
    unknown=estimate(child,FX,RATES,{**ENV,'OPENAI_TEXT_MODEL':'unknown'})
    assert not unknown['storyboard']['complete'] and unknown['storyboard']['brl'] is None
    fx_missing=estimate(child,{'available':False},RATES,ENV)
    assert fx_missing['storyboard']['brl'] is None and not fx_missing['complete']


def test_hq_outline_preview_without_lessons_is_projection_not_generation():
    s=source();s['config']['visualCourseMode']='comic_course';before=copy.deepcopy(s)
    child,view=preview(s,[catalog(s)[0]['key']],FX,RATES,ENV)
    assert s==before and child['storyboard'] is None
    assert view['aiCalls']==0 and not view['generated'] and not view['mediaGenerated']
    assert child['config']['visualCourseMode']=='comic_course'
    media=view['estimate']['media'];row=next(r for r in media['items'] if r['kind']=='content_image')
    assert media['planningOnly'] and media['reused']['storyboardSlides']==0
    assert row['quantityRange']=={'min':2,'max':3} and row['quantity']==3
    assert row['brl']==.75
    assert media['estimatedBrl']==sum(i['brl'] for i in media['items'])
    assert all('comicLesson' not in x for m in child['structure']['modules'] for x in m['slides'])


def test_hq_saved_invalid_storyboard_still_fails_and_missing_prices_not_free():
    s=source();s['config']['visualCourseMode']='comic_course'
    child,_=scoped(s,[catalog(s)[0]['key']])
    incomplete=estimate(child,FX,{},ENV)
    assert not incomplete['complete'] and incomplete['estimatedBrl'] is None
    s['storyboard']={'slides':[x for m in s['structure']['modules'] for x in m['slides']]}
    with pytest.raises(ValueError):preview(s,[catalog(s)[0]['key']],FX,RATES,ENV)


@pytest.mark.parametrize('change',[{'slideLayouts':{'0':'cards'}},{'contentMode':'didactic_structuring'}])
def test_hq_projection_does_not_bypass_other_configuration_guards(change):
    s=source();s['config']['visualCourseMode']='comic_course'
    child,_=scoped(s,[catalog(s)[0]['key']]);child['config'].update(change)
    with pytest.raises(ValueError,match='HQ'):estimate(child,FX,RATES,ENV)


class DB:
    def __init__(self,s):self.parent=copy.deepcopy(s);self.agent_sessions=self;self.children={};self.writes=[]
    async def find_one(self,q,*args):
        if '_id' in q:return copy.deepcopy(self.children.get(q['_id']))
        return copy.deepcopy(self.parent) if q.get('id')==self.parent['id'] and q.get('userId')==self.parent['userId'] else None
    async def update_one(self,q,patch,**kwargs):
        self.writes.append((q,copy.deepcopy(patch)))
        if q.get('_id') not in self.children:self.children[q['_id']]=copy.deepcopy(patch['$setOnInsert'])
        return SimpleNamespace(matched_count=1)


def test_create_child_only_idempotent_no_generations_and_parent_unchanged():
    s=source();keys=[catalog(s)[0]['key']];_,view=preview(s,keys,FX,RATES,ENV);db=DB(s)
    a=asyncio.run(create(db,s,keys,view['previewId'],'owner'))
    b=asyncio.run(create(db,s,keys,view['previewId'],'owner'))
    assert a['id']==b['id'] and len(db.children)==1 and db.parent==s
    assert not a['generated'] and not a['mediaGenerated']
    assert all(q.get('_id')==a['id'] and set(patch)=={'$setOnInsert'} for q,patch in db.writes)


def test_stale_source_or_preview_blocks_creation():
    s=source();keys=[catalog(s)[0]['key']];_,view=preview(s,keys,FX,RATES,ENV);db=DB(s)
    db.parent['updatedAt']='changed'
    with pytest.raises(HTTPException):asyncio.run(create(db,s,keys,view['previewId'],'owner'))
    assert not db.writes
    with pytest.raises(HTTPException):asyncio.run(create(DB(s),s,keys,'old','owner'))


def test_scope_changes_block_and_no_pilot_of_pilot():
    child,_=scoped(source(),[catalog(source())[0]['key']])
    with pytest.raises(ValueError):scoped(child,child['pilot']['moduleKeys'])
    child['structure']['modules'].append(source()['structure']['modules'][1])
    with pytest.raises(ValueError):assert_scope(child)


def approval(child):
    e=estimate(child,FX,RATES,ENV)
    return {'id':'approval','revision':storyboard_revision(child),'estimate':e,'ceilingBrl':e['storyboard']['brl']}


def test_no_storyboard_without_explicit_approval_or_second_consumption():
    child,_=scoped(source(),[catalog(source())[0]['key']]);child['id']='child'
    db=SimpleNamespace(agent_sessions=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1))))
    with pytest.raises(HTTPException):asyncio.run(consume_storyboard(db,child,'owner'))
    db.agent_sessions.update_one.assert_not_awaited()
    child['pilotStoryboardApproval']=approval(child)
    asyncio.run(consume_storyboard(db,child,'owner'))
    assert child['pilotStoryboardApproval']['consumedAt']
    with pytest.raises(HTTPException):asyncio.run(consume_storyboard(db,child,'owner'))
    assert db.agent_sessions.update_one.await_count==1


def test_pilot_llm_single_dispatch_no_retry_or_unapproved_model(monkeypatch):
    from emergentintegrations.llm.chat import LlmChat,UserMessage
    child,_=scoped(source(),[catalog(source())[0]['key']]);a=approval(child);events=[]
    budget=PilotTextBudget(a,events.append)
    completion=AsyncMock(return_value=SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='ok'))]))
    monkeypatch.setitem(sys.modules,'litellm',SimpleNamespace(acompletion=completion))
    monkeypatch.setenv('OPENAI_API_KEY','test-not-a-key')
    token=active_pilot_budget.set(budget)
    try:
        chat=LlmChat('test','pilot_story_b0_r0','system').with_model('openai','gpt-4o').with_params(max_tokens=100)
        assert asyncio.run(chat.send_message(UserMessage(text='Teste')))== 'ok'
        retry=LlmChat('test','pilot_story_b0_r1','system').with_model('openai','gpt-4o')
        with pytest.raises(ValueError):asyncio.run(retry.send_message(UserMessage(text='Teste')))
    finally:active_pilot_budget.reset(token)
    assert completion.await_count==1 and len(events)==1
    assert completion.call_args.kwargs['num_retries']==0


def test_budget_persistence_failure_and_oversized_prompt_do_not_send():
    child,_=scoped(source(),[catalog(source())[0]['key']]);a=approval(child)
    budget=PilotTextBudget(a,lambda e:(_ for _ in ()).throw(RuntimeError('DB unavailable')))
    with pytest.raises(RuntimeError):budget.reserve('op','openai','gpt-4o',[{'content':'test'}],100)
    budget=PilotTextBudget(a,lambda e:None)
    with pytest.raises(ValueError):budget.reserve('op','other','wrong',[{'content':'test'}],100)
    assert not budget.operations


def test_didactic_subset_covers_only_selected_originals_and_keeps_full_parent():
    from test_didactic_structuring import session
    from services.didactic_structuring import validate,build_storyboard
    s=session();s.update(id='didactic',userId='owner',step='structured');before=copy.deepcopy(s)
    child,_=scoped(s,[catalog(s)[0]['key']])
    child['storyboard']=build_storyboard(child['structure'],child['didacticSources'],child['documentExtraction']['assetProjectId'])
    validate(child);assert s==before


@pytest.mark.asyncio
async def test_storyboard_scope_blocks_expansion_before_provider(monkeypatch):
    from services import ai_agent,storytelling
    child,_=scoped(source(),[catalog(source())[0]['key']])
    def expand(structure,config):
        structure=copy.deepcopy(structure)
        structure['modules'][0]['slides'].append({'id':'unapproved','type':'content'})
        return structure
    monkeypatch.setattr(storytelling,'plan_storytelling',expand)
    paid=AsyncMock();monkeypatch.setattr(ai_agent,'_new_chat',paid)
    with pytest.raises(ValueError,match='selecionados'):
        await ai_agent.generate_storyboard('pilot',child['contentText'],child['structure'],child['config'],pilot_scope=child['pilot'])
    paid.assert_not_called()
