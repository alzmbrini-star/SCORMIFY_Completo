import asyncio
import copy
import json
import zipfile
from unittest.mock import AsyncMock

import pytest
from services.generated_assessment_types import normalise_question, validate_variety
from services.guided_path import text, validate_activity
from services.agent_assessments import generate_assessment, render_assessment, reusable_assessment


def raw_questions():
    base={'title':'Prática','prompt':'Aplique o procedimento ensinado.','explanation':'A resposta usa os critérios da fonte.',
          'difficulty':2,'learningObjective':'Procedimento','reinforcement':'Confira os critérios antes de responder.'}
    return [{**base,'type':'single_choice','options':['Conferir','Ignorar'],'correct':0},
            {**base,'type':'multiple_choice','options':['Conferir','Registrar','Ignorar'],'correctIndices':[0,1]},
            {**base,'type':'ordering','items':['Conferir','Executar','Registrar'],'correctOrder':[0,1,2]},
            {**base,'type':'categorization','targets':['Antes','Depois'],'items':['Conferir','Registrar'],'itemTargets':[0,1]}]


def spec():
    raw={'title':'Avaliação variada','instructions':'Aplique a fonte.','questions':raw_questions()}
    path={'units':[{'id':'u','title':'Unidade'}],'questionsPerUnit':4,'assessmentImages':True,'variedQuestionTypes':True}
    return validate_activity(raw,{'id':'new','title':'Teste','guidedUnitId':'u','guidedRequest':'assessment'},path)


def test_preserves_all_four_question_types_and_real_answer_keys():
    raw=raw_questions();before=copy.deepcopy(raw)
    result=spec()['questions']
    assert [q['type'] for q in result]==['single_choice','multiple_choice','ordering','categorization']
    assert [o['isCorrect'] for o in result[1]['options']]==[True,True,False]
    assert result[2]['correctOrder']==['item_0','item_1','item_2']
    assert [i['correctTarget'] for i in result[3]['items']]==['target_0','target_1']
    assert all(q['points']==1 and q['media'] is None for q in result)
    assert raw==before


@pytest.mark.parametrize('index,patch',[
 (0,{'correct':True}),(0,{'correct':5}),(1,{'correctIndices':[0]}),(1,{'correctIndices':[0,0]}),
 (1,{'correctIndices':[0,1,2]}),(1,{'correctIndices':[0,True]}),(2,{'correctOrder':[0,1]}),
 (2,{'correctOrder':[0,1,1]}),(2,{'correctOrder':[0,1,9]}),(3,{'itemTargets':[0]}),
 (3,{'itemTargets':[0,9]}),(3,{'itemTargets':[0,0]}),(3,{'targets':['Igual','Igual']}),(0,{'type':'essay'})])
def test_invalid_keys_or_unsupported_types_never_silently_become_single_choice(index,patch):
    with pytest.raises(ValueError):normalise_question({**raw_questions()[index],**patch},'id',text)


@pytest.mark.asyncio
async def test_new_illustrated_generation_requests_variety_in_same_call():
    ask=AsyncMock(return_value={'title':'Avaliação','instructions':'Responda.','questions':raw_questions()})
    result=await generate_assessment({'id':'a','title':'Curso'},'Fonte: preparação, execução e registro.',ask,{'questionCount':4,'images':True})
    ask.assert_awaited_once()
    assert '[VARIED_ASSESSMENT_TYPES]' in ask.call_args.args[1]
    assert {q['type'] for q in result['questions']}=={'single_choice','multiple_choice','ordering','categorization'}


@pytest.mark.asyncio
async def test_uniform_generation_fails_inside_single_approved_attempt_without_media_calls():
    from services.agent_generation_budget import active_budget
    token=active_budget.set(object())
    ask=AsyncMock(return_value={'title':'Avaliação','instructions':'Responda.','questions':[raw_questions()[0]]*3})
    try:
        with pytest.raises(ValueError,match='dois tipos'):
            await generate_assessment({'id':'a','title':'Curso'},'Fonte',ask,{'questionCount':3,'images':True})
    finally:active_budget.reset(token)
    ask.assert_awaited_once()


