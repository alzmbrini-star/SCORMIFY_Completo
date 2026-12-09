import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
import pytest
from fastapi import HTTPException
from services.agent_block_motion import make_plan,review,approved_settings,apply_to_course
from services.astryx_agent import build_elements

CONFIG={'lessonBlockSuggestions':True,'designTemplateId':'astryx','title':'Empatia'}
SOURCE={'slides':[{'id':'s1','type':'content','title':'Escuta ativa','elements':[{'type':'text','content':'<h2>Observe antes de julgar</h2><p>Alex recebeu uma mensagem curta e decidiu fazer uma pergunta aberta para entender a situação de Dani. A resposta mostrou uma urgência de trabalho que ele não conhecia.</p><p>Confirme o que entendeu e respeite o tempo do colega.</p>'}]},
 {'id':'s2','type':'content','title':'Etapas da conversa','elements':[{'type':'text','content':'<h2>Escute, pergunte e valide</h2><p>Faça perguntas abertas antes de tirar conclusões e confirme os próximos passos.</p>'}]},
 {'id':'q','type':'quiz','quizQuestions':[{'prompt':'Pergunta original','correctAnswer':'Ouvir'}],'elements':[{'type':'text','content':'<p>Questão original</p>'}]}]}
USER={'user_id':'u','roles':['editor']}
def database():return SimpleNamespace(agent_sessions=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1))))
def session():return {'id':'s','step':'storyboarded','projectId':None,'config':copy.deepcopy(CONFIG),'storyboard':copy.deepcopy(SOURCE)}

def test_suggestions_are_deterministic_opt_in_and_protect_all_activities():
    before=copy.deepcopy(SOURCE);a=make_plan(SOURCE,CONFIG);b=make_plan(SOURCE,CONFIG)
    assert a['settings']==b['settings'] and a['revision']==b['revision'] and len(a['rows'])==2
    assert a['settings'][1]['direction']=='up'
    assert all(.2<=r['duration']<=3 and 0<=r['stagger']<=1.5 for r in a['settings'])
    assert SOURCE==before
    for kind in ('quiz','scenario','interactive_assessment','game','simulator','case_study','avatar_scene'):
        s=copy.deepcopy(SOURCE);s['slides'][1]['type']=kind;assert len(make_plan(s,CONFIG)['rows'])==1
    with pytest.raises(ValueError):make_plan(SOURCE,{**CONFIG,'designTemplateId':'other'})
    assert approved_settings({'config':{}}) is None

@pytest.mark.parametrize('override',[[{'index':2,'direction':'up','duration':1,'stagger':.3}],[{'index':0,'direction':'up','duration':True,'stagger':.3}],[{'index':0,'direction':'up','duration':4,'stagger':.3}],[{'index':0,'direction':'bad','duration':1,'stagger':.3}]])
def test_bad_overrides_never_change_storyboard(override):
    before=copy.deepcopy(SOURCE)
    with pytest.raises((ValueError,TypeError)):make_plan(SOURCE,CONFIG,override)
    assert SOURCE==before

@pytest.mark.asyncio
async def test_preview_confirmation_stale_cancelled_scope_and_no_course_writes():
    s=session();db=database();before=copy.deepcopy(s)
    prepared=await review(db,s,USER,{'action':'prepare'})
    assert s==before and len(prepared['rows'])==2
    query,update=db.agent_sessions.update_one.call_args.args
    assert query['projectId'] is None and set(update['$set'])=={'lessonBlockProposal','lessonBlockApproval'}
    s.update(update['$set'])
    with pytest.raises(ValueError):approved_settings(s)
    with pytest.raises(HTTPException):await review(db,s,USER,{'action':'confirm','proposalId':prepared['id'],'confirm':False})
    await review(db,s,USER,{'action':'confirm','proposalId':prepared['id'],'confirm':True})
    s.update(db.agent_sessions.update_one.call_args.args[1]['$set']);assert approved_settings(s)==prepared['settings']
    s['config']['narrationEnabled']=True;assert approved_settings(s)==prepared['settings']
    s['storyboard']['slides'][0]['title']='Changed'
    with pytest.raises(ValueError):approved_settings(s)
    with pytest.raises(HTTPException):await review(db,s,USER,{'action':'confirm','proposalId':prepared['id'],'confirm':True})
    s['projectId']='existing-course'
    with pytest.raises(HTTPException):await review(db,s,USER,{'action':'prepare'})

