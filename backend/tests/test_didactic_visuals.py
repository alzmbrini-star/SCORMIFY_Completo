import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import pytest
from fastapi import HTTPException
from services.didactic_highlights import prepare_storyboard, storyboard_review_plan, config_revision, eligible
from services.didactic_visuals import CSS, TITLE_FONT, BODY_FONT

CONFIG={'didacticHighlights':True,'didacticVisualStyle':'expressive'}
SOURCE={'slides':[{'id':'s','type':'content','title':'Escuta ativa','elements':[
    {'id':'text','type':'text','content':'<h2>Escutar antes de julgar</h2><p>Use <strong>perguntas abertas</strong> e confirme sua compreensão com o colega. Este é um exemplo real de uma equipe que precisa resolver um conflito sem precipitar julgamentos.</p>','width':900,'height':500},
    {'id':'image','type':'image','src':'/original.png'}]},
    {'id':'quiz','type':'quiz','quizQuestions':[{'id':'q1','prompt':'O que fazer?','correctAnswer':'Ouvir'}],'elements':[{'type':'text','content':'<h2>Pergunta</h2><p>Responder</p>'}]}]}


def test_rich_storyboard_source_is_preserved_while_preview_has_full_new_style():
    before=copy.deepcopy(SOURCE)
    prepared=prepare_storyboard(SOURCE,CONFIG)
    assert SOURCE==before and prepared==prepare_storyboard(prepared,CONFIG)
    original=SOURCE['slides'][0]['elements'][0]
    actual=prepared['slides'][0]['elements'][0]
    assert {k:v for k,v in actual.items() if k!='didacticPreviewHtml'}==original
    assert CSS in actual['didacticPreviewHtml']
    assert prepared['slides'][0]['elements'][1]==SOURCE['slides'][0]['elements'][1]
    assert prepared['slides'][1]==SOURCE['slides'][1]
    items,plan=storyboard_review_plan(prepared,CONFIG)
    assert len(items)==len(plan['rows'])==1 and CSS in plan['rows'][0]['previewHtml']
    assert plan['rows'][0]['motion']['entrance']=='fade'
    assert plan['rows'][0]['motion']['duration']==.45


def test_native_title_and_html_use_same_safe_profile_without_remote_fonts():
    from services.didactic_highlights import changed_element
    native={'type':'text','content':'Prioridade','width':800,'height':120,'style':{'fontSize':24}}
    title=changed_element(native,role='title',visual='expressive')
    assert title['style']['fontFamily']==TITLE_FONT and title['style']['backgroundColor']=='#eaf2ff'
    callout=changed_element(native,role='callout',visual='expressive')
    assert callout['style']['fontFamily']==BODY_FONT and callout['style']['backgroundColor']=='#fff0c2'
    assert 'http' not in CSS and '@import' not in CSS and '@font-face' not in CSS
    assert native['style']=={'fontSize':24}


def test_opt_in_and_profile_change_require_new_approval_and_preserve_legacy_defaults():
    from routes.agent import AgentConfigUpdate
    assert AgentConfigUpdate().didacticVisualStyle=='classic'
    with pytest.raises(ValueError):AgentConfigUpdate(didacticVisualStyle='arbitrary-css')
    assert prepare_storyboard(SOURCE,{}) is SOURCE
    assert 'didacticPreviewHtml' not in prepare_storyboard(SOURCE,{'didacticHighlights':True})['slides'][0]['elements'][0]
    base={'didacticHighlights':True}
    assert config_revision(base)==config_revision({**base,'didacticVisualStyle':'classic'})
    assert config_revision(base)!=config_revision(CONFIG)
    p=prepare_storyboard(SOURCE,CONFIG)
    assert 'didacticPreviewHtml' not in prepare_storyboard(p,base)['slides'][0]['elements'][0]


