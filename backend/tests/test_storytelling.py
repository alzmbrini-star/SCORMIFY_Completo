import copy
import json
from pathlib import Path
import pytest
from services.storytelling import instructions,plan_storytelling

def structure():
    return {'courseTitle':'Finanças','modules':[{'title':'Orçamento','slides':[
        {'id':'c','type':'content','title':'Orçamento','sourceRefs':['SRC001.I001'],'sourceExcerpt':'Conferir receitas e despesas.'},
        {'id':'p','type':'content','sourceImageOnly':True,'sourceImage':{'filename':'capture.png'}},
        {'id':'q','type':'quiz','quizQuestions':[{'id':'original','correct':1}]},
        {'id':'a','type':'interactive_assessment','assessmentRequest':{'images':True,'questionCount':3,'adaptiveMode':True}},
        {'id':'s','type':'scenario','nodes':[{'id':'n','choices':[{'id':'x','next_node_id':'end'}]}]}]}]}

def test_opt_in_preserves_default_and_all_authored_assessment_data():
    raw=structure();original=copy.deepcopy(raw)
    assert plan_storytelling(raw,{}) is raw and instructions({})==''
    result=plan_storytelling(raw,{'narrativeMode':'storytelling'})
    assert raw==original and result is not raw
    for old,new in zip(raw['modules'][0]['slides'],result['modules'][0]['slides']):
        assert {k:v for k,v in new.items() if k!='storytelling'}==old
    assert 'storytelling' not in result['modules'][0]['slides'][1]
    assert plan_storytelling(result,{'narrativeMode':'storytelling'})==result
    text=instructions({'narrativeMode':'storytelling'},result['storytellingPlan'],result['modules'][0]['slides'])
    for phrase in ['Quiz tradicional','Avaliações interativas com imagens','Cenários de decisão','sourceRefs','ficção','gabarito','níveis variados']:
        assert phrase in text

def test_visual_journey_cast_is_reused_instead_of_competing_stories():
    raw={**structure(),'visualStoryBible':{'setting':'Fábrica','cast':['Marina, camisa azul','Rafael, camisa cinza']}}
    result=plan_storytelling(raw,{'narrativeMode':'storytelling','visualCourseMode':'illustrated_journey'})
    assert [p['name'] for p in result['storytellingPlan']['cast']]==['Marina','Rafael']
    assert result['storytellingPlan']['context']=='Fábrica'

@pytest.mark.asyncio
async def test_real_storyboard_teaching_path_receives_story_and_preserves_source(monkeypatch):
    from services import ai_agent
    from services.source_coverage import ensure_coverage
    source='Unidade 1 Orçamento\n\nConferir receitas e despesas antes de decidir quais gastos reduzir.'
    raw=ensure_coverage({'modules':[]},source);before=copy.deepcopy(raw);prompts=[]
    body='<h2>Orçamento</h2><p>Situação ilustrativa: Alex e Dani organizam as contas. '+('Conferir receitas e despesas ajuda a planejar gastos e tomar decisões com cuidado. '*8)+'</p>'
    class Chat:
        async def send_message(self,message):
            prompts.append(message.text)
            batch=json.loads(message.text.split('Slides a gerar: ',1)[1].split('\n',1)[0])
            return json.dumps({'slides':[dict(s,elements=[{'type':'text','content':body}]) for s in batch]})
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:Chat())
    result=await ai_agent.generate_storyboard('story-test',source,raw,{'narrativeMode':'storytelling','title':'Finanças'})
    assert raw==before and result['storytellingPlan']['fictional']
    assert len(result['slides'])==sum(len(m['slides']) for m in raw['modules'])
    assert all('STORYTELLING PEDAGÓGICO' in p and 'Conferir receitas e despesas' in p for p in prompts)
    assert all(s.get('storytelling') for s in result['slides'])
    assert all('Situação ilustrativa' in s['elements'][0]['content'] for s in result['slides'])

@pytest.mark.asyncio
async def test_story_failure_does_not_silently_claim_a_generic_storyboard(monkeypatch):
    from services import ai_agent
    from services.source_coverage import ensure_coverage
    source='Unidade 1 Orçamento\n\nConferir receitas e despesas.'
    class Chat:
        async def send_message(self,message):return '{"slides":[]}'
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:Chat())
    async def no_sleep(*a):pass
    monkeypatch.setattr(ai_agent.asyncio,'sleep',no_sleep)
    with pytest.raises(ai_agent.StoryboardActivityError,match='lote narrativo'):
        await ai_agent.generate_storyboard('story-fail',source,ensure_coverage({'modules':[]},source),{'narrativeMode':'storytelling'})

@pytest.mark.parametrize('mode',['standard','illustrated_journey','guided_practice_project'])
def test_structure_planner_keeps_modes_and_distinct_assessments(mode):
    from services.ai_agent import _premiumize_course_structure
    config={'title':'Finanças','visualCourseMode':mode,'narrativeMode':'storytelling',
            'resourceBalance':'media','enabledResources':{'quiz':True,'scenario':True,'interactive_assessment':True}}
    result=_premiumize_course_structure(copy.deepcopy(structure()),config)
    assert result['storytellingPlan']['fictional']
    if mode!='guided_practice_project':
        slides=result['modules'][0]['slides']
        assert all(any(s['id']==ident for s in slides) for ident in ['q','a','s'])
        assert next(s for s in slides if s['id']=='q')['quizQuestions'][0]['correct']==1

def test_guide_and_api_contract_are_explicit():
    from services.creator_guide import GUIDE
    guide=next(e for e in GUIDE if e['id']=='storytelling')
    assert guide['target']=='agent' and '1.500' in ' '.join(guide['steps'])
    root=Path(__file__).resolve().parents[1]
    api=(root/'routes/agent.py').read_text(encoding='utf-8')
    assert "narrativeMode: Literal['standard','storytelling']" in api
    assert "storytellingContext: str = Field(default='', max_length=1500)" in api

def test_api_validates_mode_context_and_checkpoint_is_scoped_to_story_choice():
    from routes.agent import AgentConfigUpdate
    from pydantic import ValidationError
    from services.storyboard_jobs import input_fingerprint
    assert AgentConfigUpdate().narrativeMode=='standard'
    for bad in [{'narrativeMode':'other'},{'storytellingContext':'x'*1501}]:
        with pytest.raises(ValidationError):AgentConfigUpdate(**bad)
    base=input_fingerprint('Fonte',structure(),{})
    assert base!=input_fingerprint('Fonte',structure(),{'narrativeMode':'storytelling'})

@pytest.mark.asyncio
@pytest.mark.parametrize('template',[False,True])
async def test_both_structure_generation_paths_receive_storytelling(monkeypatch,template):
    from services import ai_agent
    prompts=[]
    class Chat:
        async def send_message(self,message):
            prompts.append(message.text)
            return json.dumps(structure())
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:Chat())
    config={'title':'Finanças','narrativeMode':'storytelling','resourceBalance':'baixa','enabledResources':{}}
    source='Unidade 1 Orçamento\n\nConferir receitas e despesas.'
    if template:
        result=await ai_agent.generate_structure_from_template('story-structure',source,config,ai_agent.COURSE_TEMPLATES[0]['id'])
    else:result=await ai_agent.generate_structure('story-structure',source,config)
    assert result['storytellingPlan']['fictional']
    assert all('STORYTELLING PEDAGÓGICO' in p and 'Conferir receitas e despesas' in p for p in prompts)