@pytest.mark.asyncio
async def test_permission_and_concurrent_revision_guard():
    s=session();db=database()
    with pytest.raises(HTTPException) as err:await review(db,s,{'user_id':'reader','roles':['viewer']},{'action':'prepare'})
    assert err.value.status_code==403
    db.agent_sessions.update_one.return_value.matched_count=0
    with pytest.raises(HTTPException) as err:await review(db,s,USER,{'action':'prepare'})
    assert err.value.status_code==409

@pytest.mark.asyncio
async def test_course_generation_is_blocked_before_claim_without_approval():
    from routes import agent
    s=session();db=database()
    with patch.object(agent,'db',db),patch.object(agent,'_owned_diagnostic_session',AsyncMock(return_value=s)):
        with pytest.raises(HTTPException) as err:await agent.agent_generate_course('s',None,USER)
    assert err.value.status_code==409;db.agent_sessions.update_one.assert_not_awaited()

@pytest.mark.asyncio
async def test_real_builder_uses_approved_settings_with_stable_source_mapping_and_preserves_original():
    from services.ai_agent import generate_course_from_storyboard
    data={'slides':copy.deepcopy(SOURCE['slides'][:2])};before=copy.deepcopy(data)
    choices=make_plan(data,CONFIG)['settings'];choices[0].update(direction='right',duration=2,stagger=.6)
    result=await generate_course_from_storyboard('qa-local',data,CONFIG,design_template_id='astryx',lesson_block_plan=choices)
    assert data==before and len(result['slides'])==2
    for i,s in enumerate(result['slides']):
        block=next(e['lessonBlockMotion'] for e in s['elements'] if e.get('lessonBlockMotion'))
        assert block['direction']==choices[i]['direction'] and block['duration']==choices[i]['duration'] and block['stagger']==choices[i]['stagger']
    with pytest.raises(ValueError):await generate_course_from_storyboard('qa',data,CONFIG,design_template_id='astryx')

def test_apply_excludes_interactions_and_keeps_content_media_and_custom_motion():
    s=copy.deepcopy(SOURCE['slides'][0]);s['elements']=build_elements(s,{})
    q={'id':'q','elements':[{'type':'quiz','questions':[1]},copy.deepcopy(s['elements'][0])]}
    custom=copy.deepcopy(s);custom['id']='custom';custom['elements'][0]['timelineMotion']={'version':1,'entrance':'right','emphasis':'pulse'}
    original=[s,q,custom];before=copy.deepcopy(original)
    result=apply_to_course(original,{'s1':0,'q':0,'custom':0},[{'index':0,'direction':'left','duration':2,'stagger':.6}])
    assert result[1:]==before[1:] and original==before
    assert result[0]['elements'][0]['lessonBlockMotion']['duration']==2

@pytest.mark.asyncio
async def test_discard_and_presentation_changes_invalidate_approval_without_touching_courses():
    from routes.agent import AgentConfigUpdate
    assert AgentConfigUpdate().lessonBlockSuggestions is False
    assert AgentConfigUpdate(designTemplateId='astryx').designTemplateId=='astryx'
    with pytest.raises(ValueError):AgentConfigUpdate(lessonBlockSuggestions='yes')
    s=session();db=database();p=await review(db,s,USER,{'action':'prepare'});s.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
    await review(db,s,USER,{'action':'confirm','confirm':True,'proposalId':p['id']});s.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
    before=copy.deepcopy(s)
    s['config']['didacticVisualStyle']='expressive';s['config']['didacticHighlights']=True
    with pytest.raises(ValueError):approved_settings(s)
    s=before
    await review(db,s,USER,{'action':'cancel','proposalId':p['id']});s.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
    assert s['storyboard']==SOURCE and s['projectId'] is None
    with pytest.raises(ValueError):approved_settings(s)

@pytest.mark.asyncio
async def test_inserted_journey_is_not_assigned_unreviewed_motion():
    from services.ai_agent import generate_course_from_storyboard
    source=copy.deepcopy(SOURCE);source['slides']=source['slides'][:2]
    source['slides'][0].update(type='title',moduleName='Introdução');source['slides'][1]['moduleName']='Prática'
    choices=make_plan(source,CONFIG)['settings']
    result=await generate_course_from_storyboard('qa',source,CONFIG,design_template_id='astryx',lesson_block_plan=choices)
    assert len(result['slides'])==3
    assert not any(e.get('lessonBlockMotion') for e in result['slides'][1]['elements'])
    assert any(e.get('lessonBlockMotion') for e in result['slides'][0]['elements'])
    assert any(e.get('lessonBlockMotion') for e in result['slides'][2]['elements'])