@pytest.mark.asyncio
async def test_server_previews_rich_storyboard_and_rejects_changed_profile_before_generation():
    from routes import agent as route
    session={'id':'s','config':CONFIG.copy(),'storyboard':copy.deepcopy(SOURCE)}
    db=SimpleNamespace(agent_sessions=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1,modified_count=1))))
    user={'user_id':'u','roles':['editor']}
    with patch.object(route,'db',db),patch.object(route,'_owned_diagnostic_session',AsyncMock(return_value=session)):
        result=await route.approve_didactic_highlights('s',{'action':'prepare'},user)
        session.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
        assert result['count']==1 and CSS in result['rows'][0]['previewHtml']
        await route.approve_didactic_highlights('s',{'action':'confirm','confirm':True,'revision':result['revision']},user)
        session.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
        session['config']['didacticVisualStyle']='classic'
        with pytest.raises(HTTPException,match='confirme'):await route.agent_generate_course('s',None,user)


@pytest.mark.asyncio
@pytest.mark.parametrize('design',['','astryx'])
async def test_real_course_builder_keeps_new_style_in_generated_lessons_without_media(design):
    from services.ai_agent import generate_course_from_storyboard
    data={'slides':[copy.deepcopy(SOURCE['slides'][0])]}
    before=copy.deepcopy(data)
    result=await generate_course_from_storyboard('qa',data,CONFIG,design_template_id=design)
    assert data['slides'][0]['elements']==before['slides'][0]['elements'] and len(result['slides'])>=1
    elements=[e for s in result['slides'] for e in s['elements'] if eligible(s,e)]
    assert elements and any(e['type']=='html' and CSS in e['htmlContent'] for e in elements)
    assert any(e.get('timelineMotion',{}).get('entrance')=='fade' for e in elements)


def test_tutor_explains_actual_path_confirmation_and_export_limits():
    from services.creator_guide import topics_for
    text=' '.join(' '.join(t['steps']) for t in topics_for({'roles':['super_admin']}))
    for word in ('Apresentação dos destaques','Fontes, cores e fundos','Georgia','não faz chamadas adicionais','Página Única'):
        assert word in text


@pytest.mark.asyncio
async def test_html_and_scorm_keep_approved_css_motion_and_interactive_payload(tmp_path):
    import json,base64,zipfile
    from models import Project
    from services.didactic_highlights import changed_element
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    element=changed_element({'id':'lesson','type':'html','htmlContent':'<h2>Escuta ativa</h2><p>Pratique <strong>perguntas abertas</strong>.</p>','x':0,'y':0,'width':960,'height':540},visual='expressive')
    protected={'id':'activity','type':'html','htmlContent':'<h2>Decida</h2><button onclick="this.textContent=\'Confirmado\'">Ouvir</button>','x':0,'y':0,'width':960,'height':540}
    project={'id':'qa-didactic-visuals','name':'QA local','course':{'slides':[
        {'id':'s1','title':'Conceito','elements':[element]},
        {'id':'s2','title':'Interação preservada','elements':[protected]}]}}
    before=copy.deepcopy(project)
    assets=tmp_path/project['id']/'assets';assets.mkdir(parents=True)
    html=await generate_standalone_html(project,str(assets))
    exported=json.JSONDecoder().raw_decode(html.split('var courseData = ',1)[1])[0]
    model=Project(**project)
    archive=export_scorm_package(model,str(tmp_path),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:scorm=json.loads(z.read('course.json'))
    for course in (exported,scorm):
        rendered=course['slides'][0]['elements'][0]
        markup=rendered['htmlContent']
        if markup.startswith('__B64__:'):markup=base64.b64decode(markup[8:]).decode()
        assert '#eaf2ff' in markup and '#fff0c2' in markup and 'Georgia' in markup
        assert rendered['timelineMotion']['entrance']=='fade'
        interaction=course['slides'][1]['elements'][0]['htmlContent']
        if interaction.startswith('__B64__:'):interaction=base64.b64decode(interaction[8:]).decode()
        assert protected['htmlContent'] in interaction
    assert project==before
