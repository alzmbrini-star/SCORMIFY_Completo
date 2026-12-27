"""GET-only inventory, with separately approved protected execution endpoints."""
import copy
import uuid
from decimal import Decimal
from datetime import datetime,timezone
from pydantic import BaseModel,Field
from fastapi import Depends, HTTPException, Response
from routes.auth import require_agent_access
from routes.deps import db

class ApproveStoryboardSpend(BaseModel):
    revision:str=Field(min_length=64,max_length=64,pattern='^[a-f0-9]+$')
    ceilingBrl:Decimal=Field(gt=0,le=1000,decimal_places=2)
    confirm:bool=False

class StartStoryboardSpend(BaseModel):
    approvalId:str=Field(min_length=36,max_length=36)

class CompleteConceptualStoryboard(StartStoryboardSpend):
    confirmConceptual:bool=False

def register(router):
    @router.get('/agent/sessions/{session_id}/storyboard-inventory')
    async def inspect(session_id: str,user:dict=Depends(require_agent_access),response:Response=None):
        from routes.agent import _owned_diagnostic_session
        from services.simulator_permissions import restrict_config, restrict_structure
        from services.film_exchange import usd_brl_reference
        from services.llm_config import openai_text_model,simulator_generation_config
        from services.storyboard_inventory import inventory
        s=copy.deepcopy(await _owned_diagnostic_session(session_id,user))
        if response is not None:response.headers['Cache-Control']='no-store'
        if not s.get('structure'):raise HTTPException(409,'Prepare a estrutura antes de consultar os lotes.')
        s['config']=restrict_config(s.get('config'),user)
        s['structure']=restrict_structure(s['structure'],user)
        provider,_,sim_model=simulator_generation_config()
        try:return await inventory(db,s,await usd_brl_reference(),openai_text_model(),sim_model,provider)
        except ValueError as exc:raise HTTPException(409,str(exc)) from exc
    @router.post('/agent/sessions/{session_id}/approve-storyboard-spend')
    async def approve(session_id:str,data:ApproveStoryboardSpend,user:dict=Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        s=await _owned_diagnostic_session(session_id,user)
        if s.get('pilot') or s.get('projectId') or (s.get('storyboardSpendApproval') or {}).get('consumedAt'):
            raise HTTPException(409,'Rascunho já utilizado ou vinculado; não haverá aprovação repetida automática.')
        current=await inspect(session_id,user)
        q=current['quote']
        if not data.confirm or current['revision']!=data.revision or not q['complete'] or q['brl'] is None or q.get('executionSupported') is False:
            raise HTTPException(409,'Consulte o inventário atual e confirme o orçamento completo.')
        if Decimal(str(q['brl']))>data.ceilingBrl:raise HTTPException(409,'O orçamento excede o teto autorizado; nenhuma chamada enviada.')
        approval={'id':str(uuid.uuid4()),'ownerId':user['user_id'],'fingerprint':current['inputFingerprint'],
            'quote':q,'ceilingBrl':str(data.ceilingBrl),'reservedCalls':0,'reservedMicroUsd':0,'operations':[],'dispatches':[],
            'missingBatches':[r['batch'] for r in current['rows'] if r['status']=='missing'],
            'approvedAt':datetime.now(timezone.utc).isoformat()}
        changed=await db.agent_sessions.update_one({'id':session_id,'userId':user['user_id'],'structure':s['structure'],
            'config':s.get('config'),'step':s.get('step'),'updatedAt':s.get('updatedAt'),
            'storyboardSpendApproval.consumedAt':{'$exists':False}}, {'$set':{'storyboardSpendApproval':approval}})
        if changed.matched_count!=1:raise HTTPException(409,'O rascunho mudou; consulte novamente antes de aprovar.')
        return {'approved':True,'generated':False,'approvalId':approval['id']}

    @router.post('/agent/sessions/{session_id}/generate-storyboard-budgeted')
    async def start(session_id:str,data:StartStoryboardSpend,user:dict=Depends(require_agent_access)):
        from routes.agent import agent_generate_storyboard
        return await agent_generate_storyboard(session_id,None,user=user,budget_approval_id=data.approvalId)
    @router.post('/agent/sessions/{session_id}/resume-storyboard-budgeted')
    async def resume(session_id:str,data:StartStoryboardSpend,user:dict=Depends(require_agent_access)):
        from routes.agent import agent_generate_storyboard
        return await agent_generate_storyboard(session_id,None,user=user,budget_approval_id=data.approvalId,budget_resume=True)
    @router.post('/agent/sessions/{session_id}/complete-conceptual-storyboard-budgeted')
    async def conceptual(session_id:str,data:CompleteConceptualStoryboard,user:dict=Depends(require_agent_access)):
        if not data.confirmConceptual:raise HTTPException(409,'Confirme o uso conceitual das regras salvas, sem gerar arte ou repetir chamadas.')
        from routes.agent import agent_generate_storyboard
        return await agent_generate_storyboard(session_id,None,user=user,budget_approval_id=data.approvalId,budget_resume=True,budget_conceptual=True)
    return inspect
