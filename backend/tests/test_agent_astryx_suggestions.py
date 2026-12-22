import ast
import asyncio
import base64
import copy
import json
import re
import zipfile
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException,Request
from services.agent_astryx_suggestions import SuggestionRequest,StaleReview,approved_config,review
from services.slide_layouts import apply_agent,check_agent_approval


def slide(title,body='<p>Explicação original.</p>',kind='content',**other):
    return {'title':title,'type':kind,'elements':[{'type':'text','content':body}],**other}


def draft():
    return {
        'id':'draft','userId':'owner','step':'storyboard_ready',
        'config':{'designTemplateId':'astryx','title':'Curso de teste','unrelated':{'keep':True}},
        'storyboard':{'slides':[
            slide('Capa',kind='title'),
            slide('Sua jornada de aprendizagem','<ul><li>Módulo A</li><li>Módulo B</li><li>Módulo C</li><li>Módulo D</li></ul>'),
            slide('Como conduzir uma conversa','<ol><li>Descreva</li><li>Escute</li><li>Combine</li></ol>'),
            slide('Observação vs. Julgamento','<ul><li>Observação</li><li>Julgamento</li></ul>'),
            slide('Escuta ativa','<p>Primeiro ouça.</p><h3>Na prática</h3><p>Confirme o que entendeu.</p>'),
            slide('Duas orientações','<ul><li>A</li><li>B</li></ul>'),
            slide('Ilustração de apoio',imageDescription='Imagem prevista'),
            slide('Quiz',kind='quiz',quizQuestions=[{'text':'Intacto'}]),
            slide('Cenário',kind='scenario'),
            slide('Fonte original',didacticSourceBlocks=[{'text':'Original'}]),
            slide('Aula em vídeo'),
        ]},
        'mediaConfig':{'10':{'type':'heygen'}},
    }


def request_from(result,**values):
    args={'choices':result['choices'],'revision':result['revision'],'gradients':result['gradients'],
          'intensities':result['intensities']}
    return SuggestionRequest(**{**args,**values})


