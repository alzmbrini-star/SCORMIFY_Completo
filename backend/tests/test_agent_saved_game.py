import copy
from unittest.mock import AsyncMock
import pytest
from services.agent_saved_game import proposal
from services.agent_generation_budget import PaidPlan,active_budget
from services import ai_agent
from test_agent_unified_budget import prepared

def storyboard():
    questions=[{'text':'Pergunta salva '+str(i),'alternatives':[{'text':'Fato','isCorrect':True},{'text':'Suposição','isCorrect':False}],
                'explanation':'Explicação salva '+str(i),'difficulty':i+1} for i in range(3)]
    return {'slides':[{'type':'game','title':'Jogo','moduleName':'Pessoal','elements':[{'type':'html','htmlContent':'<p>Planejamento, não jogo final.</p>'}]},
                      {'type':'quiz','moduleName':'Pessoal','title':'Quiz pessoal','quizQuestions':questions},
                      {'type':'quiz','moduleName':'Outro','quizQuestions':[{'text':'NUNCA USAR','alternatives':[]}]}]}

def test_reuse_is_exact_same_module_and_does_not_mutate_original():
    sb=storyboard();before=copy.deepcopy(sb);p=proposal(sb)
    assert sb==before and len(p)==1 and len(p[0]['questions'])==3
    assert all(q['correctAnswer']=='0' and q['alternatives'][0]['text']=='Fato' for q in p[0]['questions'])
    assert [q['explanation'] for q in p[0]['questions']]==['Explicação salva '+str(i) for i in range(3)]
    assert 'NUNCA USAR' not in str(p)
    sb['slides'][1]['moduleName']='Outro'
    with pytest.raises(ValueError,match='mesmo módulo'):proposal(sb)

@pytest.mark.asyncio
async def test_explicit_recovery_builds_only_three_saved_questions_and_no_paid_sends(monkeypatch):
    sb=storyboard();sb['slides'].pop();before=copy.deepcopy(sb)
    _,approval=prepared();p=proposal(sb);records=[]
    manifest={'reuseSavedQuizQuestions':True,'savedGameProposal':p}
    no_calls=AsyncMock(side_effect=AssertionError('No paid question creation'))
    monkeypatch.setattr(ai_agent,'_generate_course_game_questions',no_calls)
    budget=PaidPlan(approval,records.append,recovery=manifest)
    assert PaidPlan(approval,records.append,recovery={'savedGameProposal':p}).saved_game_questions=={}
    token=active_budget.set(budget)
    try:result=await ai_agent.generate_course_from_storyboard('local',sb,{},project_id='local',media_config={'0':{'type':'none'},'1':{'type':'none'}})
    finally:active_budget.reset(token)
    markup=result['slides'][0]['elements'][0]['htmlContent']
    assert all('Pergunta salva '+str(i) in markup for i in range(3))
    assert 'Ignorar o contexto e decidir por intuição' not in markup
    assert 'Na rodada' not in markup and sb==before and records==[]
    no_calls.assert_not_awaited()
