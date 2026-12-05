import asyncio,copy,json,threading,time
from datetime import timedelta
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import pytest
from pymongo.errors import DuplicateKeyError
from services import analysis_jobs as jobs

def matches(doc,query):
    for key,value in query.items():
        if key=='$or':
            if not any(matches(doc,q) for q in value):return False
        elif isinstance(value,dict):
            actual=doc.get(key)
            for op,target in value.items():
                if op=='$ne' and actual==target:return False
                if op=='$exists' and (key in doc)!=target:return False
                if op=='$gt' and (actual is None or actual<=target):return False
                if op=='$lte' and (actual is None or actual>target):return False
        elif doc.get(key)!=value:return False
    return True
class Collection:
    def __init__(self):self.docs={};self.lock=threading.RLock()
    def insert_one(self,doc):
        with self.lock:
            if doc['_id'] in self.docs:raise DuplicateKeyError('duplicate')
            self.docs[doc['_id']]=copy.deepcopy(doc)
    def find_one(self,query,*args):
        with self.lock:return copy.deepcopy(next((d for d in self.docs.values() if matches(d,query)),None))
    def update_one(self,query,update,upsert=False):
        with self.lock:
            doc=next((d for d in self.docs.values() if matches(d,query)),None);existed=doc is not None
            if doc is None:
                if not upsert:return SimpleNamespace(matched_count=0)
                if query['_id'] in self.docs:raise DuplicateKeyError('duplicate')
                doc={'_id':query['_id']};self.docs[query['_id']]=doc
            doc.update(copy.deepcopy(update.get('$set',{})))
            return SimpleNamespace(matched_count=int(existed))
    def find_one_and_update(self,query,update,**kwargs):
        with self.lock:
            self.update_one(query,update,kwargs.get('upsert',False));return copy.deepcopy(self.docs[query['_id']])
class DB:
    def __init__(self):
        self.agent_sessions=Collection();self.agent_analysis_runs=Collection();self.agent_analysis_requests=Collection()
def session():return {'_id':'s','id':'s','userId':'u','step':'uploaded','contentText':'Empatia é compreender a perspectiva do outro.','fileName':'Empatia.docx','config':{'narrativeMode':'storytelling'},'storyboard':{'slides':[{'id':'original'}]}}
def reserve(db,s,request='click'):
    run=jobs.acquire(db,s,resume=True,request_id=request)['run']
    db.agent_sessions.insert_one({**s,'step':'analyzing','analysisRunId':run['runId'],'analysisInputHash':run['fingerprint']})
    return run

def test_legacy_restart_is_read_only_and_requires_explicit_resume():
    s={**session(),'step':'analyzing'};before=copy.deepcopy(s);db=DB()
    view=jobs.recovery_view(s,None)
    assert view['step']=='analysis_error' and view['analysisRecovery']['status']=='interrupted'
    assert s==before and jobs.acquire(db,s)['status']=='interrupted'
    assert jobs.acquire(db,s,resume=True,request_id='new')['status']=='claimed'

def test_concurrent_requests_claim_exactly_one_run():
    db=DB();s=session()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda i:jobs.acquire(db,s,request_id=str(i)),range(8)))
    assert sum(r['status']=='claimed' for r in results)==1
    assert sum(r['status']=='processing' for r in results)==7

def test_expired_request_never_restarts_silently_and_live_lease_cannot_be_stolen():
    db=DB();s=session();at=jobs.now();run=jobs.acquire(db,s,at=at,request_id='one')['run']
    assert jobs.acquire(db,s,force=True,resume=True,at=at,request_id='two')['status']=='processing'
    assert jobs.acquire(db,s,at=at+timedelta(seconds=200),request_id='three')['status']=='interrupted'
    assert jobs.acquire(db,s,resume=True,at=at+timedelta(seconds=200),request_id='four')['status']=='claimed'

def test_executor_saves_output_and_cache_without_touching_other_draft_fields():
    db=DB();s=session();run=reserve(db,s);calls=[]
    async def analyze(*a,**kw):calls.append((a,kw));return {'title':'Empatia','mainTopics':['Escuta ativa']}
    jobs.execute(db,s,run,analyze);jobs.execute(db,s,run,analyze)
    assert len(calls)==1 and calls[0][1]=={'single_attempt':True}
    stored=db.agent_sessions.find_one({'id':'s'})
    assert stored['step']=='analyzed' and stored['config']==s['config'] and stored['storyboard']==s['storyboard']
    assert jobs.acquire(db,s,force=True,request_id='click')['status']=='cached'
    db.agent_analysis_runs.docs['s'].update(status='completed',requestId='other',analysis={'title':'Outra'})
    # An old request follows the latest result without rolling it back.
    assert jobs.acquire(db,s,force=True,request_id='click')['analysis']['title']=='Outra'

