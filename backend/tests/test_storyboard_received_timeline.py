import copy
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bs4 import BeautifulSoup
import pytest

from services.ai_agent import _interactive_html_is_functional, _normalize_interactive_storyboard_slide
from services.storyboard_flashcard_envelope import save_received_deck
from services.storyboard_inventory import inventory
from services.storyboard_jobs import input_fingerprint
from services.storyboard_received_timeline import inspect_timeline, render_timeline

CONFIG = {'visualCourseMode': 'comic_course'}
SOURCE = {'id': 'slide-1', 'title': 'Sequência visual', 'type': 'timeline'}
TEXTS = [
    'Separe sintomas de causas para identificar o problema com cuidado.',
    'Defina com clareza quem é afetado e em qual situação.',
    'Revise os dados disponíveis e contextualize o problema com o histórico.',
]
DECISION = {**SOURCE,'title':'Tomada de Decisão: Procedimentos'}
DECISION_HEADINGS = [
    '🔍 Identificação do problema', '⚙️ Geração de alternativas', '📊 Avaliação de alternativas',
    '✔ Tomada da decisão', '🚀 Implementação da decisão',
]
DECISION_TEXTS = [
    'Registre o problema observado e em quais situações ele aparece.',
    'Inclua possibilidades de ação antes de escolher um caminho.',
    'Compare o custo, o tempo e o impacto esperado de cada opção.',
    'Selecione a opção que melhor atende ao objetivo.',
    'Combine como acompanhar o resultado depois do teste.',
]


def reply(*, steps=TEXTS, extra=''):
    body = ''.join(f'<h3>Etapa {i}:</h3><p>{value}</p>' for i, value in enumerate(steps, 1))
    return json.dumps({'slides': [{**SOURCE, 'elements': [{'type': 'html', 'htmlContent': body+extra}]}]})


def decision_reply(pairs=None):
    if pairs is None:
        pairs=list(zip(DECISION_HEADINGS,DECISION_TEXTS))
    html=''.join(f'<div><h3>{label}</h3><p>{text}</p></div>' for label,text in pairs)
    slide={**DECISION,'elements':[{'type':'html','htmlContent':html+'<script>untrusted()</script>'}]}
    return '```json\n'+json.dumps({'slides':[slide]})+'\n```'


def test_decision_steps_are_copied_in_full_without_executing_received_html():
    view=inspect_timeline(decision_reply(),DECISION,CONFIG)
    assert view['timeline']==[{'label':l,'text':t} for l,t in zip(DECISION_HEADINGS,DECISION_TEXTS)]
    page=render_timeline(view['title'],view['timeline'])
    assert 'untrusted()' not in page
    assert _interactive_html_is_functional(page,'timeline')
    tree=BeautifulSoup(page,'html.parser')
    assert [p.text for p in tree.select('article p')]==DECISION_TEXTS
    assert [h.text for h in tree.select('article h2')]==DECISION_HEADINGS
    assert len(tree.select('button[data-step]'))==5 and tree.select_one('#progress').text=='1 de 5'


@pytest.mark.parametrize('pairs',[
    list(zip(DECISION_HEADINGS,DECISION_TEXTS))[:4],
    list(zip(DECISION_HEADINGS,DECISION_TEXTS))[::-1],
    list(zip(DECISION_HEADINGS,DECISION_TEXTS+['']))+[(DECISION_HEADINGS[0],DECISION_TEXTS[0])],
    list(zip(DECISION_HEADINGS,DECISION_TEXTS[:-1]+['Conteúdo interrompido antes de explicar o que provou'])),
])
def test_decision_steps_block_incomplete_or_ambiguous_receipts(pairs):
    with pytest.raises(ValueError):
        inspect_timeline(decision_reply(pairs),DECISION,CONFIG)


def test_extract_and_render_only_three_exact_steps():
    result = inspect_timeline(reply(extra='<script>untrusted()</script>'), SOURCE, CONFIG)
    assert [v['text'] for v in result['timeline']] == TEXTS
    page = render_timeline(result['title'], result['timeline'])
    soup = BeautifulSoup(page, 'html.parser')
    assert 'untrusted()' not in page
    assert [x.p.text for x in soup.select('article')] == TEXTS
    assert [x['aria-controls'] for x in soup.select('nav button')] == ['step-0', 'step-1', 'step-2']
    assert [x.has_attr('hidden') for x in soup.select('article')] == [False, True, True]
    assert soup.select_one('#previous').has_attr('disabled')
    assert not soup.select_one('#next').has_attr('disabled')
    assert _interactive_html_is_functional(page, 'timeline')
    slide = {**SOURCE, 'elements': [{'type': 'html', 'htmlContent': page}]}
    assert _normalize_interactive_storyboard_slide(slide)['elements'][0]['htmlContent'] == page


