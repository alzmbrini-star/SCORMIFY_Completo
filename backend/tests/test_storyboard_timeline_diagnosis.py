import copy
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.storyboard_inventory import inventory
from services.storyboard_jobs import input_fingerprint
from services.storyboard_timeline_diagnosis import diagnose_timeline

SOURCE={'id':'timeline-1','type':'timeline','title':'Mapeamento de Processos'}
PARTS=[
    'Identifique onde o fluxo começa e quem recebe a solicitação.',
    'Registre as decisões e mostre os caminhos possíveis para cada situação.',
    'Confira o resultado e combine a próxima revisão com o time.',
]
MARKDOWN='# '+SOURCE['title']+'\n\n'+'\n'.join(f'**Etapa {i}:** {text}' for i,text in enumerate(PARTS,1))


@pytest.mark.parametrize('receipt,expected',[
    (MARKDOWN,'texto ou Markdown fora do JSON'),
    ('```html\n<!doctype html><html><body><h1>'+SOURCE['title']+'</h1>'+
        ''.join(f'<p>Etapa {i}: {text}</p>' for i,text in enumerate(PARTS,1))+
        '<script>unsafe()</script></body></html>\n```','HTML enviado no lugar do JSON'),
    ('Resultado solicitado:\n```json\n'+json.dumps({'slides':[{**SOURCE,'elements':[
        {'type':'text','content': '\n'.join(f'Etapa {i}: {text}' for i,text in enumerate(PARTS,1))}]}]})+
        '\n```','JSON em bloco delimitado'),
])
def test_complete_alternate_formats_are_plain_read_only_previews(receipt,expected):
    result=diagnose_timeline(receipt,SOURCE)
    assert result['format']==expected and result['readOnly'] and result['aiCalls']==0
    assert result['recoverable'] and [s['text'] for s in result['preview']]==PARTS
    assert 'unsafe()' not in str(result) and 'previewId' not in result


@pytest.mark.parametrize('receipt',[MARKDOWN.replace(SOURCE['title'],'Outro slide'), MARKDOWN[:-12],
    '```json\n{"slides":[', '{"slides": ["incompleto"','<html><body>'+MARKDOWN,
    MARKDOWN.replace('Etapa 2:','Etapa 8:'), '{"id":1,"id":2}', ''])
def test_unbound_or_incomplete_text_never_becomes_a_preview(receipt):
    result=diagnose_timeline(receipt,SOURCE)
    assert not result['recoverable'] and 'preview' not in result and result['issue']


@pytest.mark.asyncio
async def test_inventory_never_writes_or_shows_an_unmatched_receipt():
    session={'id':'draft','userId':'u','step':'structured','config':{'visualCourseMode':'comic_course'},
             'contentText':'Fonte','structure':{'modules':[{'title':'M','slides':[SOURCE]}]}}
    fp=input_fingerprint(session['contentText'],session['structure'],session['config'])
    op=hashlib.sha256(b'1:single-text-stage').hexdigest()
    cache=hashlib.sha256(f'draft:{fp}:1'.encode()).hexdigest()
    fx={'available':True,'rate':5.6779}
    session['storyboardSpendApproval']={'id':'approval','ownerId':'u','fingerprint':fp,'consumedAt':'before',
        'operations':[op],'reservedCalls':1,'reservedMicroUsd':220000,'ceilingBrl':'32.48','quote':{'exchange':fx}}
    candidate={'_id':cache+':candidate','sessionId':'draft','sourceIds':[SOURCE['id']],'response':MARKDOWN}
    before=copy.deepcopy((session,candidate))
    async def read(query,*_):
        return copy.deepcopy(candidate) if query=={'_id':candidate['_id'],'sessionId':'draft'} else None
    lookup=AsyncMock(return_value={'response':MARKDOWN})
    db=SimpleNamespace(agent_storyboard_runs=SimpleNamespace(find_one=AsyncMock(return_value={
        'runId':'r','status':'failed','cacheKey':fp,'fingerprint':fp})),
        agent_storyboard_batches=SimpleNamespace(find_one=AsyncMock(side_effect=read)),
        agent_storyboard_dispatches=SimpleNamespace(find_one=lookup))
    result=await inventory(db,session,fx)
    row=result['rows'][0]
    assert row['status']=='response_saved_review' and row['receivedTimelineDiagnosis']['recoverable']
    assert 'receivedTimelinePreview' not in row and (session,candidate)==before
    lookup.return_value={'response':'Resposta vinculada a outro envio'}
    suspect=(await inventory(db,session,fx))['rows'][0]
    assert 'receivedTimelineDiagnosis' not in suspect and PARTS[0] not in repr(suspect)


@pytest.mark.asyncio
async def test_get_inventory_diagnostic_response_is_private(monkeypatch):
    from fastapi import APIRouter, Response
    from routes import agent, storyboard_inventory
    from services import film_exchange, storyboard_inventory as inventory_service
    owned={'id':'mine','config':{},'structure':{'modules':[]}}
    owner=AsyncMock(return_value=owned)
    monkeypatch.setattr(agent,'_owned_diagnostic_session',owner)
    monkeypatch.setattr(film_exchange,'usd_brl_reference',AsyncMock(return_value={}))
    monkeypatch.setattr(inventory_service,'inventory',AsyncMock(return_value={'readOnly':True}))
    router=APIRouter()
    inspect=storyboard_inventory.register(router)
    response=Response()
    assert await inspect('mine',{'user_id':'u','role':'admin'},response)=={'readOnly':True}
    assert response.headers['cache-control']=='no-store'
    assert router.routes[0].methods=={'GET'}
    assert any(d.call==storyboard_inventory.require_agent_access for d in router.routes[0].dependant.dependencies)
    owner.assert_awaited_once_with('mine',{'user_id':'u','role':'admin'})
