"""Separate explicit approval/start for missing-ID-only pilot text. No media routes."""
import asyncio,copy,threading,uuid
from datetime import datetime,timezone
from decimal import Decimal
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field
from routes.auth import require_agent_access
from routes.deps import db


class Approval(BaseModel):
    revision:str=Field(min_length=64,max_length=64)
    ceilingBrl:Decimal=Field(gt=0,le=1000,decimal_places=2)
    confirm:bool=False


class Start(BaseModel):
    approvalId:str=Field(min_length=36,max_length=36)
    resumeRevision:str|None=Field(default=None,min_length=64,max_length=64,pattern='^[a-f0-9]+$')
    confirmReviewed:bool=False
    additionalCeilingBrl:Decimal|None=Field(default=None,gt=0,le=1000,decimal_places=2)


def guard(s,user):
    from services.agent_pilot import assert_scope
    from services.simulator_permissions import restrict_config,restrict_structure
    if not s.get('pilot') or s.get('projectId') or s.get('storyboard') or s.get('step')!='structured':
        raise ValueError('Somente piloto próprio parado, sem Storyboard completo ou curso vinculado.')
    assert_scope(s)
    if restrict_structure(s['structure'],user)!=s['structure']:raise ValueError('Permissões incompatíveis com o recorte.')
    restricted=restrict_config(s.get('config'),user);original=copy.deepcopy(s.get('config') or {})
    restricted.pop('simulatorsAllowed',None);original.pop('simulatorsAllowed',None)
    if restricted!=original:raise ValueError('Permissões/configuração incompatíveis; revise sem gerar.')


