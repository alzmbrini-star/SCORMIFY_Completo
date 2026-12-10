import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from test_didactic_structuring import session
from services.didactic_organization import input_plan,proposal,quote,fingerprint
from services.didactic_structuring import validate,build_storyboard
from test_agent_remaining_cost import FX
RATE={'assessment_text':{'model':'gpt-4o','unitUsd':.07,'source':'TEST ONLY'}}

def test_quote_and_reference_only_proposal_preserve_all_original_blocks(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','TEST_ONLY_NEVER_SEND')
    s=session();before=copy.deepcopy(s);prompt,aliases=input_plan(s)
    assert len(aliases)==len(s['didacticSources'][0]['blocks'])
    q=quote(s,FX,RATE);assert q['complete'] and q['estimatedBrl']==round(.07*FX['rate'],2)
    result=proposal(s,{'modules':[{'title':'Módulo organizado','blockIds':list(aliases)}]},aliases)
    revised={**s,'structure':result,'storyboard':build_storyboard(result,s['didacticSources'],'docximport_test')}
    validate(revised);assert s==before
    assert [r for sl in revised['storyboard']['slides'] for r in sl.get('didacticSourceBlocks',[])]==list(aliases.values())

@pytest.mark.parametrize('kind',['omit','repeat','unknown','reorder'])
def test_invalid_model_references_cannot_erase_or_invent_content(kind):
    s=session();before=copy.deepcopy(s);_,aliases=input_plan(s);ids=list(aliases)
    ids={'omit':ids[:-1],'repeat':ids+[ids[0]],'unknown':ids+['foreign'],'reorder':list(reversed(ids))}[kind]
    with pytest.raises(ValueError):proposal(s,{'modules':[{'title':'Organização','blockIds':ids}]},aliases)
    assert s==before

def test_missing_tariffs_busy_and_large_inventories_are_not_free_or_auto_retried(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','TEST_ONLY_NEVER_SEND')
    s=session();assert not quote(s,FX,{})['complete']
    s['didacticOrganizationRun']={'status':'running'}
    assert not quote(s,FX,RATE)['complete']
    s=session();s['didacticSources'][0]['blocks']*=30
    assert not quote(s,FX,RATE)['complete']

def test_budget_approval_snapshots_do_not_double_count_or_mistake_review_as_spend():
    from services.approved_budgets import legacy_snapshot,snapshot
    assert legacy_snapshot('agent_sessions',{'id':'draft','approvedAt':'2026-12-10T00:00:00Z'}) is None
    q={'id':'q','estimatedUsd':.07,'estimatedBrl':.40,'exchange':FX}
    a=snapshot('agent_sessions',{'id':'draft','companyId':'c'},q,{'revision':'r','ceilingBrl':1},'2026-12-10T00:00:00Z')
    b=snapshot('agent_sessions',{'id':'draft','companyId':'c'},q,{'revision':'r','ceilingBrl':1},'2026-12-10T00:01:00Z')
    assert a['id']==b['id'] and a['estimatedBrl']==.4 and a['limitBrl']==1

def test_endpoint_reserves_before_one_model_call_and_keeps_proposal_unapplied(setup,monkeypatch):
    client,s,update=setup
    from routes import didactic_structuring as route
    import services.didactic_organization as organization
    import services.agent_remaining_cost as costs
    import services.film_exchange as fx
    monkeypatch.setenv('OPENAI_API_KEY','TEST_ONLY_NEVER_SEND')
    monkeypatch.setattr(costs,'configured_rates',lambda _:RATE);monkeypatch.setattr(fx,'usd_brl_reference',AsyncMock(return_value=FX))
    sequence=[]
    async def record(*a,**k):sequence.append('ledger')
    async def ask(_):sequence.append('model');return {'modules':[{'title':'Proposta','blockIds':list(input_plan(s)[1])}]}
    model=AsyncMock(side_effect=ask);monkeypatch.setattr(organization,'ask',model)
    route.db.didactic_organization_runs=SimpleNamespace(insert_one=AsyncMock(side_effect=record),update_one=AsyncMock())
    q=client.get('/agent/sessions/draft/didactic-organization-quote').json()['quote'];model.assert_not_awaited()
    assert client.post('/agent/sessions/draft/didactic-organization-propose',json={'quoteId':q['id'],'ceilingBrl':1}).status_code==409
    before=copy.deepcopy(s)
    result=client.post('/agent/sessions/draft/didactic-organization-propose',json={'confirm':True,'quoteId':q['id'],'ceilingBrl':1})
    assert result.status_code==200 and result.json()['applied'] is False and s==before
    assert sequence==['ledger','model'] and model.await_count==1
    s['didacticOrganizationRun']={'status':'running'}
    assert client.post('/agent/sessions/draft/didactic-organization-propose',json={'confirm':True,'quoteId':q['id'],'ceilingBrl':1}).status_code==409
    assert model.await_count==1

# Reuse the isolated ownership/database fixture; no live database/provider calls.
from test_didactic_structuring_routes import setup
