"""Read-only pilot review and explicit child-draft/approval writes. No generation."""
import json
import os
import uuid
from datetime import datetime,timezone
from fastapi import Depends,HTTPException,Request
from routes.auth import require_agent_access
from routes.deps import db
from services import agent_pilot as service
from services.agent_remaining_cost import configured_rates,money
from services.film_exchange import usd_brl_reference


async def owned(ident,user):
    from routes.agent import _owned_diagnostic_session
    return await _owned_diagnostic_session(ident,user)


async def body(request):
    raw=await request.body()
    if len(raw)>32000:raise HTTPException(413,'Seleção muito grande.')
    try:
        value=json.loads(raw)
        if not isinstance(value,dict):raise ValueError()
        return value
    except (ValueError,TypeError):raise HTTPException(422,'Pedido inválido.')


def register(router):
    @router.get('/agent/sessions/{session_id}/module-distribution-status')
    async def distribution_status(session_id:str,user:dict=Depends(require_agent_access)):
        from services import module_distribution as distribution
        s=await owned(session_id,user)
        return distribution.receipt(s) if s.get(distribution.SNAPSHOT) else {'applied':False}

    @router.get('/agent/sessions/{session_id}/module-distribution-backup')
    async def distribution_backup(session_id:str,user:dict=Depends(require_agent_access)):
        from fastapi.responses import JSONResponse
        from services import module_distribution as distribution
        s=await owned(session_id,user)
        return JSONResponse(distribution.backup(s),headers={'Content-Disposition':'attachment; filename="rascunho-original.json"','Cache-Control':'no-store'})

    @router.post('/agent/sessions/{session_id}/module-distribution-preview')
    async def distribution_preview(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        from services import module_distribution as distribution
        s=await owned(session_id,user);data=await body(request)
        if user.get('role')=='aprovador':raise HTTPException(403,'Este perfil não reorganiza rascunhos.')
        try:
            _,result=distribution.preview(s,data.get('plan'));return result
        except (ValueError,TypeError) as exc:raise HTTPException(409,str(exc))

    @router.post('/agent/sessions/{session_id}/module-distribution-apply')
    async def distribution_apply(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        from services import module_distribution as distribution
        s=await owned(session_id,user);data=await body(request)
        if user.get('role')=='aprovador':raise HTTPException(403,'Este perfil não reorganiza rascunhos.')
        try:return await distribution.apply(db,s,data.get('plan'),data.get('previewId'),data.get('confirm'))
        except (ValueError,TypeError) as exc:raise HTTPException(409,str(exc))

    @router.get('/agent/sessions/{session_id}/pilot-options')
    async def options(session_id:str,user:dict=Depends(require_agent_access)):
        s=await owned(session_id,user)
        try:return {'modules':service.catalog(s),'pilot':s.get('pilot')}
        except ValueError as e:raise HTTPException(409,str(e))

    @router.post('/agent/sessions/{session_id}/pilot-preview')
    async def preview(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        s=await owned(session_id,user);data=await body(request)
        try:
            _,result=service.preview(s,data.get('moduleKeys'),await usd_brl_reference(),configured_rates(os.environ),os.environ)
            return result
        except (ValueError,TypeError) as e:raise HTTPException(409,str(e))

    @router.post('/agent/sessions/{session_id}/pilot-create')
    async def create(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        s=await owned(session_id,user);data=await body(request)
        if data.get('confirm') is not True:raise HTTPException(400,'Confirme a criação do rascunho piloto; isso não aprova gastos.')
        try:return await service.create(db,s,data.get('moduleKeys'),data.get('previewId'),user['user_id'])
        except (ValueError,TypeError) as e:raise HTTPException(409,str(e))

    @router.get('/agent/sessions/{session_id}/pilot-review')
    async def review(session_id:str,user:dict=Depends(require_agent_access)):
        s=await owned(session_id,user)
        if not s.get('pilot'):raise HTTPException(404,'Esta sessão não é um piloto.')
        try:
            return {'pilot':s['pilot'],'estimate':service.estimate(s,await usd_brl_reference(),configured_rates(os.environ),os.environ),
                'attemptUsed':bool((s.get('pilotStoryboardApproval') or {}).get('consumedAt'))}
        except ValueError as e:raise HTTPException(409,str(e))

    @router.post('/agent/sessions/{session_id}/pilot-approve-storyboard')
    async def approve(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        s=await owned(session_id,user);data=await body(request)
        if not s.get('pilot'):raise HTTPException(404,'Esta sessão não é um piloto.')
        if s.get('projectId') or s.get('step') in service.BUSY or (s.get('pilotStoryboardApproval') or {}).get('consumedAt'):
            raise HTTPException(409,'Já existe uma execução ou tentativa consumida; não será iniciada outra automaticamente.')
        try:current=service.estimate(s,await usd_brl_reference(),configured_rates(os.environ),os.environ)
        except ValueError as e:raise HTTPException(409,str(e))
        if data.get('confirm') is not True or current['id']!=data.get('quoteId') or not current['storyboard']['complete']:
            raise HTTPException(409,'Revise o orçamento completo do Storyboard e confirme a autorização.')
        ceiling=money(data.get('ceilingBrl'))
        if ceiling is None or ceiling<money(current['storyboard']['brl']):raise HTTPException(400,'O limite não cobre a provisão do Storyboard.')
        approval={'id':str(uuid.uuid4()),'revision':service.storyboard_revision(s),'estimate':current,
            'ceilingBrl':float(ceiling),'approvedBy':user['user_id'],'approvedAt':datetime.now(timezone.utc).isoformat()}
        guard={'id':session_id,'userId':user['user_id'],'step':s.get('step'),'structure':s['structure'],
            'config':s.get('config'),'pilotStoryboardApproval.consumedAt':{'$exists':False}}
        result=await db.agent_sessions.update_one(guard,{'$set':{'pilotStoryboardApproval':approval}})
        if result.matched_count!=1:raise HTTPException(409,'O piloto mudou; prepare outra revisão.')
        return {'approved':True,'generated':False,'approvalId':approval['id']}
