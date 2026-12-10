import copy,hashlib
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from services.didactic_import_job import run,status,now
from test_didactic_structuring import docx

class Sessions:
    def __init__(self,data):self.data=data;self.writes=[]
    def matches(self,query):
        for key,value in query.items():
            actual=self.data
            for part in key.split('.'):actual=actual.get(part) if isinstance(actual,dict) else None
            if actual!=value:return False
        return True
    async def find_one(self,query):
        return copy.deepcopy(self.data) if self.matches(query) else None
    async def update_one(self,query,changes):
        if not self.matches(query):return SimpleNamespace(modified_count=0)
        self.writes.append(copy.deepcopy(changes))
        for key,value in changes.get('$set',{}).items():
            target=self.data;parts=key.split('.')
            for part in parts[:-1]:target=target.setdefault(part,{})
            target[parts[-1]]=copy.deepcopy(value)
        return SimpleNamespace(modified_count=1)

def pending(raw):
    sha=hashlib.sha256(raw).hexdigest()
    return {'id':sha[:24]+'_occ','filename':'Empatia.docx','sha256':sha,'rawFileId':'immutable-raw-test','occurrence':'occ'}

@pytest.mark.asyncio
async def test_job_preserves_original_reference_and_runs_only_once_without_project_writes():
    raw=docx();record={'id':'draft','userId':'u','step':'didactic_importing','didacticImportToken':'token','didacticImportStatus':'queued',
        'didacticPendingSources':[pending(raw)],'didacticExpectedFiles':1,'didacticImportConfig':{'contentMode':'didactic_structuring','enabledResources':{}},'didacticImportPreviousStep':'created'}
    sessions=Sessions(record);database=SimpleNamespace(agent_sessions=sessions)
    reader=AsyncMock(return_value=raw);saver=AsyncMock(return_value={'assetProjectId':'temp','images':[]})
    await run(database,'draft','token',reader=reader,image_saver=saver)
    assert record['didacticImportStatus']=='completed' and record['step']=='structured'
    assert record['didacticSources'][0]['rawFileId']=='immutable-raw-test'
    assert record['didacticSources'][0]['id']==pending(raw)['id']
    assert all('data' not in i for i in record['didacticSources'][0]['images'])
    assert status(record)['structure']==record['structure']
    await run(database,'draft','token',reader=reader,image_saver=saver)
    assert reader.await_count==1 and saver.await_count==1
    assert not hasattr(database,'projects')

@pytest.mark.asyncio
async def test_failed_job_keeps_previous_structure_and_originals_for_manual_recovery():
    raw=docx();old={'modules':[{'title':'Anterior'}]}
    record={'id':'draft','step':'didactic_importing','structure':copy.deepcopy(old),'didacticImportToken':'t','didacticImportStatus':'queued',
        'didacticPendingSources':[pending(raw)],'didacticExpectedFiles':1,'didacticImportPreviousStep':'structured','didacticImportConfig':{}}
    database=SimpleNamespace(agent_sessions=Sessions(record))
    reader=AsyncMock(side_effect=ValueError('Synthetic storage failure'));saver=AsyncMock()
    await run(database,'draft','t',reader=reader,image_saver=saver)
    assert record['structure']==old and record['step']=='structured' and status(record)['canResume']
    assert record['didacticPendingSources'][0]['rawFileId']=='immutable-raw-test'
    saver.assert_not_awaited()

def test_heartbeat_lease_distinguishes_active_job_interruption_and_incomplete_upload():
    old=(datetime.now(timezone.utc)-timedelta(seconds=100)).isoformat()
    s={'didacticImportStatus':'processing','didacticImportHeartbeat':now(),'didacticPendingSources':[pending(docx())],'didacticExpectedFiles':1}
    assert status(s)['status']=='processing' and not status(s)['canResume']
    s['didacticImportHeartbeat']=old
    assert status(s)['status']=='interrupted' and status(s)['canResume']
    s['didacticExpectedFiles']=2;s['didacticImportStatus']='uploading'
    assert not status(s)['canResume'] and 'Reenvie' in status(s)['message']
