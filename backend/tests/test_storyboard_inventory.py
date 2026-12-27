import copy
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import APIRouter,HTTPException
from services.storyboard_inventory import inventory,planned_batches
from services.storyboard_jobs import input_fingerprint

FX={'available':True,'rate':5.7407,'asOfDate':'2026-12-11','source':'BCB'}

@pytest.mark.asyncio
async def test_sent_stage_uses_original_approval_not_new_quote_and_no_private_response():
    s=session();s['userId']='u';s['step']='structured'
    s['storyboardSpendApproval']={'id':'old-approval','ownerId':'u','fingerprint':input_fingerprint(s['contentText'],s['structure'],s['config']),
        'consumedAt':'then','ceilingBrl':'28.25','reservedCalls':1,'reservedMicroUsd':410000,
        'quote':{'exchange':FX},'dispatches':[{'batch':9,'stage':'rules','response':'DO NOT EXPOSE'}]}
    before=copy.deepcopy(s);result=await inventory(database(s),s,FX)
    assert s==before and result['rows'][8]['status']=='response_saved_review'
    assert result['execution']['approvalId']=='old-approval' and result['execution']['canResume']
    assert result['execution']['reservedBrl']==2.36 and result['execution']['reservedCalls']==1
    assert not result['quote']['complete'] and result['quote']['maximumCalls']==9
    assert 'DO NOT EXPOSE' not in str(result)
def session():
    types=['content','scenario','content','quiz','content','game','content','quiz','flashcard','content','case_study','quiz','content','simulator','summary']
    return {'id':'draft','contentText':'Base preservada','config':{},'structure':{'modules':[{'title':'M','slides':[{'id':str(i),'type':t,'title':'Tela '+str(i)} for i,t in enumerate(types)]}]}}
def database(s,docs=None,run=None):
    docs=docs or {}
    async def find(query,*args):
        value=docs.get(query['_id'])
        return copy.deepcopy(value) if value and all(value.get(k)==v for k,v in query.items()) else None
    return SimpleNamespace(agent_storyboard_runs=SimpleNamespace(find_one=AsyncMock(return_value=run)),
        agent_storyboard_batches=SimpleNamespace(find_one=AsyncMock(side_effect=find)))
def key(s,index):
    fp=input_fingerprint(s['contentText'],s['structure'],s['config'])
    return hashlib.sha256((s['id']+':'+fp+':'+str(index)).encode()).hexdigest()

@pytest.mark.asyncio
async def test_exact_batches_zero_writes_no_provider_and_full_quote(monkeypatch):
    from services import ai_agent
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:pytest.fail('No provider access'))
    s=session();before=copy.deepcopy(s)
    result=await inventory(database(s),s,FX)
    assert s==before
    assert (result['totalSlides'],result['totalBatches'],result['missingBatches'])==(15,10,10)
    assert result['quote']['maximumCalls']==13
    from decimal import Decimal,ROUND_CEILING
    q=result['quote'];expected=sum(Decimal(p['unitMicroUsd'])*p['maximumStages']/1000000 for p in q['dispatchPlan'])
    assert q['brl']==float((expected*Decimal(str(FX['rate']))).quantize(Decimal('.01'),rounding=ROUND_CEILING)) and q['complete']
    assert q['brl']<28.25
    assert result['readOnly'] and not result['generated'] and not result['approved']
    assert 'response' not in str(result)

@pytest.mark.asyncio
async def test_saved_and_received_are_never_quoted_as_paid_replacements():
    s=session();ident=key(s,1)
    _,batches=planned_batches(s['structure'])
    saved={'_id':ident,'sessionId':'draft','sourceIds':[v['id'] for v in batches[0]],'slides':copy.deepcopy(batches[0])}
    for slide in saved['slides']:
        slide['elements']=[{'type':'text','content':'Reconhecer as emoções permite fazer uma pausa, observar os sinais e escolher uma resposta consciente antes de agir.'}]
    candidate_id=key(s,2)+':candidate'
    candidate={'_id':candidate_id,'sessionId':'draft','response':'PRIVATE GENERATED RESPONSE'}
    result=await inventory(database(s,{ident:saved,candidate_id:candidate}),s,FX)
    assert result['reusableBatches']==1 and result['reviewBatches']==1 and result['missingBatches']==8
    assert not result['quote']['complete'] and result['quote']['brl'] is None
    assert result['quote']['maximumCalls']==11
    assert 'PRIVATE GENERATED' not in str(result)

