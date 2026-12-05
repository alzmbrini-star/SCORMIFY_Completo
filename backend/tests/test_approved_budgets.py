import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from services.approved_budgets import snapshot,legacy_snapshot,within_period,report

AT='2026-12-05T12:00:00+00:00'
FX={'rate':5.5,'asOfDate':'2026-12-04','available':True}

class Cursor:
    def __init__(self,rows):self.rows=copy.deepcopy(rows)
    def __aiter__(self):
        async def iterator():
            for row in self.rows:yield row
        return iterator()
class Collection:
    def __init__(self,rows):self.rows=rows
    def find(self,*a):return Cursor(self.rows)
    async def find_one(self,query,*a):return next((r for r in self.rows if r.get('id')==query.get('id')),None)
class DB:
    def __init__(self,**collections):self.collections=collections;self.projects=Collection(collections.get('projects',[]))
    def __getitem__(self,key):return Collection(self.collections.get(key,[]))

def test_snapshot_keeps_quote_distinct_from_authorized_ceiling():
    doc={'id':'j','companyId':'owner','targetCompanyId':'client'}
    q={'id':'q','estimatedUsd':1,'exchange':copy.deepcopy(FX)}
    row=snapshot('music_jobs',doc,q,{'ceilingUsd':3,'ceilingBrl':17},AT)
    assert row['estimatedUsd']==1 and row['estimatedBrl']==5.5
    assert row['limitUsd']==3 and row['limitBrl']==17 and row['companyId']=='client'
    q['exchange']['rate']=999
    assert row['exchange']['rate']==5.5

def test_legacy_film_never_reprices_or_treats_limit_as_spend():
    film={'id':'f','budgetApproval':{'quoteId':'q','ceilingUsd':4.4,'at':AT}}
    row=legacy_snapshot('educational_films',film)
    assert row['estimatedUsd'] is None and row['estimatedBrl'] is None
    assert row['limitUsd']==4.4 and row['limitBrl'] is None
    assert legacy_snapshot('music_jobs',{'id':'not-approved','quote':{'estimatedUsd':100}}) is None
    assert legacy_snapshot('slidekiln_jobs',{'id':'not-approved','status':'awaiting_approval'}) is None

def test_date_limits_use_approval_time_inclusively_and_exclusively():
    assert within_period(AT,'2026-12-05','2026-12-06')
    assert not within_period(AT,'2026-12-06',None)
    assert not within_period('2026-12-06T00:00:00Z',None,'2026-12-06')
    assert not within_period('bad',None,None)

@pytest.mark.asyncio
async def test_all_sources_deduplicated_correct_company_original_fx_and_no_writes():
    sk={'id':'sk','companyId':'owner','targetCompanyId':'client','approvedAt':AT,'budget':{'maxUsd':1,'maxBrl':5.5,'exchange':FX},'status':'failed'}
    event=legacy_snapshot('slidekiln_jobs',sk);event['legacy']=False
    sk['approvedCostHistory']=[event,copy.deepcopy(event)]
    music={'id':'m','companyId':'owner','sourceProjectId':'p','approval':{'quoteId':'q','approvedAt':AT},'quote':{'id':'q','estimatedUsd':.2,'estimatedBrl':1.1,'exchange':FX},'status':'completed'}
    ppt={'id':'a','companyId':'client','approvedAt':AT,'budget':{'maxUsd':.1,'maxBrl':.55},'state':'review'}
    film={'id':'f','companyId':'client','revision':'new','budgetApproval':None,'status':'draft',
          'approvedCostHistory':[snapshot('educational_films',{'id':'f','companyId':'client'},{'id':'q','revision':'old','estimatedUsd':2,'exchange':FX},{},AT)]}
    originals=copy.deepcopy([sk,music,ppt,film])
    db=DB(slidekiln_jobs=[sk],music_jobs=[music],ppt_assessment_drafts=[ppt],educational_films=[film],projects=[{'id':'p','companyId':'client'}])
    result=await report(db,'2026-12-05','2026-12-06')
    assert len(result['rows'])==4 and not result['warnings']
    assert result['byCompany']['client']['count']==4
    assert result['byCompany']['client']['brl']==18.15
    assert result['byCompany']['client']['usd']==3.3
    assert any('Versão anterior' in r['status'] for r in result['rows'])
    assert [sk,music,ppt,film]==originals
    assert (await report(db,'2026-12-06',None))['rows']==[]

@pytest.mark.asyncio
async def test_unknown_amounts_and_companies_are_explicit_not_invented():
    doc={'id':'f','budgetApproval':{'quoteId':'q','ceilingUsd':4,'at':AT}}
    result=await report(DB(educational_films=[doc]))
    assert result['byCompany']['__unassigned__']['missingBrl']==1
    assert result['byCompany']['__unassigned__']['missingUsd']==1
    assert result['byCompany']['__unassigned__']['limitUsd']==4

