import asyncio,base64,copy,json,re,zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
from services import ai_agent,comic_course
from services.comic_generation import preflight,normalize_response,inspect_flashcard_envelope
from services.didactic_structuring import digest
from services.storyboard_jobs import acquire_run,BatchStore
from tests.test_storyboard_recovery import Database
from tests.test_comic_course import lesson
from tests.test_generated_assessment_types import raw_questions


def cards(count=6):
    return {'kind':'cards','title':'Revisão','intro':'Recupere o conceito antes de revelar.',
        'items':[{'front':f'Como aplicar o conceito {i}?','back':f'O conceito {i} pede buscar contexto, verificar a informação e combinar a próxima ação.'} for i in range(count)]}


def plan():
    source='Observar é diferente de atribuir intenção. Busque contexto antes de concluir; combine um prazo claro e confirme o entendimento.'
    rows=[{'id':'c1','title':'Contexto','type':'content','sourceRequired':True,'sourceExcerpt':source},
          {'id':'c2','title':'Acordo','type':'content','sourceRequired':True,'sourceExcerpt':source},
          {'id':'f','title':'Revisão','type':'flashcard','purpose':'Revisar o conceito','sourceExcerpt':source},
          {'id':'q','title':'Quiz tradicional','type':'quiz','sourceExcerpt':source},
          {'id':'s','title':'Cenário de diálogo','type':'scenario','sourceExcerpt':source},
          {'id':'a','title':'Avaliação ilustrada','type':'interactive_assessment','sourceExcerpt':source,
           'assessmentRequest':{'questionCount':3,'images':True,'adaptiveMode':True}}]
    return source,{'title':'HQ offline','totalSlides':6,'modules':[{'title':'Empatia','slides':rows}]},


def one_panel():
    value=lesson();value['panels']=[dict(copy.deepcopy(value['panels'][0]),
        dialogues=[copy.deepcopy(p['dialogues'][0]) for p in value['panels']])]
    return value


def response_for(source):
    value=copy.deepcopy(source)
    value['elements']=[{'type':'text','content':'<p>'+('Buscar contexto permite verificar o que aconteceu e combinar um prazo sem atribuir uma intenção não confirmada. '*5)+'</p>'}]
    value['quizQuestions']=[]
    if source['type']=='content':value['comicLesson']=one_panel() if source['id']=='c1' else lesson()
    elif source['type']=='flashcard':value.update(resourceLayout=cards(),elements=[])
    elif source['type']=='quiz':
        value['quizQuestions']=[{'text':f'Como aplicar a observação no caso {level}?','type':'multiple_choice',
            'alternatives':[{'text':'Buscar contexto','isCorrect':True},{'text':'Atribuir intenção','isCorrect':False}],
            'explanation':'A informação precisa ser verificada antes da conclusão.','difficulty':level,
            'learningObjective':'Distinguir fato e interpretação','reinforcement':'Pergunte antes de concluir.'} for level in (1,2,3)]
    elif source['type']=='scenario':
        value['elements']=[{'type':'scenario','scenarioTheme':'Combinar um prazo','scenarioObjectives':'Ouvir e negociar','scenarioAudience':'Equipe'}]
    return value


@pytest.mark.parametrize('patch',[
 {'contentMode':'faithful'},{'contentMode':'didactic_structuring'},{'slideLayouts':{'0':'split'}},
 {'lessonBlockSuggestions':True},{'comicOptions':{'characters':[]}}])
@pytest.mark.asyncio
async def test_incompatible_hq_fails_before_any_chat_or_candidate_write(monkeypatch,patch):
    text,structure=plan();chat=Mock(side_effect=AssertionError('No provider may be initialized'))
    monkeypatch.setattr(ai_agent,'_new_chat',chat)
    with pytest.raises(ValueError):
        await ai_agent.generate_storyboard('offline',text,structure,{'visualCourseMode':'comic_course',**patch},
            pilot_scope={'structureHash':digest(structure),'slideIds':[s['id'] for s in structure['modules'][0]['slides']]})
    chat.assert_not_called()


