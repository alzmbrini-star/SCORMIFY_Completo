import copy
import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bs4 import BeautifulSoup
import pytest

from services.storyboard_flashcard_envelope import save_received_deck
from services.storyboard_inventory import inventory
from services.storyboard_jobs import input_fingerprint


@pytest.mark.asyncio
async def test_editorial_preview_and_exact_confirmation_preserve_original_and_budget():
    source={'id':'map','title':'Linha do tempo de atendimento','type':'timeline'}
    fx={'available':True,'rate':5.6779}
    session={'id':'draft','userId':'author','step':'structured','contentText':'Fonte',
             'config':{'visualCourseMode':'comic_course'},'structure':{'modules':[{'title':'M','slides':[source]}]}}
    fp=input_fingerprint(session['contentText'], session['structure'], session['config'])
    key=hashlib.sha256(f'draft:{fp}:1'.encode()).hexdigest()
    operation=hashlib.sha256(b'1:single-text-stage').hexdigest()
    session['storyboardSpendApproval']={'id':'old','ownerId':'author','fingerprint':fp,'consumedAt':'yesterday',
        'operations':[operation],'reservedCalls':1,'reservedMicroUsd':220000,'ceilingBrl':'32.48','quote':{'exchange':fx}}
    candidate={'_id':key+':candidate','sessionId':'draft','sourceIds':['map'],'response':'Não há etapas disponíveis.'}
    docs={candidate['_id']:candidate}
    async def read(query,*_):
        value=docs.get(query['_id'])
        return copy.deepcopy(value) if value and value['sessionId']==query['sessionId'] else None
    async def write(query,update,*,upsert):
        assert query=={'_id':key} and upsert and list(update)==['$setOnInsert']
        docs.setdefault(key,{'_id':key,**copy.deepcopy(update['$setOnInsert'])})
    db=SimpleNamespace(agent_sessions=SimpleNamespace(find_one=AsyncMock(return_value=session)),
        agent_storyboard_runs=SimpleNamespace(find_one=AsyncMock(return_value={
            'runId':'run','status':'failed','cacheKey':fp,'fingerprint':fp})),
        agent_storyboard_dispatches=SimpleNamespace(find_one=AsyncMock(return_value={'response':candidate['response']})),
        agent_storyboard_batches=SimpleNamespace(find_one=AsyncMock(side_effect=read),update_one=AsyncMock(side_effect=write)))
    stages=[{'label':f'Fase de trabalho {i}','text':f'Texto aprovado para a fase {i}, com explicação completa.',
             'example':f'Aplicação aprovada da fase {i} no atendimento ao cliente.'} for i in range(5)]
    before=copy.deepcopy((session,candidate))
    assert (await inventory(db,session,fx))['reviewBatches']==1
    view=await save_received_deck(db,session,'author',1,None,kind='timeline',editorial_steps=stages)
    assert view['notRecovered'] and view['format']=='substituição editorial' and view['timeline']==stages
    altered=copy.deepcopy(stages)
    altered[0]['text']+=' Outra frase não aprovada.'
    with pytest.raises(ValueError,match='prévia mudou'):
        await save_received_deck(db,session,'author',1,view['previewId'],kind='timeline',editorial_steps=altered)
    with pytest.raises(ValueError):
        await save_received_deck(db,session,'other',1,view['previewId'],kind='timeline',editorial_steps=stages)
    altered[0]['example']='<script>alert(1)</script> texto não admitido.'
    with pytest.raises(ValueError,match='somente texto'):
        await save_received_deck(db,session,'author',1,None,kind='timeline',editorial_steps=altered)
    db.agent_storyboard_batches.update_one.assert_not_awaited()
    outcome=await save_received_deck(db,session,'author',1,view['previewId'],kind='timeline',editorial_steps=stages)
    assert outcome=={'saved':True,'steps':5,'alreadySaved':False,'originalPreserved':True,
                     'aiCalls':0,'generated':False,'resumed':False}
    assert 'editorialRecovery' in docs[key] and 'envelopeRecovery' not in docs[key]
    slide=docs[key]['slides'][0]
    assert slide['id']=='map' and slide['title']==source['title']
    page=BeautifulSoup(slide['elements'][0]['htmlContent'],'html.parser')
    assert len(page.select('button[data-step]'))==len(page.select('article'))==5
    assert page.select_one('#progress').get_text()=='1 de 5'
    assert [article.h2.text for article in page.select('article')]==[row['label'] for row in stages]
    assert all(r['example'] in article.get_text() for r,article in zip(stages,page.select('article')))
    assert (session,docs[candidate['_id']])==before
    assert (await inventory(db,session,fx))['reusableBatches']==1
    assert (await save_received_deck(db,session,'author',1,view['previewId'],kind='timeline',editorial_steps=stages))['alreadySaved']
    db.agent_storyboard_batches.update_one.assert_awaited_once()