@pytest.mark.asyncio
async def test_budget_report_does_not_change_consumption_totals_or_permissions(monkeypatch):
    from routes import cost_report as route
    db=SimpleNamespace()
    monkeypatch.setattr(route,'db',db)
    denied=await route.cost_report(user={'role':'editor'},from_date=None,to_date=None)
    assert not denied['companies'] and 'approvedBudgets' not in denied

def test_future_approval_snapshots_share_atomic_update_with_authorization():
    import ast
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]/'routes'
    for file in ['educational_films.py','music_studio.py','slidekiln.py','ppt_assessments.py']:
        tree=ast.parse((root/file).read_text(encoding='utf-8'))
        updates=[n for n in ast.walk(tree) if isinstance(n,ast.Dict) and any(isinstance(k,ast.Constant) and k.value=='$addToSet' for k in n.keys)]
        assert updates and any(any(isinstance(k,ast.Constant) and k.value=='$set' for k in d.keys) for d in updates)

@pytest.mark.asyncio
async def test_actual_report_keeps_approved_budget_separate_from_usage(monkeypatch):
    from routes import cost_report as route
    class ReportCursor(Cursor):
        async def to_list(self,length=None):return self.rows
    class ReportCollection(Collection):
        def find(self,*args):return ReportCursor(self.rows)
        def aggregate(self,*args):return ReportCursor([])
    class ReportDB(DB):
        def __init__(self,**kwargs):
            super().__init__(**kwargs);self.companies=ReportCollection([{'id':'client','name':'Cliente'}]);self.projects=ReportCollection([])
        def __getitem__(self,key):return ReportCollection(self.collections.get(key,[]))
    db=ReportDB(slidekiln_jobs=[{'id':'s','approvedAt':AT,'targetCompanyId':'client','budget':{'maxUsd':1,'maxBrl':5.5}}])
    monkeypatch.setattr(route,'db',db)
    monkeypatch.setattr(route,'_load_pricing',AsyncMock(return_value={'rates':route.DEFAULT_PRICING_USD,'usdToBrl':99,'kreaOverrides':{}}))
    result=await route.cost_report(user={'role':'super_admin'},from_date=None,to_date=None)
    company=next(c for c in result['companies'] if c['companyId']=='client')
    assert company['totalBrl']==0 and company['totalUsd']==0
    assert company['approvedBudgets']['brl']==5.5
    assert result['approvedBudgets']['rows'][0]['estimatedUsd']==1
    assert result['currency']=='BRL'
    assert result['accounting']['providerBilledBrl'] is None
    assert result['accounting']['usageIsPartialEstimate'] is True
    assert result['accounting']['addUsageAndApprovals'] is False

@pytest.mark.asyncio
async def test_pricing_rejects_nonfinite_values_without_writing(monkeypatch):
    from routes import cost_report as route
    from fastapi import HTTPException
    monkeypatch.setattr(route,'db',SimpleNamespace())
    for payload in [{'usdToBrl':float('nan')},{'usdToBrl':0},{'rates':{'tutor':float('inf')}},{'kreaOverrides':{'m':float('nan')}}]:
        with pytest.raises(HTTPException) as error:
            await route.update_pricing(payload,user={'role':'super_admin'})
        assert error.value.status_code==400

@pytest.mark.asyncio
async def test_tracked_usage_is_not_inflated_by_approvals_and_query_failures_are_visible(monkeypatch):
    from routes import cost_report as route
    class Cursor:
        def __init__(self,rows):self.rows=rows
        async def to_list(self,length=None):return self.rows
    class C:
        def __init__(self,name):self.name=name
        def find(self,*args):return Cursor([{'id':'c','name':'Cliente'}])
        def aggregate(self,*args):
            if self.name=='leonardo_generations':raise RuntimeError('offline test')
            return Cursor([{'_id':'c','count':15}] if self.name=='tutor_logs' else [])
    class ReportDB:
        def __getattr__(self,name):return C(name)
        def __getitem__(self,name):return C(name)
    monkeypatch.setattr(route,'db',ReportDB())
    monkeypatch.setattr(route,'_load_pricing',AsyncMock(return_value={'rates':route.DEFAULT_PRICING_USD,'usdToBrl':5,'kreaOverrides':{}}))
    import services.approved_budgets as budgets
    monkeypatch.setattr(budgets,'report',AsyncMock(return_value={'byCompany':{'c':{'brl':30.23,'count':9}},'rows':[]}))
    result=await route.cost_report(user={'role':'super_admin'},from_date=None,to_date=None)
    row=result['companies'][0]
    assert row['totalBrl']==0.38
    assert row['approvedBudgets']['brl']==30.23
    assert any('leonardo_generations' in w for w in result['usageWarnings'])
    assert result['accounting']['providerBilledBrl'] is None