def register(router):
    @router.post('/agent/sessions/{session_id}/approve-partial-storyboard')
    async def approve(session_id:str,data:Approval,user:dict=Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        from services.storyboard_partial_run import execution_plan
        from services.film_exchange import usd_brl_reference
        from services.llm_config import openai_text_model,simulator_generation_config
        from services.storyboard_inventory import inventory
        s=await _owned_diagnostic_session(session_id,user)
        try:guard(s,user)
        except ValueError as exc:raise HTTPException(409,str(exc))
        if s.get('partialStoryboardApproval'):raise HTTPException(409,'Já existe aprovação de retomada parcial; não será substituída ou reiniciada.')
        provider,_,sim_model=simulator_generation_config()
        current=await inventory(db,s,await usd_brl_reference(),openai_text_model(),sim_model,provider)
        q=current['quote']
        if not data.confirm or data.revision!=current['revision'] or not q['complete'] or q['brl'] is None:
            raise HTTPException(409,'Consulte e confirme o orçamento atual antes de gerar.')
        if Decimal(str(q['brl']))>data.ceilingBrl:raise HTTPException(409,'Provisão acima do teto aprovado. Nenhum envio autorizado.')
        try:plan=execution_plan(current)
        except ValueError as exc:raise HTTPException(409,str(exc))
        approval={'id':str(uuid.uuid4()),'ownerId':user['user_id'],'fingerprint':current['inputFingerprint'],
            'quote':q,'ceilingBrl':str(data.ceilingBrl),'remainingPlan':plan,
            'missingBatches':[r['batch'] for r in plan if r['missingIds'] is None or r['missingIds']],
            'reservedCalls':0,'reservedMicroUsd':0,'operations':[],'dispatches':[],
            'approvedAt':datetime.now(timezone.utc).isoformat()}
        changed=await db.agent_sessions.update_one({'id':session_id,'userId':user['user_id'],'structure':s['structure'],
            'config':s['config'],'step':'structured','updatedAt':s.get('updatedAt'),
            'partialStoryboardApproval':{'$exists':False}}, {'$set':{'partialStoryboardApproval':approval}})
        if changed.matched_count!=1:raise HTTPException(409,'O piloto mudou ou já possui aprovação. Nada foi reiniciado.')
        return {'approvalId':approval['id'],'approved':True,'generated':False}

    @router.post('/agent/sessions/{session_id}/start-partial-storyboard')
    async def start(session_id:str,data:Start,user:dict=Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session,_get_bg_db
        from services.storyboard_jobs import input_fingerprint,acquire_run,BatchStore
        s=await _owned_diagnostic_session(session_id,user)
        approval=s.get('partialStoryboardApproval') or {}
        if s.get('userId')!=user['user_id'] or approval.get('id')!=data.approvalId or approval.get('ownerId')!=user['user_id']:
            raise HTTPException(403,'Aprovação própria ausente.')
        reviewed=None
        if data.resumeRevision:
            from services.storyboard_reviewed_resume import resume_preview
            try:reviewed=await resume_preview(db,s)
            except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))
            if (not data.confirmReviewed or data.resumeRevision!=reviewed['revision'] or data.additionalCeilingBrl is None
                or Decimal(reviewed['additionalBrl'])>data.additionalCeilingBrl):
                raise HTTPException(409,'Confirme a prévia e o teto adicional atuais; nenhuma chamada iniciada.')
        elif approval.get('consumedAt'):
            return {'status':'processing' if s.get('step')=='storyboarding' else 'already_consumed','message':'Acompanhando a tentativa existente; nenhuma chamada repetida.'}
        # Read-only session recovery does not rewrite a stale persisted step.
        # reviewed was computed only after checking that no live lease exists.
        guarded=dict(s,step='structured') if reviewed and s.get('step')=='storyboarding' else s
        try:guard(guarded,user)
        except ValueError as exc:raise HTTPException(409,str(exc))
        fingerprint=input_fingerprint(s['contentText'],s['structure'],s['config'])
        if fingerprint!=approval['fingerprint']:raise HTTPException(409,'O rascunho mudou; nenhum envio autorizado.')
        database=_get_bg_db()
        run=await asyncio.to_thread(acquire_run,database,session_id,fingerprint)
        if run is None:return {'status':'processing','message':'Execução já ativa, sem duplicação.'}
        store=BatchStore(database,session_id,run)
        stamp=datetime.now(timezone.utc).isoformat()
        claim={'id':session_id,'userId':user['user_id'],'step':'structured','structure':s['structure'],
            'config':s['config'],'updatedAt':s.get('updatedAt'),'partialStoryboardApproval.id':approval['id'],
            'partialStoryboardApproval.consumedAt':{'$exists':False}}
        changes={'step':'storyboarding','storyboardRunId':run['runId'],'error':None,
            'storyboardProgress':{'batch':0,'total':len(approval['remainingPlan']),'message':'Retomada protegida: somente IDs faltantes, sem mídias.'},'updatedAt':stamp}
        if reviewed:
            claim.update(step={'$in':['structured','storyboarding']},partialStoryboardApproval=approval,
                         partialStoryboardResume={'$exists':False})
            claim.pop('partialStoryboardApproval.consumedAt')
            ticket=dict(reviewed,confirmedAt=stamp,runId=run['runId'],additionalCeilingBrl=str(data.additionalCeilingBrl))
            if reviewed.get('previousResumeRevision'):
                # Preserve every prior ticket and the same cost ledger. CAS makes
                # each fresh, reviewed remainder confirmation single-use too.
                claim['partialStoryboardResume']=s['partialStoryboardResume']
                claim['partialStoryboardResumeHistory']=s.get('partialStoryboardResumeHistory',{'$exists':False})
                changes['partialStoryboardResumeHistory.'+reviewed['revision']]=ticket
            else:changes['partialStoryboardResume']=ticket
        else:changes['partialStoryboardApproval.consumedAt']=stamp
        changed=await db.agent_sessions.update_one(claim,{'$set':changes})
        if changed.matched_count!=1:
            store.finish('interrupted');raise HTTPException(409,'A aprovação ou o piloto mudou; nenhum envio autorizado.')
        run_filter={'id':session_id,'userId':s['userId'],'structure':s['structure'],'config':s['config'],
            'storyboardRunId':run['runId'],'step':'storyboarding','partialStoryboardApproval.id':approval['id']}
        def worker():
            from services.storyboard_partial_run import assemble
            from services.ai_agent import generate_storyboard
            from services.storyboard_finalization import finalize_before_cleanup
            async def progress(index,total,message):
                store.check()
                changed=database.agent_sessions.update_one(run_filter,{'$set':{'storyboardProgress':{'batch':index,'total':total,'message':message}}})
                if changed.matched_count!=1:raise ValueError('Piloto alterado durante a execução; sem novas chamadas.')
            def succeeded(result):
                store.check()
                changed=database.agent_sessions.update_one(run_filter,{'$set':{'storyboard':result,'step':'storyboarded',
                    'error':None,'storyboardProgress':None,'updatedAt':datetime.now(timezone.utc).isoformat()}})
                if changed.matched_count!=1:raise ValueError('O piloto mudou; resultado não foi sobrescrito.')
                store.finish('completed',phase='completed_before_loop_cleanup')
            def failed(exc):
                try:
                    database.agent_sessions.update_one(run_filter,{'$set':{'step':'structured','storyboardProgress':None,
                        'error':'Retomada parcial interrompida, sem repetição automática. Respostas preservadas. '+str(exc)[:1500]}})
                finally:store.finish('failed',phase='failed_before_loop_cleanup')
            try:
                with store:
                    asyncio.run(finalize_before_cleanup(
                        lambda:assemble(database,s,run,approval,generate_storyboard,progress),
                        succeeded,failed,store.stop.set))
            except BaseException as exc:
                # Cleanup/import/persistence failure: guarded by the same runId.
                try:failed(exc)
                finally:store.stop.set()
        try:threading.Thread(target=worker,daemon=True).start()
        except Exception:
            store.finish('interrupted')
            await db.agent_sessions.update_one(run_filter,{'$set':{'step':'structured','error':'Não foi possível iniciar; aprovação preservada, sem reenvio.'}})
            raise HTTPException(503,'Não foi possível iniciar; nenhuma repetição automática.')
        return {'status':'processing','message':'Somente os IDs faltantes; teto reservado antes de cada envio e mídias bloqueadas.'}
    return approve,start