def test_normalization_preserves_every_written_field_and_does_not_invent_panels():
    raw=response_for({'id':'c1','title':'Contexto','type':'content'});before=copy.deepcopy(raw)
    fixed=normalize_response([raw],[{'id':'c1','type':'content'}],{'visualCourseMode':'comic_course'})[0]
    assert raw==before and len(fixed['comicLesson']['panels'])==2
    assert [d for p in fixed['comicLesson']['panels'] for d in p['dialogues']]==raw['comicLesson']['panels'][0]['dialogues']
    restored=copy.deepcopy(fixed);restored.pop('comicNormalization');restored['comicLesson']=raw['comicLesson'];assert restored==raw
    with pytest.raises(ValueError):normalize_response([raw],[{'id':'c1','type':'content'}],{'visualCourseMode':'comic_course'},False)
    raw['comicLesson']['panels'][0]['dialogues'].pop()
    with pytest.raises(ValueError):normalize_response([raw],[{'id':'c1','type':'content'}],{'visualCourseMode':'comic_course'})


@pytest.mark.parametrize('mode',['one','duplicate','legacy','wrong_type'])
def test_flashcards_cannot_claim_missing_cards_or_change_declared_type(mode):
    raw={'id':'f','type':'flashcard','resourceLayout':cards(1 if mode=='one' else 6)}
    if mode=='duplicate':raw['resourceLayout']['items'][-1]=copy.deepcopy(raw['resourceLayout']['items'][0])
    if mode=='legacy':raw.pop('resourceLayout');raw['elements']=[{'type':'html','htmlContent':'<div class="front">Um cartão</div><div class="back">Uma resposta</div>'}]
    if mode=='wrong_type':raw['type']='content'
    with pytest.raises(ValueError):normalize_response([raw],[{'id':'f','title':'Revisão','type':'flashcard'}],{'visualCourseMode':'comic_course'})


def test_preview_of_flashcards_in_alternate_envelopes_keeps_the_six_received_pairs():
    source={'id':'f','type':'flashcard','title':'Revisão'}
    direct=cards()
    wrapped={**source,'resourceLayout':direct}
    config={'visualCourseMode':'comic_course'}
    for response in (direct,{'resourceLayout':direct},[wrapped],{'slide':wrapped},{'slides':wrapped}):
        result=inspect_flashcard_envelope(json.dumps(response),source,config)
        assert result['deck']==direct and result['readOnly'] and not result['generated'] and not result['applied']
    for response in ({'slides':[]},[wrapped,wrapped],{'slide':{**wrapped,'id':'other'}},
                     {**direct,'title':'Outro slide'},cards(5),{'slides':'Texto sem cartões'}):
        with pytest.raises(ValueError):inspect_flashcard_envelope(json.dumps(response),source,config)
    with pytest.raises(ValueError):inspect_flashcard_envelope(json.dumps(direct)[:-1],source,config)


