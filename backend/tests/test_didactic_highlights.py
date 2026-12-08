import copy,json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from services.didactic_highlights import candidates,patch_plan,prepare_storyboard,approved,revision,config_revision
from services.editor_didactic_chat import handle,requested

USER={'user_id':'u','roles':['editor']}

def test_astryx_lessons_allow_metadata_and_exact_image_helper_but_not_apps():
    from services.astryx_agent import build_elements
    from services.didactic_highlights import IMAGE_RESIZE_HELPER,eligible,changed_element
    lesson={'title':'Empatia','type':'content','content':'<p>Escutar antes de julgar.</p>'}
    element=build_elements(lesson,{},image_url='/image.png')[0]
    raw=element['htmlContent'].replace('</body>','<script>'+IMAGE_RESIZE_HELPER+'</script></body>')
    element['htmlContent']=raw
    assert 'astryx-appearance-data' in raw and eligible(lesson,element)
    changed=changed_element(element)
    import re
    scripts=lambda s:re.findall(r'<script\b[\s\S]*?</script>',s)
    assert scripts(changed['htmlContent'])==scripts(raw)
    assert element['htmlContent']==raw
    for extra in ('<script>startAssessment()</script>','<button>Responder</button>',
                  '<script src="/app.js"></script>',
                  '<script id="astryx-appearance-data" type="application/json">invalid</script>',
                  '<script>'+IMAGE_RESIZE_HELPER+'startAssessment();</script>'):
        assert not eligible(lesson,{**element,'htmlContent':raw+extra})
    assert not eligible({**lesson,'assessmentActivity':{'questions':[1]}},element)
    assert not eligible(lesson,{**element,'astryxDesign':False})

def fixture():
    slides=[{'id':f's{i}','title':f'Tela {i}','elements':[{'id':f'image{i}','type':'image','src':'/original.png','x':0,'y':0,'width':960,'height':540}]} for i in range(31)]
    slides[0]['elements'].extend([
      {'id':'t','type':'text','x':20,'y':30,'width':700,'height':100,'content':'Trabalho em equipe','style':{'fontSize':24,'fontColor':'#123456'}},
      {'id':'h','type':'html','htmlContent':'<html><head></head><body><h1>Tema</h1><p>O conteúdo e os <strong>exemplos</strong>.</p></body></html>','x':0,'y':0,'width':900,'height':500},
      {'id':'app','type':'html','htmlContent':'<h1>Não alterar</h1><button onclick="next()">Decidir</button>'}])
    slides[-1]['elements'].append({'id':'a','type':'html','assessmentConfig':{'questions':[{'id':f'q{i}','prompt':'Pergunta','options':[{'id':'yes','isCorrect':True}]} for i in range(5)]},'htmlContent':'<p>Prova</p>'})
    return {'id':'p','name':'Curso','course':{'slides':slides}}
def database():
    return SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1,matched_count=1))))
def apply(project,patches):
    result=copy.deepcopy(project)
    for p in patches:
        node=result;parts=p['path'].split('.')
        for k in parts[:-1]:node=node[int(k)] if isinstance(node,list) else node[k]
        node[parts[-1]]=p['after']
    return result

def test_plan_preserves_31_slides_five_questions_images_copy_and_geometry():
    p=fixture();before=copy.deepcopy(p);items=candidates(p['course']['slides'])
    assert len(items)==2
    plan=patch_plan(p['course']['slides'],items,[{'key':'0:1','role':'callout','entrance':'left','danger':'remove_slides'}])
    changed=apply(p,plan['patches'])
    assert p==before and len(changed['course']['slides'])==31
    assert changed['course']['slides'][-1]==p['course']['slides'][-1]
    for old,new in zip(p['course']['slides'][0]['elements'],changed['course']['slides'][0]['elements']):
        for key in ['id','content','x','y','width','height','src','assessmentConfig']:assert old.get(key)==new.get(key)
    assert changed['course']['slides'][0]['elements'][3]==p['course']['slides'][0]['elements'][3]
    assert '<strong>exemplos</strong>' in changed['course']['slides'][0]['elements'][2]['htmlContent']
    assert changed['course']['slides'][0]['elements'][1]['timelineMotion']['entrance']=='left'

def test_old_storyboards_unchanged_opt_in_is_idempotent_and_approval_versioned():
    s={'slides':fixture()['course']['slides']};before=copy.deepcopy(s)
    assert prepare_storyboard(s,{}) is s
    proposed=prepare_storyboard(s,{'didacticHighlights':True})
    assert s==before and proposed==prepare_storyboard(proposed,{'didacticHighlights':True})
    assert approved(proposed,{'revision':proposed['didacticPlan']['revision']})
    proposed['slides'][0]['title']='Edição recente'
    assert not approved(proposed,{'revision':s.get('didacticPlan',{}).get('revision')})

@pytest.mark.asyncio
async def test_editor_preview_requires_explicit_confirmation_is_cas_and_idempotent():
    p=fixture();db=database();ask=AsyncMock(return_value='{"items":[{"key":"0:1","role":"callout","entrance":"left"}]}')
    out=await handle(db,p,USER,{'message':'Sugira destaques didáticos no slide atual','currentSlideId':'s0'},ask)
    assert out['ops']==[] and ask.await_count==1 and out['textPreview']['kind']=='didactic'
    write=db.projects.update_one.call_args.args[1]['$set'];assert set(write)=={'editorDidacticPreview'}
    p.update(write);pid=out['textPreview']['id'];db.projects.update_one.reset_mock()
    with pytest.raises(HTTPException):await handle(db,p,USER,{'didacticAction':'confirm','previewId':pid,'confirm':'true'},ask)
    result=await handle(db,p,USER,{'didacticAction':'confirm','previewId':pid,'confirm':True},ask)
    query,update=db.projects.update_one.call_args.args
    assert query['course']==p['course'] and 'course.slides' not in update['$set']
    assert result['refreshRequired'] and result['ops'][0]['type']=='didactic_highlights'
    p['editorDidacticPreview']['state']='applied';db.projects.update_one.reset_mock()
    await handle(db,p,USER,{'didacticAction':'confirm','previewId':pid,'confirm':True},ask)
    db.projects.update_one.assert_not_awaited();assert ask.await_count==1

