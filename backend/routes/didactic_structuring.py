"""Opt-in source import/review; uses Agent ownership and never edits projects."""
import asyncio
import copy
import json
import uuid
from fastapi import Depends,File,Form,HTTPException,UploadFile,Request,BackgroundTasks
from fastapi.responses import StreamingResponse
from routes.auth import require_agent_access
from routes.deps import db
from services.didactic_structuring import extract,public_source,build_structure,review_revision,validate

async def owned(session_id,user):
    from routes.agent import _owned_diagnostic_session
    return await _owned_diagnostic_session(session_id,user)

def register(router):
    @router.post('/agent/sessions/{session_id}/didactic-media-preview')
    async def save_media_preview(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        if session.get('projectId') or session.get('step')!='storyboarded' or (session.get('config') or {}).get('contentMode')!='didactic_structuring':raise HTTPException(409,'Salve somente escolhas da prévia de um novo rascunho.')
        raw=await request.body()
        if len(raw)>250000:raise HTTPException(413,'Prévia de mídia muito grande.')
        try:
            body=json.loads(raw);media=body['mediaConfig'];slides=session['storyboard']['slides']
            if body.get('slideIds')!=[s['id'] for s in slides] or not isinstance(media,dict):raise ValueError('A ordem dos slides mudou; reabra a prévia.')
            from services.didactic_structuring import validate_media
            from services.agent_assessments import media_options
            for key,value in media.items():
                if not isinstance(key,str) or not key.isdigit() or str(int(key))!=key or int(key)>=len(slides) or not isinstance(value,dict):raise ValueError('Escolha de mídia inválida.')
                media_options(slides[int(key)],value)
            validate_media(session,media)
        except (ValueError,KeyError,TypeError) as exc:raise HTTPException(422,str(exc)) from exc
        result=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'step':'storyboarded','storyboard':session['storyboard']},
            {'$set':{'mediaConfig':media,'generationBudgetApproval':None}})
        if not result.matched_count:raise HTTPException(409,'A prévia mudou durante o salvamento.')
        return {'saved':True,'generated':False,'approved':False}

    @router.get('/agent/sessions/{session_id}/didactic-organization-quote')
    async def organization_quote(session_id:str,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        if session.get('projectId') or (session.get('config') or {}).get('contentMode')!='didactic_structuring':raise HTTPException(409,'Use um novo rascunho de Estruturação Didática.')
        from services.didactic_organization import quote
        from services.agent_remaining_cost import configured_rates
        from services.film_exchange import usd_brl_reference
        import os
        return {'quote':quote(session,await usd_brl_reference(),configured_rates(os.environ)),'preview':session.get('didacticOrganizationPreview')}

    @router.post('/agent/sessions/{session_id}/didactic-organization-propose')
    async def organization_propose(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);body=await request.json()
        if session.get('projectId') or (session.get('config') or {}).get('contentMode')!='didactic_structuring':raise HTTPException(409,'Somente novos rascunhos.')
        from services.didactic_organization import quote,input_plan,ask,proposal
        from services.agent_remaining_cost import configured_rates,money
        from services.film_exchange import usd_brl_reference
        import os
        from datetime import datetime,timezone
        current=quote(session,await usd_brl_reference(),configured_rates(os.environ))
        ceiling=money(body.get('ceilingBrl'))
        if body.get('confirm') is not True or not current['complete'] or current['id']!=body.get('quoteId') or ceiling is None or ceiling<money(current['estimatedBrl']):
            raise HTTPException(409,'Revise e aprove o orçamento atual para uma única proposta IA.')
        run={'id':uuid.uuid4().hex,'status':'running','revision':current['revision'],'quote':current,'ceilingBrl':float(ceiling),
             'approvedAt':datetime.now(timezone.utc).isoformat(),'approvedBy':user.get('user_id') or user.get('id')}
        claimed=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'structure':session.get('structure'),'didacticOrganizationRun':session.get('didacticOrganizationRun')},
            {'$set':{'didacticOrganizationRun':run,'didacticOrganizationPreview':None},'$push':{'didacticOrganizationHistory':run}})
        if not claimed.modified_count:raise HTTPException(409,'A proposta já foi iniciada ou o rascunho mudou; não haverá chamada duplicada.')
        try:
            from services.approved_budgets import snapshot
            event=snapshot('didactic_organization_runs',{'id':run['id'],'companyId':session.get('companyId'),'filename':(session.get('config') or {}).get('title') or session.get('fileName')},
                current,{'quoteId':current['id'],'revision':current['revision'],'ceilingBrl':float(ceiling),'userId':run['approvedBy']},run['approvedAt'])
            await db.didactic_organization_runs.insert_one({**run,'companyId':session.get('companyId'),'sessionId':session_id,'approvedCostHistory':[event]})
            prompt,aliases=input_plan(session)
            structure=proposal(session,await ask(prompt),aliases)
            preview={'id':run['id'],'revision':current['revision'],'structure':structure}
            result=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'structure':session.get('structure'),'didacticOrganizationRun.id':run['id']},
                {'$set':{'didacticOrganizationRun.status':'completed','didacticOrganizationPreview':preview}})
            if not result.modified_count:raise ValueError('O rascunho mudou; a proposta não foi aplicada.')
            await db.didactic_organization_runs.update_one({'id':run['id']},{'$set':{'status':'completed'}})
            return {'preview':preview,'applied':False}
        except Exception as exc:
            await db.agent_sessions.update_one({'id':session_id,'didacticOrganizationRun.id':run['id']},{'$set':{'didacticOrganizationRun.status':'failed'}})
            await db.didactic_organization_runs.update_one({'id':run['id']},{'$set':{'status':'failed'}})
            raise HTTPException(422,'A proposta IA não pôde ser concluída/validada ('+type(exc).__name__+'). A estrutura original foi mantida; não houve repetição automática. A tentativa enviada pode consumir créditos.') from exc

    @router.post('/agent/sessions/{session_id}/didactic-organization-apply')
    async def organization_apply(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);body=await request.json()
        from services.didactic_organization import fingerprint
        preview=session.get('didacticOrganizationPreview') or {}
        if session.get('projectId') or body.get('confirm') is not True or body.get('previewId')!=preview.get('id') or preview.get('revision')!=fingerprint(session):
            raise HTTPException(409,'A prévia mudou; nada foi aplicado.')
        result=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'structure':session.get('structure'),'didacticOrganizationPreview':preview},
            {'$set':{'structure':preview['structure'],'storyboard':None,'step':'structured','didacticSourceApproval':None,'generationBudgetApproval':None,'didacticOrganizationPreview':None}})
        if not result.modified_count:raise HTTPException(409,'O rascunho mudou durante a confirmação.')
        return {'structure':preview['structure']}

    @router.post('/agent/sessions/{session_id}/didactic-image-upload')
    async def upload_illustration(session_id:str,file:UploadFile=File(...),user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        if session.get('projectId') or (session.get('config') or {}).get('contentMode')!='didactic_structuring':
            raise HTTPException(409,'Envie imagens adicionais somente no novo rascunho de Estruturação Didática.')
        import base64,hashlib,io
        from PIL import Image
        raw=await file.read(5_000_001)
        if len(raw)>5_000_000:raise HTTPException(422,'Use uma imagem de até 5 MB.')
        try:
            with Image.open(io.BytesIO(raw)) as image:
                width,height=image.size;fmt=image.format
                if width*height>40_000_000 or fmt not in ('PNG','JPEG','WEBP'):raise ValueError('Formato ou resolução não suportados.')
                image.verify()
        except (OSError,ValueError) as exc:raise HTTPException(422,'Use PNG, JPEG ou WebP válido, até 40 milhões de pixels.') from exc
        if len(session.get('didacticIllustrations') or [])>=100:raise HTTPException(422,'Limite de 100 imagens adicionais por rascunho.')
        sha=hashlib.sha256(raw).hexdigest();name='client_'+sha[:24]+'.'+{'PNG':'png','JPEG':'jpg','WEBP':'webp'}[fmt]
        asset_project=session['documentExtraction']['assetProjectId']
        await db.project_assets.update_one({'project_id':asset_project,'filename':name},{'$set':{'project_id':asset_project,'filename':name,
            'data':base64.b64encode(raw).decode(),'content_type':Image.MIME[fmt],'userId':session.get('userId'),'companyId':session.get('companyId')}},upsert=True)
        record={'url':'/api/projects/'+asset_project+'/assets/'+name,'filename':name,'originalName':file.filename,'sha256':sha,'width':width,'height':height,'origin':'client_upload'}
        result=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'documentExtraction.assetProjectId':asset_project},
            {'$addToSet':{'didacticIllustrations':record,'documentExtraction.images':{'filename':name,'width':width,'height':height,'additionalIllustration':True}},
             '$set':{'generationBudgetApproval':None}})
        if not result.matched_count:raise HTTPException(409,'A sessão mudou antes de vincular a imagem.')
        return record

    @router.get('/agent/sessions/{session_id}/didactic-structure-revision')
    async def structure_revision(session_id:str,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        from services.didactic_structuring import digest
        return {'structure':session.get('structure'),'revision':digest(session.get('structure') or {})}

    @router.post('/agent/sessions/{session_id}/didactic-organize')
    async def organize(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);body=await request.json()
        if (session.get('config') or {}).get('contentMode')!='didactic_structuring':raise HTTPException(409,'Este rascunho não usa Estruturação Didática.')
        if session.get('projectId') or session.get('step') not in ('structured','storyboarded'):
            raise HTTPException(409,'Organize somente a prévia de um rascunho novo.')
        from services.didactic_structuring import digest
        previous=session.get('structure') or {}
        if body.get('revision')!=digest(previous):raise HTTPException(409,'A estrutura mudou; reabra a prévia.')
        modules=body.get('modules')
        old={m['id']:m for m in previous.get('modules',[])}
        if not isinstance(modules,list) or sorted(m.get('id','') for m in modules if isinstance(m,dict))!=sorted(old):
            raise HTTPException(400,'Mantenha todos os módulos; não há remoção automática de conteúdo.')
        proposal=copy.deepcopy(previous)
        proposal['modules']=[]
        for item in modules:
            title=item.get('title')
            if not isinstance(title,str) or not 1<=len(title.strip())<=600:raise HTTPException(400,'Use títulos organizacionais de 1 a 600 caracteres.')
            proposal['modules'].append({**old[item['id']],'title':title.strip()})
        result=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'structure':previous},
            {'$set':{'structure':proposal,'storyboard':None,'didacticSourceApproval':None,'generationBudgetApproval':None,'step':'structured'}})
        if not result.modified_count and proposal!=previous:raise HTTPException(409,'A estrutura mudou durante a revisão.')
        return {'structure':proposal}

    @router.post('/agent/sessions/{session_id}/didactic-import')
    async def import_sources(session_id:str,background_tasks:BackgroundTasks,files:list[UploadFile]=File(...),settings:str=Form('{}'),user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        from services.didactic_import_job import status,now
        incomplete_stale=session.get('step')=='didactic_importing' and status(session)['status']=='interrupted' and not status(session).get('canResume')
        if session.get('projectId') or (session.get('step') in ('generating_course','storyboarding','structuring','didactic_importing') and not incomplete_stale):
            raise HTTPException(409,'Use um novo rascunho; nenhum curso existente será substituído.')
        if not 1<=len(files)<=4:raise HTTPException(400,'Envie de um a quatro arquivos por rascunho.')
        try:
            from routes.agent import AgentConfigUpdate
            config=AgentConfigUpdate(**json.loads(settings)).model_dump()
            config.update(contentMode='didactic_structuring',narrativeMode='standard',visualCourseMode='standard',narrationEnabled=False,
                          didacticHighlights=False,lessonBlockSuggestions=False,pedagogyComposition=True)
        except (ValueError,TypeError):raise HTTPException(400,'Configuração inválida.')
        token=uuid.uuid4().hex
        claim=await db.agent_sessions.update_one({'id':session_id,'step':session.get('step'),'projectId':None,'didacticImportToken':session.get('didacticImportToken')},
            {'$set':{'step':'didactic_importing','didacticImportToken':token,'didacticImportStatus':'uploading',
                     'didacticImportHeartbeat':now(),'didacticPendingSources':[],'didacticExpectedFiles':len(files)}})
        if not claim.modified_count:raise HTTPException(409,'Já há uma importação em andamento.')
        try:
            from motor.motor_asyncio import AsyncIOMotorGridFSBucket
            from services.didactic_import_job import run,now
            import hashlib
            from pathlib import Path
            bucket=AsyncIOMotorGridFSBucket(db,bucket_name='didactic_sources')
            pending=[];total=0
            for file in files:
                raw=await file.read(10_000_001);total+=len(raw)
                if len(raw)>10_000_000 or total>25_000_000:raise ValueError('Limite de 10 MB por arquivo e 25 MB no total. Nada será truncado.')
                filename=Path((file.filename or '').replace('\\','/')).name
                if Path(filename).suffix.lower() not in ('.docx','.pptx','.pdf'):raise ValueError('Use DOCX, PPTX ou PDF.')
                occurrence=uuid.uuid4().hex[:8]
                sha=hashlib.sha256(raw).hexdigest()
                raw_id=await bucket.upload_from_stream(filename,raw,metadata={'sessionId':session_id,'userId':session.get('userId')})
                pending.append({'id':sha[:24]+'_'+occurrence,'filename':filename,'rawFileId':str(raw_id),'sha256':sha,'occurrence':occurrence})
                await db.agent_sessions.update_one({'id':session_id,'didacticImportToken':token,'projectId':None},
                    {'$set':{'didacticPendingSources':pending,'didacticImportHeartbeat':now()}})
            result=await db.agent_sessions.update_one({'id':session_id,'didacticImportToken':token,'projectId':None},
                {'$set':{'didacticPendingSources':pending,'didacticImportConfig':config,'didacticImportPreviousStep':session.get('step','created'),
                         'didacticImportStatus':'queued','didacticImportHeartbeat':now(),'didacticImportMessage':'Originais salvos. Aguardando extração local.'}})
            if not result.modified_count:raise HTTPException(409,'O rascunho mudou durante o envio.')
            background_tasks.add_task(run,db,session_id,token)
            return {'status':'processing','message':'Originais preservados. Acompanhe a mesma importação; não é necessário reenviar.'}
        except (ValueError,TypeError,KeyError) as exc:
            await db.agent_sessions.update_one({'id':session_id,'didacticImportToken':token,'step':'didactic_importing'},
                {'$set':{'step':session.get('step','created'),'didacticImportStatus':'failed','didacticImportMessage':str(exc)[:500]}})
            raise HTTPException(422,str(exc)) from exc
        except Exception:
            await db.agent_sessions.update_one({'id':session_id,'didacticImportToken':token,'step':'didactic_importing'},
                {'$set':{'step':session.get('step','created'),'didacticImportStatus':'failed','didacticImportMessage':'Falha ao preservar o envio. Confira a importação salva antes de reenviar.'}})
            raise

    @router.get('/agent/sessions/{session_id}/didactic-import-status')
    async def import_status(session_id:str,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        from services.didactic_import_job import status
        return status(session)

    @router.post('/agent/sessions/{session_id}/didactic-import-resume')
    async def resume_import(session_id:str,request:Request,background_tasks:BackgroundTasks,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);body=await request.json()
        from services.didactic_import_job import status,run,now
        if session.get('projectId') or body.get('confirm') is not True or not session.get('didacticPendingSources') or not status(session).get('canResume'):
            raise HTTPException(409,'A importação está ativa, não tem originais salvos ou já pertence a um curso. Nada será duplicado.')
        token=uuid.uuid4().hex
        claimed=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'didacticImportToken':session.get('didacticImportToken'),'didacticImportHeartbeat':session.get('didacticImportHeartbeat')},
            {'$set':{'didacticImportToken':token,'didacticImportStatus':'queued','didacticImportHeartbeat':now(),'step':'didactic_importing','didacticImportMessage':'Retomando originais já salvos, sem IA.'}})
        if not claimed.modified_count:raise HTTPException(409,'A mesma importação já foi retomada.')
        background_tasks.add_task(run,db,session_id,token)
        return {'status':'processing'}

    @router.get('/agent/sessions/{session_id}/didactic-audit')
    async def audit(session_id:str,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        return {'sources':[{k:v for k,v in s.items() if k!='rawFileId'} for s in session.get('didacticSources',[])],
                'revision':review_revision(session),'blocking':[w for s in session.get('didacticSources',[]) for w in s.get('blocking',[])],
                'approved':(session.get('didacticSourceApproval') or {}).get('revision')==review_revision(session)}

    @router.get('/agent/sessions/{session_id}/didactic-original/{source_id}')
    async def original(session_id:str,source_id:str,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        source=next((s for s in session.get('didacticSources',[])+session.get('didacticPendingSources',[]) if s['id']==source_id),None)
        if not source:raise HTTPException(404,'Arquivo original não encontrado.')
        from bson import ObjectId
        from motor.motor_asyncio import AsyncIOMotorGridFSBucket
        stream=await AsyncIOMotorGridFSBucket(db,bucket_name='didactic_sources').open_download_stream(ObjectId(source['rawFileId']))
        async def chunks():
            while True:
                chunk=await stream.read(256*1024)
                if not chunk:break
                yield chunk
        return StreamingResponse(chunks(),media_type='application/octet-stream',headers={'X-Content-Type-Options':'nosniff'})

    @router.post('/agent/sessions/{session_id}/didactic-source-approval')
    async def approve(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);body=await request.json()
        if (session.get('config') or {}).get('contentMode')!='didactic_structuring':raise HTTPException(409,'Este rascunho não usa Estruturação Didática.')
        if session.get('projectId'):raise HTTPException(409,'Esta revisão não modifica cursos existentes.')
        try:validate(session)
        except ValueError as exc:raise HTTPException(409,str(exc))
        current=review_revision(session)
        if body.get('confirm') is not True or body.get('revision')!=current:raise HTTPException(409,'A prévia mudou; confira a versão atual.')
        claim=await db.agent_sessions.update_one({'id':session_id,'projectId':None,'storyboard':session.get('storyboard'),'didacticSources':session.get('didacticSources')},
            {'$set':{'didacticSourceApproval':{'revision':current,'userId':user.get('user_id') or user.get('id')}}})
        if not claim.modified_count and (session.get('didacticSourceApproval') or {}).get('revision')!=current:raise HTTPException(409,'Prévia alterada durante a confirmação.')
        return {'approved':True,'revision':current}