@pytest.mark.asyncio
async def test_full_hq_flow_storyboard_approval_saved_media_course_html_scorm_and_cache(monkeypatch,tmp_path):
    text,structure=plan();config={'title':'HQ offline','visualCourseMode':'comic_course','adaptiveAssessments':True}
    before_structure=copy.deepcopy(structure);prompts=[]
    assessment_questions=raw_questions()[:3]
    for level,q in enumerate(assessment_questions,1):q['difficulty']=level
    class Chat:
        async def send_message(self,message):
            prompts.append(message.text)
            if 'Etapa: assessment.' in message.text:
                return json.dumps({'title':'Avaliação ilustrada','instructions':'Leia o caso e responda.',
                    'questions':dict(zip(('easy','intermediate','advanced'),assessment_questions))})
            if message.text.startswith('REVISÃO POR FLASHCARDS'):
                return json.dumps({'slides':[response_for(structure['modules'][0]['slides'][2])]})
            requested=json.loads(message.text.split('Slides a gerar: ',1)[1].split('\n',1)[0])
            return json.dumps({'slides':[response_for(s) for s in requested]})
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:Chat())
    db=Database();run=acquire_run(db,'offline',digest(structure));store=BatchStore(db,'offline',run)
    scope={'structureHash':digest(structure),'slideIds':[s['id'] for s in structure['modules'][0]['slides']]}
    storyboard=await ai_agent.generate_storyboard('offline',text,structure,config,checkpoint_store=store,pilot_scope=scope)
    assert structure==before_structure and [s['id'] for s in storyboard['slides']]==scope['slideIds']
    assert len(prompts)==4 and len(storyboard['slides'][0]['comicLesson']['panels'])==2
    assert storyboard['slides'][0]['comicNormalization']['aiCalls']==0
    assert len(storyboard['slides'][2]['resourceLayout']['items'])==6
    assert {q['type'] for q in storyboard['slides'][-1]['assessmentActivity']['questions']}=={'single_choice','multiple_choice','ordering'}
    assert {int(q['difficulty']) for q in storyboard['slides'][-1]['assessmentActivity']['questions']}=={1,2,3}
    assert 'CURSO EM QUADRINHOS' in prompts[0]
    assert all('CURSO EM QUADRINHOS' not in p for p in prompts[1:])
    assert 'sem desenhar HTML' in prompts[1] and 'Gere um documento HTML COMPLETO' not in prompts[1]
    assert all(not ('CURSO EM QUADRINHOS' in p and 'CONTRATO DE LAYOUT DOS RECURSOS' in p) for p in prompts)
    candidates=[d for k,d in db.agent_storyboard_batches.docs.items() if k.endswith(':candidate')]
    first=json.loads(candidates[0]['response'])['slides'][0]
    assert len(first['comicLesson']['panels'])==1 and 'comicNormalization' not in first
    preserved=copy.deepcopy(db.agent_storyboard_batches.docs)
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:pytest.fail('Recovery must not initialize a provider'))
    recovered=await ai_agent.generate_storyboard('offline',text,structure,config,checkpoint_store=store,pilot_scope=scope,reuse_only=True)
    assert recovered==storyboard and db.agent_storyboard_batches.docs==preserved
    media={str(i):{'type':'none'} for i in range(6)}
    session={'config':config,'storyboard':storyboard,'mediaConfig':media}
    with pytest.raises(ValueError):comic_course.check_approval(session)
    session['comicApproval']={'revision':comic_course.revision(session)}
    with pytest.raises(ValueError,match='orçamento'):comic_course.check_approval(session)
    session['generationBudgetApproval']={'id':'fake-local-approval'};comic_course.check_approval(session)
    # Reuse a fully local scenario fixture: no text/image generation or real DB.
    from services.agent_generation_recovery import scenario_request
    scenario={'id':'scenario-local','project_id':'hq-offline','title':'Prazo combinado',
        'config':scenario_request(storyboard['slides'][4],config,'Empatia'),
        'nodes':[{'id':'start','type':'content','title':'Conversa','content':'Qual o contexto?','choices':[]}], 'start_node_id':'start'}
    from routes import agent
    fake_db=SimpleNamespace(scenarios=SimpleNamespace(find=Mock(return_value=[copy.deepcopy(scenario)])))
    monkeypatch.setattr(agent,'_get_bg_db',lambda:fake_db)
    monkeypatch.setattr(ai_agent,'_get_motor_db',AsyncMock(return_value=None))
    monkeypatch.setattr(ai_agent,'_fetch_stock_image',AsyncMock(side_effect=AssertionError('No image calls')))
    from services.agent_generation_budget import active_budget
    snapshot=copy.deepcopy(storyboard);token=active_budget.set(SimpleNamespace(recovering=True))
    try:course=await ai_agent.generate_course_from_storyboard('offline',storyboard,config,project_id='hq-offline',media_config=media)
    finally:active_budget.reset(token)
    assert storyboard==snapshot and len(course['slides'])==6
    assert all(s['autoAdvance'] is False for s in course['slides'][:2])
    assert course['slides'][4]['elements'][0]['scenarioData']['id']=='scenario-local'
    assert len(course['quizQuestions'])==3 and all(q['points']==1 for q in course['quizQuestions'])
    assert len(course['slides'][5]['elements'][0]['assessmentConfig']['questions'])==3
    assert 'flashcard-visual-v2' in course['slides'][2]['elements'][0]['htmlContent']
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    project={'id':'hq-offline','name':'HQ offline','enableVlibras':False,'course':course};before=copy.deepcopy(project)
    assets=tmp_path/'assets';assets.mkdir()
    exported=await generate_standalone_html(project,str(assets),questions=course['quizQuestions'])
    docs=[base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',exported)]
    assert any('comic-reader-v4' in d and 'id="feedback"' in d and 'hidden' in d for d in docs)
    archive=export_scorm_package(Project(**project),str(tmp_path/'storage'),str(tmp_path/'exports'),questions=course['quizQuestions'])
    with zipfile.ZipFile(archive) as z:
        data=json.loads(z.read('course.json'));assert len(data['slides'])==6 and 'imsmanifest.xml' in z.namelist()
        assert any(e['type']=='quiz' for e in data['slides'][3]['elements'])
        assert data['slides'][4]['elements'][0]['scenarioData']['id']=='scenario-local'
    assert project==before
    ai_agent._fetch_stock_image.assert_not_called()


@pytest.mark.asyncio
async def test_dedicated_assessment_saves_invalid_raw_once_and_recovers_without_provider(monkeypatch):
    text,full=plan();source=full['modules'][0]['slides'][-1]
    structure={'modules':[{'title':'Empatia','slides':[source]}]};config={'visualCourseMode':'comic_course','adaptiveAssessments':True}
    scope={'structureHash':digest(structure),'slideIds':['a']}
    invalid=json.dumps({'title':'Avaliação','instructions':'Leia.','questions':[]})
    chat=SimpleNamespace(send_message=AsyncMock(return_value=invalid));monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:chat)
    store=SimpleNamespace(load=AsyncMock(return_value=None),load_candidate=AsyncMock(return_value=None),save_candidate=AsyncMock(),save=AsyncMock())
    with pytest.raises(RuntimeError):await ai_agent.generate_storyboard('offline',text,structure,config,checkpoint_store=store,pilot_scope=scope,partial_fragment=True)
    chat.send_message.assert_awaited_once();assert store.save_candidate.call_args.args[2]==invalid;store.save.assert_not_called()
    questions=raw_questions()[:3]
    for level,q in enumerate(questions,1):q['difficulty']=level
    saved=json.dumps({'title':'Avaliação','instructions':'Leia.','questions':questions})
    store.load_candidate.return_value=saved;store.save_candidate.reset_mock()
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:pytest.fail('No provider during saved response recovery'))
    result=await ai_agent.generate_storyboard('offline',text,structure,config,checkpoint_store=store,pilot_scope=scope,partial_fragment=True,reuse_only=True)
    assert len(result['slides'][0]['assessmentActivity']['questions'])==3
    store.save_candidate.assert_not_called();store.save.assert_awaited_once()


