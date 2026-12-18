import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import pytest
from fastapi import HTTPException
from services.practice_pauses import validate, prompt, plan, approved, review, apply, document, course_plan, install_host

SPEC={'kind':'choice','prompt':'Qual frase descreve uma observação?','options':['Dani não se importa.','Dani respondeu depois vejo.','Dani é desatenta.'],'correct':1,'feedback':'Relatar a resposta é observar. Atribuir uma intenção sem confirmação é julgar.'}
SOURCE={'slides':[{'id':'s1','type':'content','moduleName':'Observação e julgamento','title':'Observe antes de julgar','elements':[{'type':'text','content':'<h2>Observe</h2><p>Descreva o que aconteceu sem atribuir intenções. Faça perguntas antes de julgar e ouça o interlocutor.</p>'}],'practicePause':SPEC}, {'id':'q','type':'quiz','quizQuestions':[{'prompt':'Original','correctAnswer':'A'}],'elements':[]}]}
USER={'user_id':'u','roles':['editor']}
def session():return {'id':'session','projectId':None,'step':'storyboarded','config':{'practicePauses':True},'storyboard':copy.deepcopy(SOURCE)}
def database():return SimpleNamespace(agent_sessions=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1))))


@pytest.mark.asyncio
async def test_exclude_keeps_storyboard_proposals_parent_and_unused_budget_exact():
    s=session();s.update(userId='u',pilot={'parentSessionId':'original'},practicePauseProposal={'id':'saved'},practicePauseApproval={'old':'preserved'},
        generationBudgetApproval={'ceilingBrl':23.98,'reservedMicroUsd':0,'operationIds':[],'ledgerCalls':{'image':0}},
        moduleAssessmentBindings={'revision':'preserved'})
    before=copy.deepcopy(s);db=database()
    result=await review(db,s,USER,{'action':'exclude','confirmExclude':True})
    assert result['excluded'] and result['aiCalls']==0 and result['generated'] is False
    assert result['config']=={**s['config'],'practicePauses':False} and result['preservedSlides']==2 and s==before
    match,update=db.agent_sessions.update_one.call_args.args
    assert match['storyboard']==s['storyboard'] and match['config']==s['config']
    assert match['generationBudgetApproval']==s['generationBudgetApproval']
    assert set(update['$set'])=={'config.practicePauses','practicePauseExclusion'}
    assert update['$set']['config.practicePauses'] is False and update['$set']['practicePauseExclusion']['userId']=='u'


@pytest.mark.asyncio
@pytest.mark.parametrize('blocked',['unconfirmed','project','step','consumed','reserved','operation','ledger','paid','conflict','viewer'])
async def test_exclude_blocks_unsafe_or_concurrent_production_without_clearing_costs(blocked):
    s=session();db=database();data={'action':'exclude','confirmExclude':True};user=USER
    if blocked=='unconfirmed':data['confirmExclude']=False
    if blocked=='project':s['projectId']='existing-course'
    if blocked=='step':s['step']='generating_course'
    if blocked in ('consumed','reserved','operation','ledger'):
        s['generationBudgetApproval']={
            'consumed':{'consumedAt':'now'},'reserved':{'reservedMicroUsd':1},
            'operation':{'operationIds':['sent']},'ledger':{'ledgerCalls':{'image':1}}}[blocked]
    if blocked=='paid':s['generationPaidOperations']=[{'kind':'image'}]
    if blocked=='conflict':db.agent_sessions.update_one.return_value.matched_count=0
    if blocked=='viewer':user={'user_id':'u','roles':['viewer']}
    before=copy.deepcopy(s)
    with pytest.raises(HTTPException):await review(db,s,user,data)
    if blocked!='conflict':db.agent_sessions.update_one.assert_not_awaited()
    assert s==before

