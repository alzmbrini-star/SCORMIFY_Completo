import asyncio
import copy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import fitz
import pytest
from services import faithful_jobs as jobs, pdf_extractor
from services.faithful_memory import worker_memory_mb


def matches(row, query):
    for key, value in query.items():
        actual = row
        for part in key.split('.'):
            actual = actual.get(part) if isinstance(actual, dict) else None
        if isinstance(value, dict) and '$size' in value:
            if not isinstance(actual, list) or len(actual) != value['$size']: return False
        elif actual != value: return False
    return True


class Cursor:
    def __init__(self, rows): self.rows=iter(rows)
    def __aiter__(self): return self
    async def __anext__(self):
        try:return copy.deepcopy(next(self.rows))
        except StopIteration:raise StopAsyncIteration


class Collection:
    def __init__(self, rows=()): self.rows=copy.deepcopy(list(rows)); self.queries=[]; self.updates=[]
    async def find_one(self, query, projection=None):
        self.queries.append((query,projection))
        return next((copy.deepcopy(r) for r in self.rows if matches(r,query)), None)
    def find(self,query,projection=None):return Cursor(r for r in self.rows if matches(r,query))
    async def insert_one(self,row):self.rows.append(copy.deepcopy(row))
    async def update_one(self,query,update,upsert=False):
        self.updates.append((copy.deepcopy(query),copy.deepcopy(update)))
        row=next((r for r in self.rows if matches(r,query)),None)
        matched=row is not None
        if row is None and upsert:row=dict(query);self.rows.append(row)
        if row is not None:
            for key,value in update.get('$set',{}).items():
                node=row; parts=key.split('.')
                for part in parts[:-1]:node=node.setdefault(part,{})
                node[parts[-1]]=copy.deepcopy(value)
        return SimpleNamespace(matched_count=int(matched))


def database():
    return SimpleNamespace(agent_sessions=Collection([{'id':'s','rawFileGridFS':'source','fileName':'Original.pdf',
                                                      'userId':'author','companyId':'company'}]),
                           projects=Collection(), project_assets=Collection(), faithful_pages=Collection())


@pytest.fixture(autouse=True)
def clear_active():
    jobs.ACTIVE.clear()
    jobs.START_LOCK=asyncio.Lock()
    yield
    jobs.ACTIVE.clear()


@pytest.mark.asyncio
async def test_duplicate_click_and_restart_reuse_only_incomplete_same_source():
    db=database();session=db.agent_sessions.rows[0]
    first=await jobs.prepare(db,session,'Original')
    second=await jobs.prepare(db,session,'Original')
    assert first['launch'] and not second['launch']
    assert first['projectId']==second['projectId'] and len(db.projects.rows)==1
    jobs.ACTIVE.clear()  # Simulated process restart.
    recovered=await jobs.prepare(db,session,'Original')
    assert recovered['launch'] and recovered['projectId']==first['projectId']
    assert recovered['runId']!=first['runId']


@pytest.mark.asyncio
async def test_completed_edited_and_other_source_projects_are_never_replaced():
    for edited,source_changed in ((True,False),(False,True)):
        db=database();session=db.agent_sessions.rows[0]
        first=await jobs.prepare(db,session,'Original');jobs.ACTIVE.clear()
        if edited:db.projects.rows[0]['course']['slides']=[{'id':'original','questions':[1,2],'interactions':['keep']}]
        if source_changed:session['rawFileGridFS']='another-source'
        before=copy.deepcopy(db.projects.rows[0])
        second=await jobs.prepare(db,session,'New copy')
        assert second['projectId']!=first['projectId']
        assert db.projects.rows[0]==before and len(db.projects.rows)==2


@pytest.mark.asyncio
async def test_checkpoint_requires_saved_asset_and_exact_source_without_loading_binary():
    db=database();page={'page_num':1,'filename':'pdf_page_1.png','text':'Notes intact'}
    await jobs.save_page(db,'p','source',page)
    assert await jobs.completed_pages(db,'p','source')=={}
    db.project_assets.rows.append({'project_id':'p','filename':'pdf_page_1.png','data':'DO NOT READ'})
    assert await jobs.completed_pages(db,'p','source')=={1:page}
    assert await jobs.completed_pages(db,'p','another-source')=={}
    assert db.project_assets.queries[-1][1]=={'_id':1}