def test_recommendations_follow_structure_and_skip_protected_resources():
    session=draft(); before=copy.deepcopy(session)
    result,_=review(session,SuggestionRequest(slideId='1'))
    assert [r['recommended'] for r in result['rows']]==[
        'astryx-editorial','astryx-journey','astryx-diagram','astryx-comparison','astryx-example',
        'reading','split',None,None,None,None,
    ]
    assert result['slideId']=='1' and result['layoutCount']==7 and result['canConfirm']
    assert set(result['gradients'].values())=={None}
    docs=[base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',result['html'])]
    assert any('Módulo D' in doc and 'scormify-slide-layout-v1' in doc for doc in docs)
    assert all('scormify-astryx-gradient-v1' not in doc for doc in docs)
    assert session==before


def test_editing_one_slide_and_bulk_optional_gradients_affect_only_reviewable_slides():
    session=draft()
    initial,_=review(session,SuggestionRequest(),render=False)
    choices={**initial['choices'],'1':'reading','5':None}
    backgrounds={r['id']:r['suggestedGradient'] for r in initial['rows'] if r['options']}
    backgrounds['5']=None
    data=request_from(initial,choices=choices,gradients=backgrounds,slideId='1')
    revised,(layout_plan,gradient_plan,intensity_plan)=review(session,data,render=False)
    assert revised['fingerprint']!=initial['fingerprint']
    assert layout_plan['1']=='reading' and '5' not in layout_plan and '7' not in gradient_plan
    assert {k:v for k,v in gradient_plan.items() if k!='5'}=={k:v for k,v in backgrounds.items() if v}
    assert 'slideLayouts' not in session['config'] and 'astryxLayoutGradients' not in session['config']
    config,approval=approved_config(session,layout_plan,gradient_plan,intensity_plan)
    assert config['unrelated']==session['config']['unrelated']
    assert config['astryxLayoutGradients']==gradient_plan
    check_agent_approval({**session,'config':config,'slideLayoutApproval':approval})
    with pytest.raises(ValueError):check_agent_approval({**session,'config':config})


def test_refuses_stale_storyboard_mismatched_choices_invalid_override_or_gradient():
    session=draft()
    result,_=review(session,SuggestionRequest(),render=False)
    with pytest.raises(ValueError,match='incompatível'):
        review(session,request_from(result,choices={**result['choices'],'5':'astryx-diagram'}),render=False)
    with pytest.raises(StaleReview):
        review(session,request_from(result,gradients={**result['gradients'],'9':'iris'}),render=False)
    with pytest.raises(ValueError):
        request_from(result,gradients={'0':'url(https://example.invalid)'})
    session['mediaConfig']['1']={'type':'none'}
    with pytest.raises(StaleReview,match='mudou'):
        review(session,request_from(result),render=False)


def test_gradient_only_is_approved_and_preserves_original_rendering_except_background():
    from services.astryx_agent import build_elements,TEMPLATE
    session=draft()
    result,_=review(session,SuggestionRequest(),render=False)
    revised,(layouts,backgrounds,intensities)=review(session,request_from(result,choices=dict.fromkeys(result['choices']),
        gradients={**result['gradients'],'1':'safira'}),render=False)
    assert revised['canConfirm'] and not layouts and backgrounds=={'1':'safira'}
    lesson={'id':'lesson','contentType':'content','elements':build_elements(session['storyboard']['slides'][1],TEMPLATE['palette'])}
    quiz={'id':'quiz','contentType':'quiz','elements':[{'type':'quiz','quizQuestions':['Original']}]}
    before=copy.deepcopy(lesson)
    applied=apply_agent([lesson,quiz],{'lesson':1,'quiz':7},layouts,{**backgrounds,'7':'iris'})
    assert applied[1]==quiz and applied[0]['id']=='lesson' and lesson==before
    rendered=applied[0]['elements'][0]['htmlContent']
    assert 'scormify-astryx-gradient-v1' in rendered and 'linear-gradient' in rendered and 'Módulo D' in rendered
    assert apply_agent(applied,{'lesson':1,'quiz':7},layouts,backgrounds)==applied
    config,approval=approved_config(session,layouts,backgrounds,intensities)
    with pytest.raises(ValueError):check_agent_approval({**session,'config':config})
    check_agent_approval({**session,'config':config,'slideLayoutApproval':approval})


def test_route_only_stores_confirmed_css_choices_with_cas_and_ownership(monkeypatch):
    session=draft(); writes=[]; race=False
    async def owned(session_id,user):
        if user.get('user_id')!=session['userId']:raise HTTPException(404)
        return copy.deepcopy(session)
    async def update(guard,patch):
        if race:return SimpleNamespace(matched_count=0)
        assert guard['userId']=='owner' and guard['storyboard']==session['storyboard']
        assert guard['mediaConfig']==session['mediaConfig'] and guard['step']==session['step']
        writes.append(patch)
        return SimpleNamespace(matched_count=1)
    monkeypatch.setattr('routes.export._get_external_url',lambda request:'')
    ns={'db':SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update)),
        '_owned_diagnostic_session':owned,'SuggestionRequest':SuggestionRequest,'Request':Request,
        'HTTPException':HTTPException,'asyncio':asyncio,'datetime':datetime,'timezone':timezone}
    source=Path(__file__).resolve().parents[1]/'routes'/'agent.py'
    node=next(n for n in ast.parse(source.read_text(encoding='utf-8')).body
              if isinstance(n,ast.AsyncFunctionDef) and n.name=='agent_astryx_layout_suggestions')
    node.decorator_list=[];node.args.defaults=[ast.Constant(None),ast.Constant(None)]
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),str(source),'exec'),ns)
    route=ns[node.name]; owner={'user_id':'owner'}

    async def exercise():
        nonlocal race
        with pytest.raises(HTTPException) as missing:
            await route('draft','preview',SuggestionRequest(),{'user_id':'other'})
        assert missing.value.status_code==404
        result=await route('draft','preview',SuggestionRequest(),owner)
        assert not writes
        changed=request_from(result,gradients={**result['gradients'],'1':'iris'},
                             intensities={**result['intensities'],'1':'visible'})
        with pytest.raises(HTTPException):
            await route('draft','confirm',changed,owner)
        changed.confirm=True
        changed.fingerprint=result['fingerprint']
        with pytest.raises(HTTPException):
            await route('draft','confirm',changed,owner)
        reviewed=await route('draft','preview',changed,owner)
        assert not writes
        changed.fingerprint=reviewed['fingerprint']
        race=True
        with pytest.raises(HTTPException,match='rascunho mudou'):
            await route('draft','confirm',changed,owner)
        race=False
        response=await route('draft','confirm',changed,owner)
        assert response['config']['astryxLayoutGradients']=={'1':'iris'}
        assert response['config']['astryxGradientIntensities']=={'1':'visible'}
        assert response['config']['astryxGradientModel']=='dark-v1'
        assert len(writes)==1 and set(writes[0]['$set'])=={'updatedAt','config','slideLayoutApproval'}
    asyncio.run(exercise())