def test_opt_in_prompt_and_protected_source_and_validation():
    before=copy.deepcopy(SOURCE)
    assert not prompt({}) and 'practicePause' in prompt({'practicePauses':True})
    rows=plan(SOURCE);assert len(rows)==1 and SOURCE==before
    assert approved({'config':{}}) is None
    for kind in ('quiz','scenario','game','simulator','case_study','interactive_assessment','title','summary'):
        s=copy.deepcopy(SOURCE);s['slides'][0]['type']=kind
        with pytest.raises(ValueError):plan(s)
    for bad in ({**SPEC,'correct':True},{**SPEC,'correct':99},{**SPEC,'feedback':''},{**SPEC,'options':['x','x']},{**SPEC,'kind':'unknown'},{**SPEC,'kind':'order','correct':[0,0,2]}):
        with pytest.raises(ValueError):validate(bad)
    assert validate({**SPEC,'kind':'order','correct':[2,0,1]})['correct']==[2,0,1]
    assert validate({**SPEC,'kind':'true_false','options':['Verdadeiro','Falso'],'correct':0})

@pytest.mark.asyncio
async def test_prepare_confirm_cancel_stale_expired_and_existing_course_guards():
    s=session();db=database();before=copy.deepcopy(s)
    p=await review(db,s,USER,{'action':'prepare'});assert s==before
    assert len(p['rows'])==len(p['previews'])==1
    assert set(db.agent_sessions.update_one.call_args.args[1]['$set'])=={'practicePauseProposal','practicePauseApproval'}
    s.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
    with pytest.raises(ValueError):approved(s)
    with pytest.raises(HTTPException):await review(db,s,USER,{'action':'confirm','proposalId':p['id'],'confirm':False})
    await review(db,s,USER,{'action':'confirm','proposalId':p['id'],'confirm':True});s.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
    assert approved(s)==p['rows'];s['config']['narrationEnabled']=True;assert approved(s)==p['rows']
    s['storyboard']['slides'][0]['title']='Changed'
    with pytest.raises(ValueError):approved(s)
    with pytest.raises(HTTPException):await review(db,s,USER,{'action':'confirm','proposalId':p['id'],'confirm':True})
    for user in ({'user_id':'u','roles':['viewer']},{'roles':['editor']}):
        with pytest.raises(HTTPException):await review(db,session(),user,{'action':'prepare'})
    s=session();s['projectId']='existing'
    with pytest.raises(HTTPException):await review(db,s,USER,{'action':'prepare'})
    s=session();db=database();p=await review(db,s,USER,{'action':'prepare'});s.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
    await review(db,s,USER,{'action':'cancel','proposalId':p['id']});s.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
    with pytest.raises(ValueError):approved(s)
    db.agent_sessions.update_one.return_value.matched_count=0
    with pytest.raises(HTTPException) as err:await review(db,session(),USER,{'action':'prepare'})
    assert err.value.status_code==409

def test_insert_preserves_all_original_fields_questions_images_and_order():
    slides=[{'id':'s1','title':'Conceito','order':0,'width':960,'height':540,'elements':[{'id':'e','type':'image','src':'assets/original.png','timelineMotion':{'version':1,'entrance':'left'}}]}, {'id':'q','order':1,'elements':[{'id':'q1','type':'quiz','questions':[{'correct':2}]}]}]
    before=copy.deepcopy(slides);out=apply(slides,{'s1':0,'q':1},plan(SOURCE),'course')
    assert slides==before and out[0]==before[0]
    assert {k:v for k,v in out[2].items() if k!='order'}=={k:v for k,v in before[1].items() if k!='order'}
    assert len(out)==4 and out[1]['contentType']=='practice_pause' and out[-1]['elements'][0]['practicePause']['kind']=='summary'
    assert out[1]['elements'][0]['practicePause']['correct']==1
    assert apply(slides,{},None,'x') is slides
    with pytest.raises(ValueError):apply(slides,{},plan(SOURCE),'x')
    markup=document({**SPEC,'id':'x','topic':'</script><script>alert(1)</script>'})
    assert '"topic": "</script>' not in markup and '\\u003c/script>' in markup