@pytest.mark.asyncio
@pytest.mark.parametrize('message,entrance',[
    ('Prepare destaques didáticos com animações suaves de entrada em todo o curso','fade'),
    ('Prepare destaques didáticos com entradas suaves em todo o curso','fade'),
    ('Prepare destaques didáticos em todo o curso sem animações suaves','none'),
    ('Prepare destaques didáticos em todo o curso','none')])
async def test_explicit_soft_entry_request_is_honored_only_in_proposal(message,entrance):
    p=fixture();before=copy.deepcopy(p);db=database()
    ask=AsyncMock(return_value='{"items":[{"key":"0:1","role":"title","entrance":"none"},{"key":"0:2","role":"body","entrance":"none"}]}')
    out=await handle(db,p,USER,{'message':message},ask)
    assert p==before and out['ops']==[] and ask.await_count==1
    write=db.projects.update_one.call_args.args[1]['$set']
    assert set(write)=={'editorDidacticPreview'}
    preview=write['editorDidacticPreview']
    assert all(row['motion']['entrance']==entrance for row in preview['rows'])
    assert all(row['motion']['duration']==.45 for row in preview['rows'])
    assert all('.elements.1.' in patch['path'] or '.elements.2.' in patch['path'] for patch in preview['patches'])

@pytest.mark.asyncio
async def test_no_eligible_pixel_text_no_ai_and_stale_or_foreign_confirmations_rejected():
    p=fixture();db=database();ask=AsyncMock(return_value='{"items":[]}')
    out=await handle(db,p,USER,{'message':'Prepare destaques didáticos no slide atual','currentSlideId':'s1'},ask)
    assert out['ops']==[];ask.assert_not_awaited();db.projects.update_one.assert_not_awaited()
    await handle(db,p,USER,{'message':'Prepare destaques didáticos no slide atual','currentSlideId':'s0'},ask)
    p.update(db.projects.update_one.call_args.args[1]['$set']);pid=p['editorDidacticPreview']['id']
    with pytest.raises(HTTPException):await handle(db,p,{**USER,'user_id':'other'},{'didacticAction':'confirm','previewId':pid,'confirm':True},ask)
    p['course']['slides'][0]['title']='Outro título'
    with pytest.raises(HTTPException,match='curso mudou'):await handle(db,p,USER,{'didacticAction':'confirm','previewId':pid,'confirm':True},ask)
    assert requested('Sugira destaques didáticos no slide atual')
    assert not requested('O que é didática?')

@pytest.mark.asyncio
async def test_paid_call_not_repeated_when_another_proposal_is_in_flight_or_invalid():
    p=fixture();db=database();ask=AsyncMock(return_value='not json')
    db.projects.update_one.return_value=SimpleNamespace(modified_count=0)
    with pytest.raises(HTTPException):await handle(db,p,USER,{'message':'Prepare destaques didáticos no curso'},ask)
    ask.assert_not_awaited()
    db.projects.update_one.return_value=SimpleNamespace(modified_count=1)
    with pytest.raises(HTTPException):await handle(db,p,USER,{'message':'Prepare destaques didáticos no curso'},ask)
    assert ask.await_count==1

@pytest.mark.asyncio
async def test_agent_approval_is_opt_in_owned_and_rejects_stale_before_generation():
    from routes import agent as route
    from unittest.mock import patch
    from routes.agent import AgentConfigUpdate
    assert AgentConfigUpdate().didacticHighlights is False
    with pytest.raises(ValueError):AgentConfigUpdate(didacticHighlights='true')
    session={'id':'s','config':{'didacticHighlights':True},'storyboard':{'slides':fixture()['course']['slides']}}
    db=SimpleNamespace(agent_sessions=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1,modified_count=1))))
    owned=AsyncMock(return_value=session)
    with patch.object(route,'db',db),patch.object(route,'_owned_diagnostic_session',owned):
        with pytest.raises(HTTPException,match='confirme'):await route.agent_generate_course('s',None,USER)
        db.agent_sessions.update_one.assert_not_awaited()
        result=await route.approve_didactic_highlights('s',{'action':'prepare'},USER)
        session.update(db.agent_sessions.update_one.call_args.args[1]['$set'])
        await route.approve_didactic_highlights('s',{'action':'confirm','confirm':True,'revision':result['revision']},USER)
        approval=db.agent_sessions.update_one.call_args.args[1]['$set']['didacticApproval']
        assert approved(session['storyboard'],approval) and approval['configRevision']==config_revision(session['config'])
        session['storyboard']['slides'][0]['title']='Alterado após a prévia'
        with pytest.raises(HTTPException):await route.approve_didactic_highlights('s',{'action':'confirm','confirm':True,'revision':result['revision']},USER)

def test_media_and_narration_changes_do_not_invalidate_review_but_visual_changes_do():
    config={'didacticHighlights':True,'title':'Tema'}
    assert config_revision(config)==config_revision({**config,'narrationEnabled':True,'narrationVoiceId':'voice','astryxAppearance':{}})
    assert config_revision(config)!=config_revision({**config,'designTemplateId':'astryx'})
