import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from services.astryx_agent import build_elements
from services.didactic_highlights import changed_element
from services.lesson_block_motion import changed,plan,replaceable_didactic_entry
from services.editor_didactic_chat import handle

def lesson():
    s={'id':'s','type':'content','title':'Vibe Coding','content':'<h2>Planeje</h2><p>Defina o objetivo e o contexto.</p><p>Teste e revise.</p>'}
    e=build_elements(s,{},image_url='/original.png')[0]
    s['elements']=[changed_element(e,entrance='up')]
    return s

def test_managed_entrance_is_only_replaced_in_proposed_copy():
    s=lesson();before=copy.deepcopy(s);e=s['elements'][0]
    out=changed(s,e,'up',1.2,.3)
    assert replaceable_didactic_entry(e) and s==before
    assert out['timelineMotion']=={**e['timelineMotion'],'entrance':'none'}
    assert out['lessonBlockMotion']['previousTimelineMotion']==e['timelineMotion']
    proposal=plan([s],direction='up',duration=1.2,stagger=.3)
    assert 'somente após confirmar' in proposal['rows'][0]['after']
    assert all(p['path'].startswith('course.slides.0.elements.0.') for p in proposal['patches'])

@pytest.mark.parametrize('change',[{'htmlContent':'<h2>No managed styles</h2><p>Body</p>'},{'astryxDesign':False},{'timelineMotion':{'version':1,'entrance':'up','emphasis':'pulse','exit':'none','duration':.45}},{'timelineMotion':{'version':1,'entrance':'up','emphasis':'none','exit':'right','duration':.45}},{'animations':[{'name':'custom'}],'timelineMotion':None}])
def test_unknown_or_custom_effects_still_protected(change):
    s=lesson();s['elements'][0].update(change)
    assert not plan([s],duration=1.2)['patches']

@pytest.mark.asyncio
async def test_prepare_and_cancel_never_change_course_or_call_ai():
    s=lesson();p={'id':'p','course':{'slides':[s], 'questions':[{'id':'q','text':'Original'}]}};before=copy.deepcopy(p)
    db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1))))
    ask=AsyncMock(side_effect=AssertionError('No AI'))
    user={'user_id':'u','roles':['editor']}
    result=await handle(db,p,user,{'message':'Prepare animações em pequenos blocos em todo o curso, sem IA','lessonBlockDuration':1.2,'lessonBlockStagger':.3},ask)
    assert result['textPreview']['rows'] and p==before and result['ops']==[]
    updates=db.projects.update_one.call_args.args[1]['$set'];assert set(updates)=={'editorDidacticPreview'}
    p.update(updates)
    await handle(db,p,user,{'didacticAction':'cancel','previewId':p['editorDidacticPreview']['id']},ask)
    assert db.projects.update_one.call_args.args[1]=={'$set':{'editorDidacticPreview.state':'cancelled'}}
    assert p['course']==before['course'];ask.assert_not_awaited()

def test_tutor_explains_confirmation_boundary():
    from services.creator_guide import GUIDE
    t=next(t for t in GUIDE if t['id']=='lesson-block-motion')
    assert 'somente após confirmar' in ' '.join(t['steps'])

def test_legacy_managed_style_is_provenance_and_other_motion_fields_are_retained():
    s=lesson();e=s['elements'][0];e.pop('didacticRichText')
    e['timelineMotion']['legacyPresentation']='unchanged'
    e['htmlContent']=e['htmlContent'].replace('id="scormify-didactic-highlights"',"id='scormify-didactic-highlights'")
    before=copy.deepcopy(e);out=changed(s,e,duration=1.2,stagger=.3)
    assert out and e==before
    assert out['timelineMotion']=={**e['timelineMotion'],'entrance':'none'}
    assert out['lessonBlockMotion']['previousTimelineMotion']==e['timelineMotion']

def test_empty_preview_reports_only_safe_script_identifiers():
    s=lesson();s['elements'][0]['htmlContent']+='<script id="unrecognized-helper">privateTeachingContent()</script>'
    before=copy.deepcopy(s);p=plan([s],duration=1.2)
    assert not p['patches'] and s==before
    assert 'unrecognized-helper' in ' '.join(p['skipReasons'])
    assert 'privateTeachingContent' not in ' '.join(p['skipReasons'])

def test_dormant_legacy_animation_is_retained_when_managed_timeline_owns_playback():
    s=lesson();e=s['elements'][0]
    e['animations']=[{'type':'entrance','effect':'fade','duration':.5,'startTime':0,'easing':'ease'}]
    e['animation']={'type':'entrance','effect':'fade','duration':.5,'delay':0}
    before=copy.deepcopy(s);out=changed(s,e,duration=1.2,stagger=.3)
    assert out and s==before
    assert out['animations']==e['animations'] and out['animation']==e['animation']
    assert out['timelineMotion']=={**e['timelineMotion'],'entrance':'none'}
    assert out['timelineMotion']['version']==1
    assert out['lessonBlockMotion']['previousTimelineMotion']==e['timelineMotion']
    assert not any(p['path'].endswith(('.animations','.animation')) for p in plan([s],duration=1.2)['patches'])
    assert changed(s,out,duration=1.2,stagger=.3) is None
    next_out=changed(s,out,direction='right',duration=1.5)
    assert next_out['animations']==e['animations']
    assert next_out['lessonBlockMotion']['previousTimelineMotion']==e['timelineMotion']
    e.pop('didacticRichText')
    assert changed(s,e,duration=1.2) is None
