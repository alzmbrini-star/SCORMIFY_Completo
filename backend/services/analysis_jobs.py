"""Durable, input-scoped single-attempt analysis. Reads never submit AI calls."""
import asyncio
import copy
import hashlib
import json
import logging
import threading
import time
import uuid
from datetime import datetime,timedelta,timezone
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

LEASE_SECONDS=120
HEARTBEAT_SECONDS=15
CALL_TIMEOUT=110
RETRY_GUARD_SECONDS=150
logger=logging.getLogger(__name__)
MESSAGE=('A análise foi interrompida ou perdeu a confirmação do servidor. O arquivo e o rascunho foram preservados. '
         'Nenhuma chamada será repetida automaticamente. Retomar inicia uma nova tentativa; a chamada anterior pode ter consumido créditos.')

def now():return datetime.now(timezone.utc)
def as_date(value):
    if isinstance(value,str):
        try:value=datetime.fromisoformat(value.replace('Z','+00:00'))
        except ValueError:return None
    if not isinstance(value,datetime):return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

def fingerprint(session):
    return hashlib.sha256(json.dumps([session.get('contentText') or '',session.get('fileName') or ''],ensure_ascii=False).encode()).hexdigest()

def live(run,at=None):
    expiry=as_date((run or {}).get('leaseUntil'))
    return bool(run and run.get('status')=='running' and expiry and expiry>(at or now()))

def recovery_view(session,run):
    result=copy.deepcopy(session)
    if session.get('step')!='analyzing':return result
    if live(run):
        result['analysisRecovery']={'status':'running','message':'Análise em andamento; acompanhando a mesma execução.'}
    elif ((run or {}).get('status')=='completed' and run.get('analysis') and session.get('analysisInputHash')==run.get('fingerprint')
          and ('contentText' not in session or run.get('fingerprint')==fingerprint(session))):
        result.update(step='analyzed',analysis=copy.deepcopy(run['analysis']),analysisRecovery={'status':'recovered','message':'Resultado salvo recuperado sem nova chamada de IA.'})
    else:
        result.update(step='analysis_error',error=MESSAGE,analysisRecovery={'status':'interrupted','message':MESSAGE})
    return result