def test_legacy_single_question_and_saved_uniform_assessment_are_not_regenerated():
    legacy={k:v for k,v in raw_questions()[0].items() if k!='type'}
    assert normalise_question(legacy,'old',text)['type']=='single_choice'
    validate_variety([{'type':'single_choice'}],True)
    saved={'questions':[{'type':'single_choice'}]*3};before=copy.deepcopy(saved)
    assert reusable_assessment(saved,{'questionCount':3,'images':True})
    assert saved==before
    from services.assessment_formats import native_quiz
    with pytest.raises(ValueError,match='Quiz tradicional'):
        native_quiz({'title':'Sem conversão indevida','questions':spec()['questions']})


def test_adaptive_structured_format_accepts_other_types_without_changing_legacy_contract():
    from services.agent_generation_budget import adaptive_response_format
    old=adaptive_response_format()['json_schema']['schema']['properties']['questions']['properties']['easy']
    new=adaptive_response_format(True)['json_schema']['schema']['properties']['questions']['properties']['easy']
    assert 'type' not in old['properties'] and old['properties']['options']['minItems']==2
    assert set(new['properties']['type']['enum'])=={'single_choice','multiple_choice','ordering','categorization'}
    assert {'correctIndices','correctOrder','itemTargets','items','targets'}<=set(new['required'])
    assert new['properties']['difficulty']['enum']==[1]


def test_render_and_offline_html_scorm_preserve_mixed_types_images_and_original_course(tmp_path):
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from models import Project
    activity=spec()
    for q in activity['questions']:
        q['media']={'kind':'image','url':'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6HAAAAABJRU5ErkJggg==','name':'Apoio'}
    element=render_assessment(activity)
    project={'id':'mixed-types','name':'Teste local','enableVlibras':False,'course':{'metadata':{'title':'Teste local'},'slides':[{'id':'s','title':'Avaliação','elements':[element],'width':1920,'height':820,'duration':120}]}}
    before=copy.deepcopy(project)
    html=asyncio.run(generate_standalone_html(project,str(tmp_path)))
    assert all(kind in html for kind in ('single_choice','multiple_choice','ordering','categorization'))
    assert 'assessment-data' in element['htmlContent']
    package=export_scorm_package(Project(**project),str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(package) as archive:
        course=json.loads(archive.read('course.json'))
        questions=course['slides'][0]['elements'][0]['assessmentConfig']['questions']
        assert [q['type'] for q in questions]==[q['type'] for q in activity['questions']]
        assert all(q['media']['kind']=='image' for q in questions)
        assert questions[2]['correctOrder']==['item_0','item_1','item_2']
    assert project==before


def test_tutor_explains_new_types_review_costs_and_no_saved_course_conversion():
    from services.creator_guide import topics_for
    topic=next(t for t in topics_for({'role':'editor'}) if t['id']=='assessment')
    content=' '.join(topic['steps'])
    for part in ['múltipla seleção','ordenação de etapas','classificação em categorias','Storyboard','nem aumenta o orçamento','não são convertidos']:
        assert part in content


@pytest.mark.asyncio
async def test_budgeted_adaptive_mixed_schema_keeps_single_send_and_existing_ceiling(monkeypatch):
    import httpx
    from test_agent_generation_budget import prepared
    from services.agent_generation_budget import PaidPlan
    sent=[]
    _,approval=prepared()
    plan=PaidPlan(approval,lambda event:None)
    output={'title':'Prova','instructions':'Responda.','questions':dict(zip(('easy','intermediate','advanced'),raw_questions()[:3]))}
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def post(self,url,**kwargs):
            sent.append(kwargs['json'])
            return httpx.Response(200,request=httpx.Request('POST',url),json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]})
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    monkeypatch.setenv('OPENAI_API_KEY','test-only')
    monkeypatch.setenv('OPENAI_TEXT_MODEL','gpt-4o')
    result=json.loads(await plan.chat('assessment_text','JSON only','[ADAPTIVE_THREE_LEVEL_SCHEMA] [VARIED_ASSESSMENT_TYPES]'))
    assert len(sent)==1 and len(result['questions'])==3
    assert sent[0]['max_tokens']==6000
    fields=sent[0]['response_format']['json_schema']['schema']['properties']['questions']['properties']['easy']['properties']
    assert fields['type']['enum']==['single_choice','multiple_choice','ordering','categorization']
    assert plan.counts['assessment_text']==1