@pytest.mark.asyncio
async def test_invalid_saved_batch_blocks_quote_without_mutating_or_relabeling():
    s=session();ident=key(s,1)
    saved={'_id':ident,'sessionId':'draft','sourceIds':['wrong'],'slides':[]}
    before=copy.deepcopy(saved)
    result=await inventory(database(s,{ident:saved}),s,FX)
    assert result['rows'][0]['status']=='review_required' and saved==before
    assert result['quote']['brl'] is None

@pytest.mark.asyncio
async def test_incompatible_cache_is_not_reused_and_unpriced_model_blocks():
    s=session();ident=key(s,1)
    doc={'_id':ident,'sessionId':'somebody_else','sourceIds':[],'slides':[]}
    result=await inventory(database(s,{ident:doc},run={'fingerprint':'older','cacheKey':'older'}),s,FX,model='unsupported')
    assert result['missingBatches']==10 and result['quote']['brl'] is None

@pytest.mark.asyncio
async def test_no_exchange_or_active_run_does_not_present_final_price():
    from services.storyboard_jobs import utcnow
    from datetime import timedelta
    s=session();run={'status':'running','leaseUntil':utcnow()+timedelta(seconds=60)}
    result=await inventory(database(s,run=run),s,{'available':False})
    assert result['quote']['brl'] is None and len(result['quote']['issues'])==2

@pytest.mark.asyncio
async def test_owner_access_is_checked_before_any_inventory_or_exchange(monkeypatch):
    from routes import agent,storyboard_inventory as route
    monkeypatch.setattr(agent,'_owned_diagnostic_session',AsyncMock(side_effect=HTTPException(403,'Acesso negado')))
    router=APIRouter();inspect=route.register(router)
    assert router.routes[0].methods=={'GET'}
    with pytest.raises(HTTPException) as err:await inspect('draft',{'user_id':'other'})
    assert err.value.status_code==403
    assert any(dep.call==route.require_agent_access for dep in router.routes[0].dependant.dependencies)

@pytest.mark.asyncio
async def test_flashcard_preview_requires_matching_reserved_response_and_leaves_lot_in_review():
    s=session();s['userId']='u';s['step']='structured';s['config']={'visualCourseMode':'comic_course'}
    _,batches=planned_batches(s['structure'])
    index=next(i for i,b in enumerate(batches,1) if len(b)==1 and b[0]['type']=='flashcard')
    slide=batches[index-1][0]
    operation=hashlib.sha256(f'{index}:single-text-stage'.encode()).hexdigest()
    fp=input_fingerprint(s['contentText'],s['structure'],s['config'])
    s['storyboardSpendApproval']={'id':'original','ownerId':'u','fingerprint':fp,'consumedAt':'prior',
        'operations':[operation],'reservedCalls':1,'reservedMicroUsd':220000,'ceilingBrl':'32.48','quote':{'exchange':FX}}
    raw=json.dumps({'kind':'cards','title':slide['title'],'intro':'Revise.',
                    'items':[{'front':f'Pergunta {i}', 'back':f'Resposta {i}'} for i in range(6)]})
    ident=key(s,index)+':candidate'
    candidate={'_id':ident,'sessionId':s['id'],'sourceIds':[slide['id']],'response':raw}
    db=database(s,{ident:candidate},run={'fingerprint':fp,'cacheKey':fp,'status':'failed'})
    lookup=AsyncMock(return_value={'response':raw});db.agent_storyboard_dispatches=SimpleNamespace(find_one=lookup)
    before=copy.deepcopy((s,candidate))
    result=await inventory(db,s,FX);row=result['rows'][index-1]
    assert row['status']=='response_saved_review' and row['flashcardEnvelopePreview']['deck']['items'][-1]['back']=='Resposta 5'
    assert result['execution']['reservedCalls']==1 and (s,candidate)==before and not result['quote']['complete']
    assert lookup.await_args.args[0]=={'_id':'original:'+operation,'approvalId':'original','operation':operation,'sessionId':'draft','ownerId':'u'}
    lookup.return_value={'response':'another response'}
    uncertain=(await inventory(db,s,FX))['rows'][index-1]
    assert 'flashcardEnvelopePreview' not in uncertain and 'Nada foi recuperado' in uncertain['flashcardEnvelopeIssue']