@pytest.mark.parametrize('response',[
    reply(steps=TEXTS[:2]),
    reply(steps=TEXTS+['Não faça uma quarta etapa com texto extra.']),
    reply(steps=[TEXTS[0], 'Incompleto...', TEXTS[2]]),
    reply().replace('slide-1','outro'),
    reply().replace('Etapa 2:', 'Etapa 4:'),
])
def test_incomplete_or_different_source_is_not_recovered(response):
    with pytest.raises(ValueError):
        inspect_timeline(response, SOURCE, CONFIG)


@pytest.mark.asyncio
@pytest.mark.parametrize('source,response,step_count',[(SOURCE,reply(),3),(DECISION,decision_reply(),5)])
async def test_owned_received_timeline_inserts_only_new_checkpoint_then_becomes_reusable(source,response,step_count):
    fx={'available': True, 'rate': 5.6779, 'asOfDate': '2026-12-24', 'source': 'BCB'}
    s={'id':'draft','userId':'owner','step':'structured','contentText':'Conteúdo fonte',
       'config':CONFIG,'structure':{'modules':[{'title':'M','slides':[source]}]}}
    fp=input_fingerprint(s['contentText'],s['structure'],CONFIG)
    op=hashlib.sha256(b'1:single-text-stage').hexdigest()
    cache=hashlib.sha256(f'draft:{fp}:1'.encode()).hexdigest()
    s['storyboardSpendApproval']={'id':'original','ownerId':'owner','fingerprint':fp,'consumedAt':'prior',
        'operations':[op],'reservedCalls':1,'reservedMicroUsd':220000,'ceilingBrl':'32.48','quote':{'exchange':fx}}
    original={'_id':cache+':candidate','sessionId':'draft','sourceIds':['slide-1'],'response':response}
    docs={original['_id']:original}
    async def read(query,*_):
        item=docs.get(query['_id'])
        return copy.deepcopy(item) if item and item['sessionId']==query['sessionId'] else None
    async def insert(query, update, *, upsert):
        assert query=={'_id':cache} and upsert and set(update)=={'$setOnInsert'}
        docs.setdefault(cache,{'_id':cache,**copy.deepcopy(update['$setOnInsert'])})
    db=SimpleNamespace(agent_sessions=SimpleNamespace(find_one=AsyncMock(return_value=s)),
        agent_storyboard_runs=SimpleNamespace(find_one=AsyncMock(return_value={'runId':'run','fingerprint':fp,'cacheKey':fp,'status':'failed'})),
        agent_storyboard_dispatches=SimpleNamespace(find_one=AsyncMock(return_value={'response':original['response']})),
        agent_storyboard_batches=SimpleNamespace(find_one=AsyncMock(side_effect=read),update_one=AsyncMock(side_effect=insert)))
    before=copy.deepcopy((s,original))
    before_view=await inventory(db,s,fx)
    view=before_view['rows'][0]['receivedTimelinePreview']
    assert before_view['reviewBatches']==1 and len(view['timeline'])==step_count
    for owner, token in [('other',view['previewId']),('owner','0'*64)]:
        with pytest.raises(ValueError):
            await save_received_deck(db,s,owner,1,token,kind='timeline')
    db.agent_storyboard_batches.update_one.assert_not_awaited()
    result=await save_received_deck(db,s,'owner',1,view['previewId'],kind='timeline')
    assert result['steps']==step_count and result['saved'] and not result['resumed'] and result['aiCalls']==0
    assert (s,docs[original['_id']])==before
    assert await save_received_deck(db,s,'owner',1,view['previewId'],kind='timeline')=={**result,'alreadySaved':True}
    db.agent_storyboard_batches.update_one.assert_awaited_once()
    after=await inventory(db,s,fx)
    assert after['reusableBatches']==1 and after['reviewBatches']==0 and after['execution']['reservedCalls']==1