def test_tutor_retrieves_graded_optional_backgrounds_and_review():
    from services.creator_guide import search_topics,topics_for
    topics=topics_for({'role':'super_admin','permissions':{'agent':True}})
    results=search_topics('Como sugerir layouts e fundos em degradê Astryx por slide ou para todos no Storyboard?',topics)
    item=next(t for t in results if t['id']=='astryx-layout-suggestions')
    body=' '.join(item['steps'])
    for text in ('Sugerir layouts Astryx','Fundo deste slide','Fundos para todos os compatíveis','Confirmar escolhas',
                 'não consome créditos','Intensidade deste slide','Mais visível','Suave','cartões sólidos','sem ícones separados'):
        assert text in body


@pytest.mark.asyncio
async def test_automatic_module_map_is_reviewed_and_keeps_its_choice_in_course_and_both_exports(tmp_path,monkeypatch):
    from models import Project
    from services import ai_agent
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from services.slide_layouts import unpack
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:pytest.fail('Não pode chamar IA'))
    session=draft()
    names=['Observar','Escutar','Combinar']
    copy_text='<p>Leia o contexto antes de decidir o próximo passo e explique ao colega o motivo do combinado.</p>'
    session['storyboard']={'slides':[slide('Capa',kind='title',moduleName=names[0])]+[
        slide('Conceito · '+name,copy_text,moduleName=name) for name in names
    ]}
    session['mediaConfig']={str(i):{'type':'none'} for i in range(4)}
    original=copy.deepcopy(session['storyboard'])
    result,_=review(session,SuggestionRequest(slideId='journey'))
    assert result['slideId']=='journey' and result['rows'][1]['automatic']
    assert result['choices']['journey']=='astryx-journey'
    assert [row['id'] for row in result['rows']]==['0','journey','1','2','3']
    # Use the original layout and background outside the reviewed module map.
    data=request_from(result,choices={**dict.fromkeys(result['choices']),'journey':'astryx-journey'},
                      gradients={**result['gradients'],'journey':'oceano'},
                      intensities={**result['intensities'],'journey':'visible'})
    _,plans=review(session,data,render=False)
    config,approval=approved_config(session,*plans)
    check_agent_approval({**session,'config':config,'slideLayoutApproval':approval})
    compiled=await ai_agent.generate_course_from_storyboard('local-test',session['storyboard'],config,
        project_id='astryx-suggest-local',design_template_id='astryx',media_config=session['mediaConfig'])
    assert len(compiled['slides'])==5 and session['storyboard']==original
    journey=compiled['slides'][1]
    assert journey['title']=='Sua jornada de aprendizagem' and journey['presentationLayout']['resolved']=='astryx-journey'
    assert all(not s.get('presentationLayout') for i,s in enumerate(compiled['slides']) if i!=1)
    assert all(name in journey['elements'][0]['htmlContent'] for name in names)
    project={'id':'astryx-suggest-local','name':'Curso local','course':compiled,'enableVlibras':False}
    assets=tmp_path/project['id']/'assets'
    assets.mkdir(parents=True)
    html=await generate_standalone_html(project,str(assets))
    docs=[base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',html)]
    archive=export_scorm_package(Project(**project),str(tmp_path),str(tmp_path))
    with zipfile.ZipFile(archive) as package:
        scorm=json.loads(package.read('course.json'))
        scorm_docs=[unpack(s['elements'][0].get('htmlContent') or '')[0] for s in scorm['slides']]
    for documents in (docs,scorm_docs):
        selected=[d for d in documents if 'scormify-astryx-gradient-v1' in d]
        assert len(selected)==1 and 'scormify-slide-layout-v1' in selected[0]
        assert '#253840 3%,#345256 64%,#456a6b' in selected[0]
        assert 'counter(ax-dark-module,decimal-leading-zero)' in selected[0]


def test_intensities_bind_preview_to_exact_colored_slides_and_preserve_legacy_default():
    session=draft()
    session['config']['astryxLayoutGradients']={'0':'iris','1':'oceano'}
    original=copy.deepcopy(session)
    soft,_=review(session,SuggestionRequest(slideId='1'))
    assert soft['intensities']['1']=='soft'
    docs=lambda result:[base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',result['html'])]
    assert any('#131923 15%,#172128 74%,#192b30' in d for d in docs(soft))
    visible,plans=review(session,request_from(soft,slideId='1',intensities={**soft['intensities'],'1':'visible','2':'visible'}))
    assert visible['fingerprint']!=soft['fingerprint'] and plans[2]=={'1':'visible'}
    assert visible['intensities']['0']==visible['intensities']['2']=='soft'
    assert visible['gradients']==soft['gradients']
    assert any('#253840 3%,#345256 64%,#456a6b' in d for d in docs(visible))
    assert session==original
    with pytest.raises(StaleReview,match='intensidades'):
        review(session,request_from(soft,intensities={**soft['intensities'],'7':'visible'}),render=False)
    with pytest.raises(ValueError):
        request_from(soft,intensities={'1':'injetar-css'})


@pytest.mark.parametrize('color',['oceano','safira','iris'])
def test_dark_theme_uses_one_background_and_only_css_without_editing_the_lesson(color):
    from services.astryx_agent import build_elements,TEMPLATE
    from services.astryx_gradients import decorate,PALETTES
    slide_content=slide('Sua jornada de aprendizagem','<ol><li>Observar</li><li>Ouvir</li><li>Combinar</li></ol>')
    lesson=build_elements(slide_content,TEMPLATE['palette'])[0]['htmlContent']
    plain=decorate(lesson,color,'soft')
    visible=decorate(plain,color,'visible','astryx-journey')
    visual_style=re.search(r'<style id="scormify-astryx-gradient-v1">([\s\S]*?)</style>',visible)
    assert visible.count('id="scormify-astryx-gradient-v1"')==1 and visible.replace(visual_style[0],'')==lesson
    assert PALETTES[color][3] in plain and PALETTES[color][4] in visual_style[1]
    assert '--ax-surface:#222d3c' in visual_style[1] and 'content:none!important;display:none!important' in visual_style[1]
    assert 'counter(ax-dark-module,decimal-leading-zero)' in visual_style[1]
    assert 'counter(ax-dark-module,decimal-leading-zero)' not in plain
    assert decorate(visible,color,'visible','astryx-journey')==visible
    legacy=decorate(lesson,color,'visible','astryx-journey','legacy')
    assert 'var(--ax-grad-tint) 48%' in legacy and 'counter(ax-dark-module' not in legacy
