"""No generation endpoints: read-only scope/cost previews, isolated drafts and CAS append."""
import copy,os
from datetime import datetime,timezone
from fastapi import Depends,HTTPException,Request
from routes.auth import require_agent_access
from routes.deps import db
from routes.agent_pilot import body,owned
from routes.projects_common import load_authorized_project
from services import pilot_continuation as service
from services.agent_remaining_cost import configured_rates
from services.film_exchange import usd_brl_reference

async def context(project_id,user):
    project=await load_authorized_project(project_id,user)
    base=await owned(project.get('agentSessionId',''),user)
    source=await owned((base.get('pilot') or {}).get('sourceSessionId',''),user)
    service.catalog(project,base,source)
    return project,base,source

async def linked(project_id,session_id,user):
    target,base,source=await context(project_id,user)
    child=await owned(session_id,user)
    if (child.get('continuation') or {}).get('targetProjectId')!=target['id']:raise HTTPException(404,'Continuação não encontrada neste curso.')
    stage=await load_authorized_project(child.get('projectId',''),user)
    return target,stage,child,service.catalog(target,base,source)[2]

def register(router):
    prefix='/agent/pilot-continuation/{project_id}'
    @router.get(prefix+'/options')
    async def options(project_id:str,user:dict=Depends(require_agent_access)):
        try:
            project,base,source=await context(project_id,user)
            plan,rows,remaining,completed=service.catalog(project,base,source)
        except ValueError as exc:raise HTTPException(409,str(exc))
        runs=await db.agent_sessions.find({'userId':user['user_id'],'continuation.targetProjectId':project_id},
            {'_id':0,'id':1,'step':1,'projectId':1,'continuation':1}).to_list(501)
        if len(runs)>500:raise HTTPException(409,'Muitas trilhas neste contexto; revise os rascunhos salvos.')
        included={h['sessionId'] for h in project.get('pilotContinuationHistory') or []}
        return {'projectId':project_id,'name':project['name'],'preservedSlides':len(project['course']['slides']),
            'modules':[{**r,'completed':r['unit'] in completed,'canAppend':r in remaining} for r in rows],
            'runs':[{**r,'included':r['id'] in included} for r in runs],
            'notice':'Visão do currículo original, sem gerar. Módulos não selecionados permanecem no rascunho completo. A seleção não valida pré-requisitos automaticamente: revise as dependências com o autor. Trilhas independentes geram cursos separados para exportar ao LMS.'}

    @router.post(prefix+'/preview')
    async def preview(project_id:str,request:Request,user:dict=Depends(require_agent_access)):
        data=await body(request)
        try:
            target,base,source=await context(project_id,user)
            _,view=service.prepare(target,base,source,data.get('moduleKeys'),await usd_brl_reference(),configured_rates(os.environ),os.environ,data.get('mode','continue'))
        except ValueError as exc:raise HTTPException(409,str(exc))
        return view

    @router.post(prefix+'/create')
    async def create(project_id:str,request:Request,user:dict=Depends(require_agent_access)):
        data=await body(request)
        if data.get('confirm') is not True:raise HTTPException(409,'Confirme o recorte e a revisão das dependências; isso não aprova geração.')
        try:
            target,base,source=await context(project_id,user)
            child,view=service.prepare(target,base,source,data.get('moduleKeys'),await usd_brl_reference(),configured_rates(os.environ),os.environ,data.get('mode','continue'))
        except ValueError as exc:raise HTTPException(409,str(exc))
        if data.get('previewId')!=view['previewId']:raise HTTPException(409,'Origem, destino ou seleção mudou; prepare outra prévia.')
        fresh=await db.projects.find_one({'id':project_id},{'_id':0})
        fresh_source=await owned(source['id'],user)
        if service.project_revision(fresh)!=service.project_revision(target) or service.pilots.source_revision(fresh_source)!=service.pilots.source_revision(source):raise HTTPException(409,'O curso ou rascunho mudou; nada foi gerado.')
        stamp=datetime.now(timezone.utc).isoformat()
        child.update(_id=child['id'],createdAt=stamp,updatedAt=stamp,projectId=None)
        await db.agent_sessions.update_one({'_id':child['id']},{'$setOnInsert':child},upsert=True)
        saved=await db.agent_sessions.find_one({'_id':child['id']},{'_id':0})
        if saved.get('userId')!=user['user_id'] or saved.get('continuation')!=child['continuation']:
            raise HTTPException(409,'Já existe uma continuação para esta posição. Reabra o rascunho salvo, sem duplicar gerações.')
        return {'id':saved['id'],'url':'/agent?draft='+saved['id'],'generated':False,'courseChanged':False}

    @router.post(prefix+'/append-preview')
    async def append_preview(project_id:str,request:Request,user:dict=Depends(require_agent_access)):
        data=await body(request)
        try:
            target,stage,child,remaining=await linked(project_id,data.get('sessionId',''),user)
            if any(h['sessionId']==child['id'] for h in target.get('pilotContinuationHistory') or []):return {'applied':True,'alreadyIncluded':True,'projectId':project_id}
            return await service.review_append(db,target,stage,child,remaining)
        except ValueError as exc:raise HTTPException(409,str(exc))

    @router.post(prefix+'/append')
    async def append(project_id:str,request:Request,user:dict=Depends(require_agent_access)):
        data=await body(request)
        if data.get('confirm') is not True:raise HTTPException(409,'Confirme a prévia final antes de incluir os novos slides.')
        try:
            target,stage,child,remaining=await linked(project_id,data.get('sessionId',''),user)
            return await service.append(db,target,stage,child,remaining,data.get('previewId'),user['user_id'])
        except ValueError as exc:raise HTTPException(409,str(exc))