@pytest.mark.asyncio
async def test_resume_renders_only_missing_pages_in_original_order(tmp_path):
    source=tmp_path/'original.pdf'
    with fitz.open() as document:
        for i in range(3):document.new_page().insert_text((30,50),f'Original page {i+1}')
        document.save(source)
    original=source.read_bytes()
    completed={1:{'page_num':1,'filename':'pdf_page_1.png','text':'Persisted page 1'}}
    calls=[]
    render=pdf_extractor._faithful_isolated_page
    def track(*args):calls.append(args[1]);return render(*args)
    persist=AsyncMock()
    with patch.object(pdf_extractor,'_faithful_isolated_page',side_effect=track), patch.object(pdf_extractor.asyncio,'sleep',new=AsyncMock()):
        result=await pdf_extractor.extract_pdf_faithful(source,tmp_path/'images',page_cb=persist,completed_pages=completed)
    assert calls==[1,2] and persist.await_count==2
    assert [p['page_num'] for p in result['pages']]==[1,2,3]
    assert result['pages'][0]==completed[1] and source.read_bytes()==original


def test_container_memory_headroom_and_no_unsafe_child_when_busy():
    def values(current):
        return lambda path: str((512 if path.name=='memory.max' else current)*1024**2)
    with patch.object(Path,'read_text',values(280)):
        assert worker_memory_mb()==160
    with patch.object(Path,'read_text',values(340)):
        assert worker_memory_mb()==108
    with patch.object(Path,'read_text',values(400)):
        with pytest.raises(ValueError,match='memória livre'):worker_memory_mb()


@pytest.mark.asyncio
async def test_tutor_documents_explicit_resume_no_credits_and_no_existing_course_overwrite():
    from services.creator_guide import GUIDE
    text=' '.join(next(t['steps'] for t in GUIDE if t['id']=='agent-faithful'))
    for phrase in ('Retomar Modo Fiel','160 MiB','ponto de recuperação','nunca são sobrescritos','não usa créditos de IA'):
        assert phrase in text


@pytest.mark.asyncio
async def test_worker_failure_then_resume_reuses_durable_page_and_preserves_source(tmp_path, monkeypatch):
    from routes import pdf_import
    import motor.motor_asyncio
    from services import asset_store
    db=database();session=db.agent_sessions.rows[0];session['rawFileGridFS']='a'*24
    with fitz.open() as document:
        for i in range(2):document.new_page().insert_text((30,50),f'Original page {i+1}')
        raw=document.tobytes()
    class Client:
        def __getitem__(self,key):return db
        def close(self):pass
    class Bucket:
        async def open_download_stream(self,ident):
            return SimpleNamespace(length=len(raw),read=AsyncMock(side_effect=[raw,b'']),close=lambda:None)
    monkeypatch.setenv('MONGO_URL','mongodb://unused-test')
    monkeypatch.setenv('DB_NAME','unused-test')
    monkeypatch.setattr(motor.motor_asyncio,'AsyncIOMotorClient',lambda *a,**k:Client())
    monkeypatch.setattr(motor.motor_asyncio,'AsyncIOMotorGridFSBucket',lambda *a,**k:Bucket())
    monkeypatch.setattr(pdf_import,'PROJECTS_DIR',tmp_path)
    persisted=[]
    async def persist(local_db,pid,filename,path):
        persisted.append(filename)
        if filename=='pdf_page_2.png' and len(persisted)==2:return False
        db.project_assets.rows.append({'project_id':pid,'filename':filename})
        return True
    monkeypatch.setattr(asset_store,'store_asset_async',persist)
    first=await jobs.prepare(db,session,'Original')
    await pdf_import._background_faithful_render('s',first['projectId'],session['rawFileGridFS'],first['runId'])
    assert db.projects.rows[0]['faithfulStatus']['status']=='error'
    assert db.projects.rows[0]['faithfulStatus']['progress']>0
    assert db.projects.rows[0]['faithfulStatus']['completedPages']==1
    assert len(db.faithful_pages.rows)==1 and db.projects.rows[0]['course']['slides']==[]
    jobs.ACTIVE.clear()
    second=await jobs.prepare(db,session,'Original')
    await pdf_import._background_faithful_render('s',second['projectId'],session['rawFileGridFS'],second['runId'])
    project=db.projects.rows[0]
    assert second['projectId']==first['projectId'] and len(db.projects.rows)==1
    assert persisted==['pdf_page_1.png','pdf_page_2.png','pdf_page_2.png']
    assert project['faithfulStatus']['status']=='done' and project['faithfulStatus']['reusedPages']==1
    assert len(project['course']['slides'])==2 and len(db.faithful_pages.rows)==2
    assert session['rawFileGridFS']=='a'*24
    for query,update in db.projects.updates:
        state=update.get('$set',{}).get('faithfulStatus',{})
        if state.get('status')=='processing':
            assert query['course.slides']=={'$size':0}  # Late heartbeat cannot replace a terminal/edited course.