def test_unknown_provider_result_requires_new_click_and_preserves_input():
    db=DB();s=session();run=reserve(db,s);calls=[]
    async def bad(*a,**kw):calls.append(1);raise TimeoutError('uncertain transport')
    jobs.execute(db,s,run,bad)
    assert len(calls)==1 and db.agent_analysis_runs.docs['s']['status']=='unknown'
    assert db.agent_sessions.docs['s']['contentText']==s['contentText']
    assert jobs.acquire(db,s,resume=True,request_id='click')['status']=='interrupted'
    assert jobs.acquire(db,s,resume=True,request_id='new-explicit-click')['status']=='claimed'

def test_sdk_executor_cleanup_does_not_delay_saved_analysis():
    db=DB();s=session();run=reserve(db,s);release=threading.Event()
    async def analyze(*a,**kw):
        asyncio.get_running_loop().run_in_executor(None,release.wait)
        return {'title':'Empatia'}
    worker=threading.Thread(target=jobs.execute,args=(db,s,run,analyze),daemon=True)
    try:
        worker.start();worker.join(1)
        assert not worker.is_alive()
        assert db.agent_sessions.docs['s']['step']=='analyzed'
    finally:release.set();worker.join(1)

def test_wall_clock_watchdog_fences_blocked_provider(monkeypatch):
    db=DB();s=session();run=reserve(db,s);release=threading.Event()
    monkeypatch.setattr(jobs,'CALL_TIMEOUT',0.01)
    monkeypatch.setattr(jobs,'HEARTBEAT_SECONDS',0.01)
    async def analyze(*a,**kw):
        release.wait(1)  # Simulate a blocking SDK operation ignoring async cancellation.
        return {'title':'Late output'}
    worker=threading.Thread(target=jobs.execute,args=(db,s,run,analyze),daemon=True)
    try:
        worker.start()
        deadline=time.monotonic()+1
        while db.agent_analysis_runs.docs['s']['status']=='running' and time.monotonic()<deadline:time.sleep(.01)
        assert db.agent_analysis_runs.docs['s']['status']=='unknown'
        assert db.agent_sessions.docs['s']['step']=='analysis_error'
    finally:release.set();worker.join(1)
    assert db.agent_sessions.docs['s']['step']=='analysis_error'

def test_saved_result_survives_lost_session_update_and_old_worker_is_fenced():
    db=DB();s=session();run=reserve(db,s)
    async def analyze(*a,**kw):return {'title':'Empatia'}
    original=db.agent_sessions.update_one
    def fail(*a,**kw):raise ConnectionError('session write lost')
    db.agent_sessions.update_one=fail
    jobs.execute(db,s,run,analyze)
    db.agent_sessions.update_one=original
    assert db.agent_analysis_runs.docs['s']['status']=='completed'
    assert jobs.recovery_view(db.agent_sessions.docs['s'],db.agent_analysis_runs.docs['s'])['step']=='analyzed'
    calls=[]
    db.agent_analysis_runs.docs['s'].update(status='running',runId='new')
    async def forbidden(*a,**kw):calls.append(1)
    jobs.execute(db,s,run,forbidden)
    assert not calls

@pytest.mark.asyncio
async def test_analysis_has_no_hidden_provider_retries_or_fallback(monkeypatch):
    from services import ai_agent
    calls=[];params=[]
    class Chat:
        def with_params(self,**kw):params.append(kw);return self
        async def send_message(self,m):calls.append(m.text);raise TimeoutError('timeout')
    monkeypatch.setattr(ai_agent,'_new_chat',lambda *a,**k:Chat())
    with pytest.raises(RuntimeError,match='repetição automática'):
        await ai_agent.analyze_content('s','Empatia','Empatia.docx',single_attempt=True)
    assert len(calls)==1 and params[0]['num_retries']==params[0]['max_retries']==0

def test_guide_describes_credit_uncertainty_and_no_automatic_resubmission():
    from services.creator_guide import GUIDE
    text=' '.join(next(t for t in GUIDE if t['id']=='analysis-recovery')['steps'])
    assert 'pode ter consumido créditos' in text and 'não o reenvia silenciosamente' in text
