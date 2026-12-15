"""Synthetic-only budget tests; no network, media, or private narration text."""
import copy
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from decimal import Decimal
import pytest
from services.agent_generation_budget import PaidPlan,revision,persist_reservation,reservation_update,active_budget
from services.agent_narration import plan
from services.agent_remaining_cost import quote,configured_rates
from test_agent_saved_narration import course


def prepared():
    session=course()
    session['mediaConfig']={str(i):{'type':'ai_image' if i in (0,2,4,6,9,12) else 'none'} for i in range(15)}
    q=quote(session,{'available':True,'rate':5.7407},configured_rates({'OPENAI_API_KEY':'test-only'}))
    approval={'id':'approval','approvedBy':'owner','revision':revision(session),'quote':q,'ceilingBrl':4.41,
              'ledgerVersion':2,'consumedAt':'test','reservedMicroUsd':0,'operationIds':[],
              'ledgerCalls':dict.fromkeys(('image','scenario_text','assessment_text','narration_character'),0),
              'ledgerUnits':dict.fromkeys(('image','scenario_text','assessment_text','narration_character'),0)}
    session.update(userId='owner',generationBudgetApproval=approval,generationPaidOperations=[])
    return session,approval


class AtomicSessions:
    """Small atomic conditional-update fake that enforces all ledger clauses."""
    def __init__(self,session):self.value=copy.deepcopy(session);self.lock=threading.Lock()
    def update_one(self,query,update):
        with self.lock:
            def get(path):
                value=self.value
                for part in path.split('.'):
                    if not isinstance(value,dict) or part not in value:return None
                    value=value[part]
                return value
            for path,expected in query.items():
                value=get(path)
                if isinstance(expected,dict) and any(k.startswith('$') for k in expected):
                    if '$exists' in expected and (value is not None)!=expected['$exists']:return SimpleNamespace(matched_count=0)
                    if '$ne' in expected and (expected['$ne'] in value if isinstance(value,list) else value==expected['$ne']):return SimpleNamespace(matched_count=0)
                    if '$lte' in expected and (value is None or value>expected['$lte']):return SimpleNamespace(matched_count=0)
                elif value!=expected:return SimpleNamespace(matched_count=0)
            for op,entries in update.items():
                for path,value in entries.items():
                    target=self.value;parts=path.split('.')
                    for part in parts[:-1]:target=target[part]
                    if op=='$inc':target[parts[-1]]+=value
                    elif op=='$push':target[parts[-1]].append(copy.deepcopy(value))
            return SimpleNamespace(matched_count=1)


def test_images_scenario_and_ten_audios_share_exact_reference_ceiling():
    session,approval=prepared();before=copy.deepcopy(session)
    db=SimpleNamespace(agent_sessions=AtomicSessions(session))
    record=lambda event:persist_reservation(db,session['id'],approval,event)
    media=PaidPlan(approval,record)
    for _ in range(7):media.reserve('image')
    media.reserve('scenario_text')
    # The audio thread/restart reconstructs the same consumed balance, not zero.
    audio=PaidPlan(approval,record,previous=db.agent_sessions.value['generationPaidOperations'])
    tasks=plan(session['storyboard'],session['config'],session['mediaConfig'])
    for task in tasks:audio.narration({**task,'slideId':'target-'+str(task['sourceIndex'])})
    ledger=db.agent_sessions.value['generationBudgetApproval']
    assert ledger['ledgerUnits']['narration_character']==4004
    assert ledger['reservedMicroUsd']==767320
    assert Decimal(ledger['reservedMicroUsd'])/1000000*Decimal('5.7407')<=Decimal('4.41')
    assert len(ledger['operationIds'])==18 and len(set(ledger['operationIds']))==18
    assert session==before
    with pytest.raises(ValueError):audio.narration({**tasks[0],'slideId':'target-0'})
    assert len(db.agent_sessions.value['generationPaidOperations'])==18


def test_concurrent_duplicate_reservation_can_only_claim_once():
    session,approval=prepared();db=SimpleNamespace(agent_sessions=AtomicSessions(session))
    event={'kind':'image','ordinal':1,'units':1,'reservedUsd':.051}
    def reserve(_):
        try:persist_reservation(db,session['id'],approval,event);return True
        except ValueError:return False
    with ThreadPoolExecutor(max_workers=8) as pool:assert sum(pool.map(reserve,range(20)))==1
    assert db.agent_sessions.value['generationBudgetApproval']['reservedMicroUsd']==51000


def test_persistent_ceiling_blocks_even_when_local_worker_starts_empty():
    session,approval=prepared();session['generationBudgetApproval']['reservedMicroUsd']=760000
    db=SimpleNamespace(agent_sessions=AtomicSessions(session))
    local=PaidPlan(approval,lambda event:persist_reservation(db,session['id'],approval,event))
    with pytest.raises(ValueError):local.reserve('image')
    assert local.blocked and db.agent_sessions.value['generationPaidOperations']==[]