def acquire(database,session,force=False,resume=False,at=None,request_id=None):
    at=at or now();sid=session['id'];fp=fingerprint(session)
    previous=database.agent_analysis_runs.find_one({'_id':sid}) or {}
    if request_id:
        receipt_id=sid+':'+request_id
        try:
            database.agent_analysis_requests.insert_one({'_id':receipt_id,'sessionId':sid,'fingerprint':fp,'status':'reserved','createdAt':at})
        except DuplicateKeyError:
            receipt=database.agent_analysis_requests.find_one({'_id':receipt_id}) or {}
            # A delayed old click follows the current run, never rolls back
            # a newer completed analysis or replaces a running one.
            if previous.get('requestId')!=request_id:
                if live(previous,at):return {'status':'processing'}
                if previous.get('status')=='completed' and previous.get('fingerprint')==fp and previous.get('analysis'):
                    return {'status':'cached','analysis':copy.deepcopy(previous['analysis'])}
                return {'status':'interrupted','message':MESSAGE}
            if receipt.get('fingerprint')==fp and receipt.get('status')=='completed' and receipt.get('analysis'):
                return {'status':'cached','analysis':copy.deepcopy(receipt['analysis'])}
            if previous.get('requestId')==request_id and previous.get('fingerprint')==fp and previous.get('status')=='completed' and previous.get('analysis'):
                return {'status':'cached','analysis':copy.deepcopy(previous['analysis'])}
            return {'status':'processing'} if live(previous,at) else {'status':'interrupted','message':MESSAGE}
    if live(previous,at):return {'status':'processing'}
    if request_id and previous.get('requestId')==request_id:
        if previous.get('fingerprint')==fp and previous.get('status')=='completed' and previous.get('analysis'):
            return {'status':'cached','analysis':copy.deepcopy(previous['analysis'])}
        return {'status':'interrupted','message':MESSAGE}
    if not force and previous.get('fingerprint')==fp and previous.get('status')=='completed' and previous.get('analysis'):
        return {'status':'cached','analysis':copy.deepcopy(previous['analysis'])}
    uncertain=(previous.get('fingerprint')==fp and previous.get('status') in ('running','unknown','failed')) or (not previous and session.get('step')=='analyzing')
    if uncertain and not (resume or force):return {'status':'interrupted','message':MESSAGE}
    sent=as_date(previous.get('callStartedAt'))
    if previous.get('status')=='running' and sent and sent+timedelta(seconds=RETRY_GUARD_SECONDS)>at:
        return {'status':'processing'}
    run={'runId':uuid.uuid4().hex,'requestId':request_id,'fingerprint':fp,'status':'running','phase':'reserved',
         'leaseUntil':at+timedelta(seconds=LEASE_SECONDS),'updatedAt':at,'analysis':None,'callStartedAt':None}
    try:
        claimed=database.agent_analysis_runs.find_one_and_update(
            {'_id':sid,'$or':[{'status':{'$ne':'running'}},{'leaseUntil':{'$lte':at}},{'leaseUntil':{'$exists':False}}]},
            {'$set':run},upsert=True,return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:return {'status':'processing'}
    return {'status':'claimed','run':claimed}

def execute(database,session,run,analyze):
    sid=session['id'];owner={'_id':sid,'runId':run['runId'],'status':'running'}
    session_owner={'id':sid,'analysisRunId':run['runId'],'step':'analyzing','contentText':session.get('contentText')}
    stop=threading.Event();lost=threading.Event();started=time.monotonic()
    def fail_unknown(error_type):
        logger.warning('Analysis attempt ended without confirmed output session=%s run=%s type=%s',sid,run['runId'],error_type)
        failed=database.agent_analysis_runs.update_one(owner,{'$set':{'status':'unknown','errorType':error_type,'updatedAt':now(),'leaseUntil':now()}})
        if failed.matched_count:
            database.agent_sessions.update_one(session_owner,{'$set':{'step':'analysis_error','error':MESSAGE,'analysisRecovery':{'status':'interrupted','message':MESSAGE},'updatedAt':now().isoformat()}})
    def heartbeat():
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                if time.monotonic()-started>CALL_TIMEOUT+HEARTBEAT_SECONDS:
                    lost.set();fail_unknown('WallClockTimeout');return
                at=now()
                result=database.agent_analysis_runs.update_one(dict(owner,leaseUntil={'$gt':at}),{'$set':{'leaseUntil':at+timedelta(seconds=LEASE_SECONDS),'updatedAt':at}})
                if not result.matched_count:lost.set();return
            except Exception:lost.set();return
    thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
    try:
        # Persist intent before submitting. The unique owner may submit only once.
        at=now()
        claim=database.agent_analysis_runs.update_one(dict(owner,callStartedAt=None,leaseUntil={'$gt':at}),
              {'$set':{'callStartedAt':at,'phase':'request_sent','updatedAt':at}})
        if not claim.matched_count:return
        current=database.agent_sessions.find_one(session_owner,{'_id':0,'id':1})
        if not current:return
        logger.info('Analysis single attempt starting session=%s run=%s',sid,run['runId'])
        async def call():
            return await asyncio.wait_for(analyze(sid,session['contentText'],session.get('fileName',''),single_attempt=True),CALL_TIMEOUT)
        # asyncio.run waits for every SDK executor thread at shutdown, even
        # after the response/timeout. Those cleanup tasks must not hold this
        # persisted job open indefinitely.
        loop=asyncio.new_event_loop()
        try:analysis=loop.run_until_complete(call())
        finally:
            for task in asyncio.all_tasks(loop):task.cancel()
            loop.close()
        if lost.is_set():return
        saved=database.agent_analysis_runs.update_one(dict(owner,leaseUntil={'$gt':now()}),
            {'$set':{'status':'completed','phase':'saved','analysis':analysis,'updatedAt':now(),'leaseUntil':now()}})
        if saved.matched_count:
            logger.info('Analysis output saved session=%s run=%s',sid,run['runId'])
            if run.get('requestId'):
                database.agent_analysis_requests.update_one({'_id':sid+':'+run['requestId']},
                    {'$set':{'status':'completed','analysis':analysis,'updatedAt':now()}})
            database.agent_sessions.update_one(session_owner,{'$set':{'analysis':analysis,'step':'analyzed','error':None,'updatedAt':now().isoformat()}})
    except Exception as exc:
        # Unknown result means no retry/fallback here, even on transport timeout.
        fail_unknown(type(exc).__name__)
    finally:stop.set()