@pytest.mark.asyncio
async def test_generation_guard_blocks_before_claim_and_builder_uses_approved_rows():
    from routes import agent
    from services.ai_agent import generate_course_from_storyboard
    s=session();db=database()
    with patch.object(agent,'db',db),patch.object(agent,'_owned_diagnostic_session',AsyncMock(return_value=s)):
        with pytest.raises(HTTPException) as err:await agent.agent_generate_course('session',None,USER)
        assert err.value.status_code==409;db.agent_sessions.update_one.assert_not_awaited()
    with pytest.raises(ValueError):await generate_course_from_storyboard('qa',SOURCE,s['config'])
    data={'slides':copy.deepcopy(SOURCE['slides'][:1])};before=copy.deepcopy(data)
    result=await generate_course_from_storyboard('qa',data,s['config'],media_config={'0':{'type':'none'}},practice_pause_plan=plan(data))
    assert data==before and len(result['slides'])==3 and result['quizQuestions']==[]

@pytest.mark.asyncio
async def test_html_stream_single_page_and_scorm_host_keep_same_plan_and_source(tmp_path,monkeypatch):
    from services.html_exporter import generate_standalone_html
    from services.html_exporter import generate_html_template
    from services.single_page_exporter import generate_single_page_html
    from services.streaming_html import JsonArraySpool
    course={'metadata':{'title':'Empatia · QA local'},'slides':apply([{'id':'s1','title':'Conceito','width':960,'height':540,'duration':5,'elements':[{'id':'e','type':'text','content':'Descreva fatos antes de atribuir intenções.'}]}],{'s1':0},plan(SOURCE),'qa-local')}
    p={'id':'qa-local','enableVlibras':False,'course':course};before=copy.deepcopy(p)
    assert generate_html_template('Empatia QA',copy.deepcopy(course),960,540,enable_vlibras=False).count('id="practice-plan"')==1
    monkeypatch.setattr(JsonArraySpool,'__iter__',lambda _:(_ for _ in ()).throw(AssertionError('Do not iterate spool')),raising=False)
    target=tmp_path/'practice.html';await generate_standalone_html(p,str(tmp_path),output_path=str(target))
    page=target.read_text(encoding='utf-8')
    assert page.count('id="practice-plan"')==1 and 'scormify-practice-answer' in page and p==before
    data=json.JSONDecoder().raw_decode(page.split('var courseData = ',1)[1])[0]
    assert course_plan(data)==course_plan(course)
    single=generate_single_page_html(p,str(tmp_path),'')
    assert single.count('id="practice-plan"')==1 and 'scormify-practice-answer' in single
    from services.scorm_exporter import export_scorm_package
    from models import Project
    import zipfile
    model=Project(**{**p,'name':'Empatia QA'});expected=model.model_dump()
    archive=export_scorm_package(model,str(tmp_path),str(tmp_path/'scorm'))
    with zipfile.ZipFile(archive) as package:
        scorm=package.read('index.html').decode('utf-8');saved=json.loads(package.read('course.json'))
        assert scorm.count('id="practice-plan"')==1 and 'scormify-practice-answer' in scorm
        assert course_plan(saved)==course_plan(expected['course'])
    assert model.model_dump()==expected and p==before

def test_tutor_and_runtime_copies_are_exact():
    from services.creator_guide import GUIDE
    guide=' '.join(next(e for e in GUIDE if e['id']=='practice-pauses')['steps'])
    for phrase in ('PRIMEIRA tentativa','RESPONDIDAS','cmi.suspend_data','não gera imagens','Sem respostas','Vídeo não coleta'):
        assert phrase in guide
    root=Path(__file__).resolve().parents[2]
    assert (root/'backend/services/export_assets/practice-host.js').read_bytes()==(root/'frontend/src/utils/practiceHost.js').read_bytes()