@pytest.mark.asyncio
async def test_guided_candidate_is_recovered_without_initializing_chat(monkeypatch):
    from services.guided_path import plan_guided_path
    from tests.test_guided_path import structure as guided_structure
    full=plan_guided_path(guided_structure(),{})
    source=next(s for s in full['modules'][0]['slides'] if s.get('guidedRequest')=='practice')
    structure={'modules':[{'title':'Planejamento','slides':[source]}],'guidedPath':full['guidedPath']}
    raw=json.dumps({'title':source['title'],'instructions':'Organize as etapas da atividade.',
        'cards':[{'front':'Quando preparar?','back':'Antes de executar.'},{'front':'Quando conferir?','back':'Depois de executar.'}],
        'activity':{'type':'ordering','items':['Preparar','Executar','Conferir'],'feedback':'Prepare antes e confira depois.'}})
    before=copy.deepcopy(structure)
    store=SimpleNamespace(load=AsyncMock(return_value=None),load_candidate=AsyncMock(return_value=raw),save_candidate=AsyncMock(),save=AsyncMock())
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:pytest.fail('Saved guided response must not initialize a provider'))
    result=await ai_agent.generate_storyboard('offline','Preparar, executar e conferir.',structure,{},checkpoint_store=store,reuse_only=True,
        pilot_scope={'structureHash':digest(structure),'slideIds':[source['id']]},partial_fragment=True)
    assert result['slides'][0]['guidedActivity']['activity']['items']==['Preparar','Executar','Conferir']
    assert structure==before
    store.save.assert_awaited_once();store.save_candidate.assert_not_called()


@pytest.mark.parametrize('mode',['missing','extra','invalid_level'])
def test_adaptive_object_never_fabricates_missing_questions_or_levels(mode):
    from services.guided_path import validate_activity
    questions=raw_questions()[:3]
    for level,q in enumerate(questions,1):q['difficulty']=level
    obj=dict(zip(('easy','intermediate','advanced'),questions))
    if mode=='missing':obj.pop('advanced')
    if mode=='extra':obj['extra']=copy.deepcopy(questions[0])
    if mode=='invalid_level':obj['advanced']['difficulty']=2
    with pytest.raises(ValueError):validate_activity({'title':'Avaliação','instructions':'Responda.','questions':obj},
        {'id':'a','title':'Avaliação','guidedRequest':'assessment','guidedUnitId':'u'},
        {'units':[{'id':'u'}],'questionsPerUnit':3,'adaptiveMode':True,'variedQuestionTypes':True})