def test_narration_changes_rejected_before_any_reservation():
    session,approval=prepared();records=[];budget=PaidPlan(approval,records.append)
    task={**plan(session['storyboard'],session['config'])[0],'slideId':'target'}
    for change in ({'text':'modified'},{'modelId':'other'},{'sourceIndex':1}):
        with pytest.raises(ValueError):budget.narration({**task,**change})
    assert records==[]
    approval['ledgerVersion']=1
    with pytest.raises(ValueError):budget.narration(task)


def test_atomic_query_checks_owner_revision_source_and_quantities():
    session,approval=prepared();event={'kind':'image','ordinal':1,'units':1}
    source={k:session[k] for k in ('config','storyboard','mediaConfig')}
    query,update=reservation_update(session['id'],approval,event,source)
    assert query['userId']=='owner' and query['generationBudgetApproval.revision']==revision(session)
    assert all(query[k]==session[k] for k in source)
    assert query['generationBudgetApproval.ledgerCalls.image']==0
    assert query['generationBudgetApproval.ledgerUnits.image']=={'$lte':6}
    for units in (0,-1,True,8):
        with pytest.raises(ValueError):reservation_update(session['id'],approval,{**event,'units':units})
    changed=copy.deepcopy(session);changed['config']['narrationVoiceId']='other'
    db=SimpleNamespace(agent_sessions=AtomicSessions(changed))
    with pytest.raises(ValueError):persist_reservation(db,session['id'],approval,event,source)


@pytest.mark.asyncio
async def test_shared_media_plan_blocks_unquoted_chat_before_provider(monkeypatch):
    from emergentintegrations.llm.chat import LlmChat,UserMessage
    session,approval=prepared();token=active_budget.set(PaidPlan(approval,lambda e:None))
    try:
        with pytest.raises(ValueError,match='fora do plano'):
            await LlmChat(api_key='fake',session_id='s',system_message='test')._completion(UserMessage(text='not budgeted'))
    finally:active_budget.reset(token)


@pytest.mark.asyncio
async def test_media_only_compilation_reuses_saved_game_and_case_without_new_questions(monkeypatch):
    from services import ai_agent
    from unittest.mock import AsyncMock
    _,approval=prepared();records=[]
    game={'type':'game','title':'Jogo salvo','moduleName':'Módulo','elements':[]}
    questions=[{'id':'saved-question-'+str(i),'question':'Pergunta preservada '+str(i),
                'alternatives':[{'id':'A','text':'Fato'},{'id':'B','text':'Suposição'}],
                'correctAnswer':'A','explanation':'Feedback salvo.'} for i in range(6)]
    game['elements']=[{'type':'html','htmlContent':ai_agent._build_game_fallback_html(game,questions)}]
    case={'type':'case_study','title':'Caso salvo','elements':[]}
    case['elements']=[{'type':'html','htmlContent':ai_agent._build_case_study_fallback_html(case)}]
    sb={'slides':[game,case]};before=copy.deepcopy(sb)
    monkeypatch.setattr(ai_agent,'_generate_course_game_questions',AsyncMock(side_effect=AssertionError('No new questions')))
    monkeypatch.setattr(ai_agent,'_resilient_send',AsyncMock(side_effect=AssertionError('No new text')))
    token=active_budget.set(PaidPlan(approval,records.append))
    try:
        result=await ai_agent.generate_course_from_storyboard('synthetic',sb,{},project_id='synthetic',media_config={'0':{'type':'none'},'1':{'type':'none'}})
    finally:active_budget.reset(token)
    assert len(result['slides'])==2 and sb==before and records==[]
    assert 'saved-question-0' in result['slides'][0]['elements'][0]['htmlContent']
    saved_logic=case['elements'][0]['htmlContent'].split('<script>')[1].split('</script>')[0]
    assert saved_logic in result['slides'][1]['elements'][0]['htmlContent']
    ai_agent._generate_course_game_questions.assert_not_awaited()
    ai_agent._resilient_send.assert_not_awaited()


def test_recovery_discloses_and_reserves_unsent_narration_in_same_ceiling():
    from test_agent_generation_recovery import fixture
    from services.agent_generation_recovery import verify_checkpoint
    s,p,assets,scenarios,builder=fixture()
    s['config'].update(narrationEnabled=True,narrationVoiceId='saved')
    s['storyboard']['slides'][0]['narrationScript']='a'*4004
    q=quote(s,{'available':True,'rate':5.6853},configured_rates({'OPENAI_API_KEY':'fake'}))
    s['generationBudgetApproval'].update(quote=q,revision=revision(s),ceilingBrl=10)
    check=verify_checkpoint(s,p,assets,scenarios,builder)
    assert check['available'] and check['pendingNarrationCharacters']==4004
    assert check['remainingEstimatedBrl']>4
    s['generationPaidOperations'].append({'kind':'narration_character','ordinal':1,'units':4004,'reservedUsd':.32032})
    assert not verify_checkpoint(s,p,assets,scenarios,builder)['available']
