import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from bs4 import BeautifulSoup
from services.astryx_agent import build_elements
from services.lesson_block_motion import plan, changed, requested, MARKER, CONFIG_ID, DIRECTIONS
from services.editor_didactic_chat import handle

def lesson():
    s={'id':'s','title':'Empatia','type':'content','content':'<h2>Ouvir</h2><p>Uma frase sobre escutar antes de responder com atenção e sem julgar o interlocutor em uma situação de trabalho. Outra frase mantém as palavras e os exemplos.</p><ul><li><strong>Validar</strong> os sentimentos.</li></ul>'}
    e=build_elements(s,{},image_url='/api/projects/p/assets/original.png')[0]
    e['htmlContent']=e['htmlContent'].replace('<div class="ax-copy"></div>','<div class="ax-copy">'+s['content']+'</div>')
    e['timelineMotion']={'version':1,'entrance':'fade','emphasis':'none','exit':'none','duration':.45}
    s['elements']=[e];return s

def test_local_plan_preserves_visible_text_original_scripts_images_and_geometry():
    s=lesson();before=copy.deepcopy(s);e=s['elements'][0];out=changed(s,e)
    parse=lambda h:BeautifulSoup(h,'html.parser')
    old,new=parse(e['htmlContent']),parse(out['htmlContent'])
    assert ' '.join(old.body.get_text(' ',strip=True).split())==' '.join(new.body.get_text(' ',strip=True).split())
    assert [dict(i.attrs) for i in old.find_all('img')]==[dict(i.attrs) for i in new.find_all('img')]
    assert [i.get_text() for i in old.find_all('script')]==[i.get_text() for i in new.find_all('script') if i.get('id') not in (MARKER,CONFIG_ID)]
    assert len(new.select('.scormify-lesson-chunk'))==2
    for k in e:
        if k not in ('htmlContent','timelineMotion'):assert out[k]==e[k]
    assert out['timelineMotion']['entrance']=='none'
    assert out['lessonBlockMotion']['previousTimelineMotion']==e['timelineMotion']
    assert s==before and MARKER in out['htmlContent']
    assert changed(s,out) is None

@pytest.mark.parametrize('activity',[{'type':'quiz'},{'type':'scenario'},{'type':'html','assessmentConfig':{'questions':[1]}},{'type':'video'}])
def test_whole_interactive_slide_is_excluded(activity):
    s=lesson();s['elements'].append(activity);assert plan([s])['patches']==[]

def test_unknown_scripts_and_author_effects_are_not_overwritten():
    s=lesson();e=s['elements'][0]
    assert changed(s,{**e,'htmlContent':e['htmlContent']+'<script>unknownApp()</script>'}) is None
    for field,value in [('entrance','left'),('emphasis','pulse'),('exit','right')]:
        assert changed(s,{**e,'timelineMotion':{**e['timelineMotion'],field:value}}) is None

@pytest.mark.asyncio
async def test_free_preview_and_confirmation_never_call_ai_and_save_only_approved_fields():
    s=lesson();p={'id':'p','course':{'slides':[s]}}
    before=copy.deepcopy(p)
    database=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1))))
    ask=AsyncMock(side_effect=AssertionError('Must not call AI'))
    user={'user_id':'u','roles':['editor']}
    result=await handle(database,p,user,{'message':'Prepare animações em pequenos blocos em todo o curso, sem IA'},ask)
    assert requested('Animar em pequenos blocos no slide atual')
    assert 'sem IA' in result['reply'] and not result['ops'] and p==before
    p.update(database.projects.update_one.call_args.args[1]['$set'])
    preview=p['editorDidacticPreview'];assert len(preview['patches'])==3
    assert set(database.projects.update_one.call_args.args[1]['$set'])=={'editorDidacticPreview'}
    await handle(database,p,user,{'didacticAction':'confirm','previewId':preview['id'],'confirm':True},ask)
    query,updates=database.projects.update_one.call_args.args
    assert query['course']==p['course'] and all(k.startswith('course.slides.0.elements.0.') or k.startswith('editorDidactic') or k=='updatedAt' for k in updates['$set'])
    ask.assert_not_awaited()
    p['course']['slides'][0]['title']='Concurrent edit'
    with pytest.raises(HTTPException):await handle(database,p,user,{'didacticAction':'confirm','previewId':preview['id'],'confirm':True},ask)

def test_scope_only_targets_selected_slide_and_empty_reapplication_is_safe():
    s=lesson();other=copy.deepcopy(s);other['id']='other'
    assert len(plan([s,other],scope='s')['rows'])==1
    s['elements'][0]=changed(s,s['elements'][0])
    assert not plan([s])['patches']

@pytest.mark.parametrize('direction',list(DIRECTIONS))
def test_each_direction_is_embedded_and_configured_without_rewriting_copy(direction):
    import json
    s=lesson();out=changed(s,s['elements'][0],direction=direction)
    assert out['lessonBlockMotion']['direction']==direction
    doc=BeautifulSoup(out['htmlContent'],'html.parser')
    assert json.loads(doc.find('script',id=CONFIG_ID).get_text())=={'direction':direction}
    s['elements'][0]=out
    assert plan([s],direction=direction)['patches']==[]
    other='left' if direction!='left' else 'right'
    next_out=changed(s,out,direction=other)
    assert next_out['lessonBlockMotion']['direction']==other
    assert next_out['lessonBlockMotion']['previousTimelineMotion']['entrance']=='fade'
    assert len(BeautifulSoup(next_out['htmlContent'],'html.parser').select('#'+MARKER))==1

def test_selected_vs_all_scope_and_unknown_owned_script_are_safe():
    s=lesson();s['elements'][0]=changed(s,s['elements'][0]);other=copy.deepcopy(s);other['id']='other'
    assert len(plan([s,other],scope='s',direction='right')['rows'])==1
    assert len(plan([s,other],direction='right')['rows'])==2
    source=s['elements'][0]
    bad={**source,'htmlContent':source['htmlContent'].replace("'use strict';","unknownCall();")}
    assert changed(s,bad,'left') is None
    with pytest.raises(ValueError):plan([s],direction='invalid')

@pytest.mark.asyncio
async def test_direction_choice_and_confirmation_use_no_ai_and_reject_invalid_direction():
    s=lesson();s['elements'][0]=changed(s,s['elements'][0]);p={'id':'p','course':{'slides':[s]}}
    database=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1))))
    ask=AsyncMock(side_effect=AssertionError('No AI allowed'))
    user={'user_id':'u','roles':['editor']}
    result=await handle(database,p,user,{'message':'Prepare animações em pequenos blocos no slide atual','currentSlideId':'s','lessonBlockDirection':'right'},ask)
    assert len(result['textPreview']['rows'])==1 and 'pela direita' in result['textPreview']['rows'][0]['after']
    p.update(database.projects.update_one.call_args.args[1]['$set'])
    preview=p['editorDidacticPreview'];assert len(preview['patches'])==2
    await handle(database,p,user,{'didacticAction':'confirm','previewId':preview['id'],'confirm':True},ask)
    assert 'course' in database.projects.update_one.call_args.args[0]
    with pytest.raises(HTTPException) as err:
        await handle(database,p,user,{'message':'Prepare animações em pequenos blocos em todo o curso','lessonBlockDirection':'unknown'},ask)
    assert err.value.status_code==400;ask.assert_not_awaited()