@pytest.mark.asyncio
async def test_save_received_cards_only_adds_owned_checkpoint_and_reuses_it():
    from services.resource_layouts import layout_ready, prepare_resource_slide
    from services.storyboard_flashcard_envelope import save_received_deck
    from services.storyboard_jobs import utcnow
    from datetime import timedelta

    s={'id':'draft','userId':'u','step':'structured','contentText':'Base preservada',
       'config':{'visualCourseMode':'comic_course'},'structure':{'modules':[{'title':'M',
       'slides':[{'id':str(i),'type':'flashcard','title':f'Prática {i+1}'} for i in range(26)]}]}}
    _,batches=planned_batches(s['structure'])
    index=9
    source=batches[index-1][0]
    fp=input_fingerprint(s['contentText'],s['structure'],s['config'])
    marker=hashlib.sha256(f'{index}:single-text-stage'.encode()).hexdigest()
    run={'_id':'draft','runId':'r','fingerprint':fp,'cacheKey':fp,'status':'failed'}
    s['storyboardSpendApproval']={'id':'approval','ownerId':'u','fingerprint':fp,'consumedAt':'prior',
                                'operations':[marker],'reservedCalls':9,'reservedMicroUsd':1980000,
                                'ceilingBrl':'32.48','quote':{'exchange':FX}}
    cards=[{'front':f'Pergunta {i}', 'back':f'Resposta original {i}'} for i in range(6)]
    deck={'kind':'cards','title':source['title'],'items':cards}
    checkpoint=key(s,index)
    original={'_id':checkpoint+':candidate','sessionId':'draft','sourceIds':[source['id']],
              'response':json.dumps(deck)}
    docs={original['_id']:original}
    for i, batch in enumerate(batches[:8],1):
        existing=key(s,i)
        docs[existing]={'_id':existing,'sessionId':'draft','sourceIds':[batch[0]['id']],
                        'slides':[prepare_resource_slide({**batch[0],'resourceLayout':{**deck,'title':batch[0]['title']}})]}
    db=database(s,docs,run)
    db.agent_sessions=SimpleNamespace(find_one=AsyncMock(return_value=s))
    db.agent_storyboard_dispatches=SimpleNamespace(find_one=AsyncMock(return_value={'response':original['response']}))
    async def insert(query, changes, *, upsert):
        assert upsert and query=={'_id':checkpoint} and set(changes)=={'$setOnInsert'}
        docs.setdefault(checkpoint,{'_id':checkpoint,**copy.deepcopy(changes['$setOnInsert'])})
    db.agent_storyboard_batches.update_one=AsyncMock(side_effect=insert)
    before=copy.deepcopy((s,docs))
    plan=await inventory(db,s,FX)
    assert (plan['reusableBatches'],plan['missingBatches'],plan['reviewBatches'])==(8,17,1)
    revision=plan['rows'][index-1]['flashcardEnvelopePreview']['previewId']
    for owner, allowed_revision in (('other',revision),('u','0'*64)):
        with pytest.raises(ValueError):
            await save_received_deck(db,s,owner,index,allowed_revision)
    run.update(status='running',leaseUntil=utcnow()+timedelta(minutes=2))
    with pytest.raises(ValueError):
        await save_received_deck(db,s,'u',index,revision)
    run['status']='failed'
    docs[checkpoint]={'_id':checkpoint,'sessionId':'draft','slides':[]}
    with pytest.raises(ValueError, match='checkpoint diferente'):
        await save_received_deck(db,s,'u',index,revision)
    del docs[checkpoint]
    assert (s,docs)==before
    db.agent_storyboard_batches.update_one.assert_not_awaited()
    outcome=await save_received_deck(db,s,'u',index,revision)
    assert outcome=={'saved':True,'cards':6,'alreadySaved':False,'originalPreserved':True,'aiCalls':0,'generated':False,'resumed':False}
    saved=docs[checkpoint]['slides'][0]
    assert saved['id']==source['id'] and layout_ready(saved)
    assert [{k:item[k] for k in ('front','back')} for item in saved['resourceLayout']['items']]==cards
    assert s==before[0] and {k:v for k,v in docs.items() if k!=checkpoint}==before[1]
    assert (await save_received_deck(db,s,'u',index,revision))['alreadySaved']
    db.agent_storyboard_batches.update_one.assert_awaited_once()
    refreshed=await inventory(db,s,FX)
    assert (refreshed['reusableBatches'],refreshed['missingBatches'],refreshed['reviewBatches'])==(9,17,0)
    assert refreshed['execution']['reservedCalls']==9


def test_tutor_explains_readonly_and_cost_envelope():
    from services.creator_guide import GUIDE
    text=' '.join(next(v for v in GUIDE if v['id']=='storyboard-inventory')['steps'])
    assert 'não reserva orçamento' in text and 'quatro etapas' in text and 'tributos' in text
