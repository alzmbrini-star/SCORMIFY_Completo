import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from services import comic_course as comic
from tests.test_comic_course import lesson,session


def slide():
    return {'id':'hq','type':'content','title':'Antes de julgar','comicLesson':lesson(),
        'elements':[{'type':'text','content':'<p>Observar uma resposta breve é diferente de atribuir uma intenção sem primeiro buscar contexto e combinar o próximo passo.</p>'}]}


def test_dialogue_and_captions_are_visible_teaching_not_only_common_copy():
    from services.ai_agent import _visible_words
    from services.teaching_copy import lesson_html
    value=slide();before=copy.deepcopy(value)
    assert 12 <= len(_visible_words(lesson_html(value))) < 30
    assert len(_visible_words(comic.teaching_html(value,session()['config']))) >= 30
    assert value == before


def test_source_image_prompts_answers_and_feedback_cannot_fill_a_hollow_lesson():
    value=slide();value['elements'][0]['content']='<p>Um título apenas</p>'
    value['comicLesson']['takeaway']='Observe melhor.'
    for panel in value['comicLesson']['panels']:
        panel['scene']='Uma longa descrição visual. '*15
        panel['dialogues'][0]['text']='Olá, tudo bem? '*20
    with pytest.raises(ValueError,match='explicação conceitual'):
        comic.teaching_html(value,session()['config'])


def test_developed_synthesis_is_legitimate_instruction_and_cast_is_still_validated():
    value=slide();value['elements'][0]['content']='<p>Observação e julgamento</p>'
    value['comicLesson']['takeaway']='Uma resposta curta é um fato observável, mas a intenção da pessoa não está comprovada; pergunte sobre o contexto antes de concluir.'
    assert 'intenção' in comic.teaching_html(value,session()['config'])
    value['comicLesson']['panels'][0]['dialogues'][0]['speaker']='Intruso'
    with pytest.raises(ValueError,match='elenco'):comic.teaching_html(value,session()['config'])


def test_ordinary_lessons_keep_the_existing_validation():
    from services.teaching_copy import lesson_html
    value=slide()
    assert comic.teaching_html(value,{})==lesson_html(value)
    value['elements'][0]['content']='Curto demais'
    with pytest.raises(ValueError,match='CONTEUDO_DIDATICO_AUSENTE'):comic.teaching_html(value,{})


@pytest.mark.asyncio
async def test_saved_hq_response_recovers_without_a_paid_send_or_source_change(monkeypatch):
    from services import ai_agent
    from services.source_coverage import ensure_coverage
    source='Unidade 1 Empatia\nDistinguir observação de julgamento e combinar um prazo claro.'
    structure=ensure_coverage({'modules':[]},source);before=copy.deepcopy(structure)
    flat=[s for m in structure['modules'] for s in m['slides']]
    response=json.dumps({'slides':[dict(slide(),id=s['id'],type=s['type'],title=s['title']) for s in flat]})
    saved_response=response
    store=SimpleNamespace(load=AsyncMock(return_value=None),load_candidate=AsyncMock(return_value=response),save=AsyncMock(),save_candidate=AsyncMock())
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**kw:pytest.fail('No provider may be initialized'))
    result=await ai_agent.generate_storyboard('saved',source,structure,session()['config'],checkpoint_store=store,reuse_only=True)
    assert len(result['slides'])==len(flat) and structure==before
    assert response==saved_response and store.save.await_count==1
    store.save_candidate.assert_not_called()


def test_diagnostic_decodes_only_exact_batch_and_never_executes_html():
    value=slide();value['elements'][0]['content']+='<script>PRIVATE_CODE()</script>'
    response=json.dumps({'slides':[value]})
    rows=comic.inspect_saved_response(response,[{'id':'hq','title':'Original','type':'content','sourceRequired':True}],session()['config'])
    assert rows[0]['valid'] and rows[0]['teachingWords']>=30
    assert 'PRIVATE_CODE' not in rows[0]['text']
    with pytest.raises(ValueError):
        comic.inspect_saved_response(response,[{'id':'different','type':'content'}],session()['config'])


@pytest.mark.asyncio
async def test_private_inventory_only_exposes_hq_contract_of_matching_response(monkeypatch):
    from services.storyboard_inventory import inventory
    from test_storyboard_inventory import database,key,FX
    s={'id':'comic','userId':'owner','contentText':'Empatia','config':session()['config'],
       'structure':{'modules':[{'title':'M','slides':[{'id':'hq','type':'content','title':'Tema'}]}]}}
    ident=key(s,1)+':candidate'
    docs={ident:{'_id':ident,'sessionId':'comic','sourceIds':['hq'],'response':json.dumps({'slides':[slide()]})}}
    before=copy.deepcopy(s)
    result=await inventory(database(s,docs),s,FX)
    assert result['rows'][0]['comicReview'][0]['valid'] and s==before
    assert not result['quote']['complete']  # Review does not silently approve/promote the batch.
    docs[ident]['sourceIds']=['wrong']
    result=await inventory(database(s,docs),s,FX)
    assert 'comicReview' not in result['rows'][0]
    assert 'IDs' in result['rows'][0]['comicReviewError']
