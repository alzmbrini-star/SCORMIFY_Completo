"""Independent educational films, protected by storyboard AND budget approval."""
import asyncio
import uuid
from datetime import datetime,timezone,timedelta
from fastapi import APIRouter,Depends,HTTPException,UploadFile,File
from pydantic import BaseModel,Field
from typing import Optional
from routes.auth import require_auth,has_role
from routes.runway import can_edit,narration_allowed
from routes.deps import db,PROJECTS_DIR
from routes.projects_common import load_authorized_project,resolve_company_id_for_creation
from services.educational_film import Board,normalized_board,revision,quote,require_ready,project_shell,media_keys
from services.film_worker import run,operation_signature
from services import runway_ai,runway_narration

router=APIRouter(tags=['Educational films'])
TASKS=set()
def now():return datetime.now(timezone.utc).isoformat()

class Create(BaseModel):
    title:str=Field(min_length=3,max_length=160)
    topic:str=Field(min_length=20,max_length=12000)
    scenes:int=Field(default=6,ge=3,le=30)
    characterCount:int=Field(default=2,ge=1,le=6)
    sourceProjectId:Optional[str]=None
    companyId:Optional[str]=None
    requestId:uuid.UUID
    style:str=Field(default='2d',pattern='^(2d|3d)$')
    sourceText:str=Field(default='',max_length=100000)
    sourceName:str=Field(default='',max_length=180)
    sourceWarning:str=Field(default='',max_length=2000)

class Edit(BaseModel):
    revision:str
    board:Board

class Approval(BaseModel):
    revision:str

class RevisionCopy(Approval):
    requestId:uuid.UUID

class BudgetApproval(Approval):
    quoteId:str
    ceilingUsd:float=Field(ge=0,le=1000,allow_inf_nan=False)
    consent:bool=False

class CreditReconciliation(Approval):
    operation:str=Field(pattern=r'^video_[0-9]{1,2}$')
    requestId:uuid.UUID
    verifiedNoTask:bool=False

async def authorized(film_id,user):
    can_edit(user)
    film=await db.educational_films.find_one({'id':film_id},{'_id':0})
    if not film:raise HTTPException(404,'Filme não encontrado.')
    if not has_role(user,'super_admin') and (film.get('ownerId')!=str(user.get('user_id') or user.get('id')) or film.get('companyId')!=user.get('companyId')):
        raise HTTPException(404,'Filme não encontrado.')
    await load_authorized_project(film['projectId'],user)
    return film

def view(film):
    result={k:v for k,v in film.items() if k not in ('_id','ownerId','runId')}
    result['readyMediaCount']=sum(op.get('status')=='ready' and bool(op.get('filename')) and bool(op.get('url'))
                                 for op in film.get('operations',{}).values())
    if film.get('revisionOfFilmId'):
        result['reusedMediaCount']=sum(op.get('status')=='ready' and bool(op.get('reusedFromFilmId')) for op in film.get('operations',{}).values())
    try:result['quote']=quote(film)
    except ValueError:result['quote']=None
    return result

def editable(film,rev):
    if film['revision']!=rev:raise HTTPException(409,'O filme mudou em outra aba. Atualize antes de continuar.')
    if film['status'] in ('generating','planning','unknown','completed'):
        raise HTTPException(409,'Este filme está em processamento, concluído ou tem envio não confirmado. Não será modificado nem repetido automaticamente.')

@router.get('/films/config')
async def config(user=Depends(require_auth)):
    can_edit(user)
    return {'runway':runway_ai.configured(),'narration':runway_narration.available() and narration_allowed(user),
            'mediaTools':bool(all(runway_narration.media_tools())),'ratesVersion':'2026-11-18-v1',
            'creditReconciliation':has_role(user,'super_admin')}


class ScriptDraft(BaseModel):
    board:Board
    sourceProjectId:str
    sourceText:str=Field(default='',max_length=100000)
    sourceName:str=Field(default='',max_length=180)
    requestId:uuid.UUID


@router.post('/runway/script-preview')
async def runway_script_preview(file:UploadFile=File(...),user=Depends(require_auth)):
    can_edit(user)
    from services.runway_script import import_docx,DocumentError
    from services.gamma_documents import MAX_FILE
    try:
        raw=await file.read(MAX_FILE+1)
        return await asyncio.to_thread(import_docx,file.filename or '',raw)
    except DocumentError as exc:raise HTTPException(422,str(exc)) from None
    finally:await file.close()


@router.post('/runway/script-drafts')
async def runway_script_draft(body:ScriptDraft,user=Depends(require_auth)):
    can_edit(user)
    source=await load_authorized_project(body.sourceProjectId,user)
    try:
        if body.board.workflow!='runway_script':raise ValueError('Fluxo de roteiro Runway inválido.')
        board=normalized_board(body.board.model_dump())
    except ValueError as exc:raise HTTPException(422,str(exc)) from None
    owner=str(user.get('user_id') or user.get('id'))
    ident=str(uuid.uuid5(uuid.NAMESPACE_URL,f'runway-script:{owner}:{body.requestId}'))
    prior=await db.educational_films.find_one({'id':ident},{'_id':0})
    if prior:return view(await authorized(ident,user))
    created=now();film={'id':ident,'projectId':str(uuid.uuid5(uuid.NAMESPACE_URL,'workspace:'+ident)),
        'slideId':str(uuid.uuid5(uuid.NAMESPACE_URL,'slide:'+ident)),'sourceProjectId':body.sourceProjectId,
        'ownerId':owner,'companyId':source.get('companyId'),'board':board,'revision':revision(board),'status':'draft',
        'operations':{},'sourceText':body.sourceText,'sourceName':body.sourceName,'createdAt':created,'updatedAt':created}
    await db.projects.update_one({'_id':'film-workspace:'+ident},{'$setOnInsert':project_shell(film,owner,film['companyId'],created)},upsert=True)
    await db.educational_films.update_one({'_id':'film:'+ident},{'$setOnInsert':film},upsert=True)
    return view(film)

@router.get('/films/exchange-rate')
async def exchange_rate(user=Depends(require_auth)):
    can_edit(user)
    from services.film_exchange import usd_brl_reference
    return await usd_brl_reference()

@router.post('/films/extract-document')
async def extract_document(file:UploadFile=File(...),user=Depends(require_auth)):
    can_edit(user)
    from services.gamma_documents import MAX_FILE,DocumentError,extract_document as extract
    try:
        raw=await file.read(MAX_FILE+1)
        result=await asyncio.to_thread(extract,file.filename or '',raw)
        result['warning']=result['warning'].replace('Gamma','IA')
        if (file.filename or '').lower().endswith('.pptx'):
            result['warning']+=' Notas do apresentador não são extraídas nesta opção; acrescente-as manualmente no texto revisado se forem importantes.'
        return result
    except DocumentError as exc:
        raise HTTPException(422,str(exc).replace('Gamma','IA')) from None
    finally:await file.close()

@router.get('/films')
async def history(sourceProjectId:Optional[str]=None,user=Depends(require_auth)):
    can_edit(user)
    query={} if has_role(user,'super_admin') else {'ownerId':str(user.get('user_id') or user.get('id')),'companyId':user.get('companyId')}
    if sourceProjectId:
        await load_authorized_project(sourceProjectId,user);query['sourceProjectId']=sourceProjectId
    films=await db.educational_films.find(query,{'_id':0,'id':1,'board.title':1,'board.workflow':1,'status':1,'updatedAt':1,'projectId':1}).sort('updatedAt',-1).limit(50).to_list(50)
    return {'films':films}

@router.post('/films')
async def create(body:Create,user=Depends(require_auth)):
    can_edit(user);owner=str(user.get('user_id') or user.get('id'))
    source=await load_authorized_project(body.sourceProjectId,user) if body.sourceProjectId else None
    company=source.get('companyId') if source else await resolve_company_id_for_creation(user,body.companyId)
    ident=str(uuid.uuid5(uuid.NAMESPACE_URL,f'film:{owner}:{body.requestId}'))
    existing=await db.educational_films.find_one({'id':ident},{'_id':0})
    if existing:return view(await authorized(ident,user))
    board=normalized_board({'title':body.title,'topic':body.topic,'style':body.style,'characters':[
        {'name':f'Personagem {i+1}','description':'Defina aparência, roupa e personalidade deste personagem.'} for i in range(body.characterCount)],
        'scenes':[{'title':f'Cena {i+1}','visual':'','narration':''} for i in range(body.scenes)]})
    created=now();film={'id':ident,'projectId':str(uuid.uuid5(uuid.NAMESPACE_URL,'workspace:'+ident)),
        'slideId':str(uuid.uuid5(uuid.NAMESPACE_URL,'slide:'+ident)),'sourceProjectId':body.sourceProjectId,
        'ownerId':owner,'companyId':company,'board':board,'revision':revision(board),'status':'draft',
        'operations':{},'createdAt':created,'updatedAt':created,
        'sourceText':body.sourceText,'sourceName':body.sourceName,'sourceWarning':body.sourceWarning}
    # Deterministic insert-only IDs make a network retry safe; never upsert the source course.
    await db.projects.update_one({'_id':'film-workspace:'+ident},{'$setOnInsert':project_shell(film,owner,company,created)},upsert=True)
    await db.educational_films.update_one({'_id':'film:'+ident},{'$setOnInsert':film},upsert=True)
    return view(film)

@router.get('/films/{film_id}')
async def get(film_id:str,user=Depends(require_auth)):
    return view(await authorized(film_id,user))

@router.post('/films/{film_id}/revision-copy')
async def create_revision_copy(film_id:str,body:RevisionCopy,user=Depends(require_auth)):
    source=await authorized(film_id,user)
    owner=str(user.get('user_id') or user.get('id'))
    ident=str(uuid.uuid5(uuid.NAMESPACE_URL,f'film-review:{owner}:{film_id}:{body.requestId}'))
    existing=await db.educational_films.find_one({'id':ident},{'_id':0})
    if existing:return view(await authorized(ident,user))
    if body.revision!=source['revision']:raise HTTPException(409,'O original mudou. Atualize antes de criar a cópia de revisão.')
    from services.film_revisions import revision_copy,copy_compatible_media
    try:copied=revision_copy(source,owner,body.requestId,now())
    except ValueError as exc:raise HTTPException(409,str(exc)) from None
    try:await copy_compatible_media(db,source,copied)
    except Exception:
        raise HTTPException(503,'Não foi possível preservar as mídias da revisão. O original está intacto. Tente novamente a mesma cópia; não houve geração de mídias.') from None
    # Only new namespaces receive insert-only writes. Retrying this request reuses the same IDs.
    await db.projects.update_one({'_id':'film-workspace:'+ident},{'$setOnInsert':project_shell(copied,owner,copied.get('companyId'),copied['createdAt'])},upsert=True)
    await db.educational_films.update_one({'_id':'film:'+ident},{'$setOnInsert':copied},upsert=True)
    return view(await authorized(ident,user))

@router.put('/films/{film_id}')
async def edit(film_id:str,body:Edit,user=Depends(require_auth)):
    film=await authorized(film_id,user);editable(film,body.revision)
    try:board=normalized_board(body.board.model_dump())
    except ValueError as exc:raise HTTPException(400,str(exc)) from None
    kept={}
    for key in media_keys(board):
        old=film.get('operations',{}).get(key)
        if old and old.get('signature')==operation_signature(board,key):kept[key]=old
    values={'board':board,'revision':revision(board),'status':'draft','storyboardApproval':None,'budgetApproval':None,
            'operations':kept,'error':None,'updatedAt':now()}
    done=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':film['status']},{'$set':values})
    if not done.matched_count:raise HTTPException(409,'O filme mudou. Atualize a tela.')
    return view({**film,**values})

@router.post('/films/{film_id}/suggest-storyboard')
async def suggest(film_id:str,body:Approval,user=Depends(require_auth)):
    film=await authorized(film_id,user);editable(film,body.revision)
    if film['board'].get('workflow')=='runway_script':
        raise HTTPException(400,'O roteiro DOCX Runway é editado sem IA; nenhuma chamada paga de texto será feita.')
    if film.get('operations'):raise HTTPException(409,'Edite as cenas manualmente para preservar as mídias já produzidas.')
    claim=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':film['status']},{'$set':{'status':'planning','updatedAt':now()}})
    if not claim.modified_count:raise HTTPException(409,'Já existe uma preparação em andamento.')
    raw=None
    try:
        from openai import AsyncOpenAI
        from services.llm_config import require_openai_api_key,openai_text_model
        import json
        from services.film_guided import STORYBOARD_SYSTEM,coverage_review,storyboard_format
        board=film['board']
        async with AsyncOpenAI(api_key=require_openai_api_key(),timeout=120,max_retries=0) as client:
            response=await client.chat.completions.create(model=openai_text_model('OPENAI_FILM_STORYBOARD_MODEL'),
                messages=[{'role':'system','content':STORYBOARD_SYSTEM},
                          {'role':'user','content':json.dumps({'topic':board['topic'],'title':board['title'],'style':board['style'],'durations':[s['duration'] for s in board['scenes']],
                            'characterCount':len(board['characters']),'document':film.get('sourceText',''),'documentName':film.get('sourceName',''),'extractionWarning':film.get('sourceWarning','')},ensure_ascii=False)}],response_format=storyboard_format(board),max_tokens=15000)
        raw=json.loads(response.choices[0].message.content)
        if len(raw.get('scenes',[]))!=len(board['scenes']):raise ValueError('A IA não devolveu todas as cenas. Revise manualmente ou solicite outra sugestão.')
        if len(raw.get('characters',[]))!=len(board['characters']):raise ValueError('A IA não devolveu o elenco solicitado. O rascunho foi preservado.')
        for old,new in zip(board['scenes'],raw['scenes']):
            new['duration']=old['duration']
            if isinstance(new.get('visibleCharacters'),list):new['visibleCharacters']=list(dict.fromkeys(new['visibleCharacters']))
        characters=[{**c,'voiceId':board['characters'][i].get('voiceId','') if i<len(board['characters']) else ''} for i,c in enumerate(raw['characters'])]
        board=normalized_board({**board,'characters':characters,'scenes':raw['scenes'],'musicPrompt':raw.get('musicPrompt',board['musicPrompt'])},True)
        values={'board':board,'revision':revision(board),'status':'draft','storyboardApproval':None,'budgetApproval':None,'error':None,'planningCandidate':None,'planningDiagnostic':None,'updatedAt':now(),
                'planningReview':coverage_review(raw,board,revision)}
        await db.educational_films.update_one({'id':film_id,'status':'planning'},{'$set':values})
        return view({**film,**values})
    except Exception as exc:
        from services.film_guided import planning_diagnostic
        diagnostic=planning_diagnostic(exc)
        import logging
        logging.getLogger(__name__).warning('Film storyboard validation: %s',diagnostic)
        candidate=raw if isinstance(raw,dict) and len(json.dumps(raw,ensure_ascii=False))<=100000 else None
        await db.educational_films.update_one({'id':film_id,'status':'planning'},{'$set':{'status':'draft','storyboardApproval':None,'budgetApproval':None,'error':'Não foi possível preparar um storyboard completo. '+diagnostic+' O rascunho foi preservado; não houve geração de mídias.',
            'planningCandidate':candidate,'planningDiagnostic':diagnostic,'updatedAt':now()}})
        raise HTTPException(502,'Não foi possível preparar o storyboard. '+diagnostic+' O rascunho foi preservado; a chamada de texto pode ter sido cobrada. Nenhuma mídia foi gerada.') from None

@router.post('/films/{film_id}/approve-storyboard')
async def approve_storyboard(film_id:str,body:Approval,user=Depends(require_auth)):
    film=await authorized(film_id,user);editable(film,body.revision)
    try:normalized_board(film['board'],True)
    except ValueError as exc:raise HTTPException(400,str(exc)) from None
    values={'storyboardApproval':body.revision,'budgetApproval':None,'status':'storyboard_approved','updatedAt':now()}
    done=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':film['status']},{'$set':values})
    if not done.matched_count:raise HTTPException(409,'O filme mudou. Atualize a tela.')
    return view({**film,**values})

@router.post('/films/{film_id}/diagnose-failure')
async def diagnose_failure(film_id:str,body:Approval,user=Depends(require_auth)):
    from services.film_recovery import task_diagnostic
    film=await authorized(film_id,user)
    if film['revision']!=body.revision or film['status']!='failed':
        raise HTTPException(409,'Atualize o filme interrompido antes de consultar o diagnóstico.')
    values={}
    for key,op in film.get('operations',{}).items():
        if op.get('status')!='failed' or not op.get('taskId'):continue
        if (op.get('diagnostic') or {}).get('status') in ('FAILED','CANCELLED'):continue
        try:
            data=await runway_ai.get_task(op['taskId'])  # GET only: no paid submission.
        except Exception:
            raise HTTPException(502,'Não foi possível consultar a tarefa existente. Nenhuma mídia foi gerada; tente a consulta mais tarde.') from None
        values[f'operations.{key}.diagnostic']=task_diagnostic(data)
    if values:
        done=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':'failed','updatedAt':film['updatedAt']},{'$set':values})
        if not done.matched_count:raise HTTPException(409,'O filme mudou durante a consulta. Atualize a tela.')
    return view(await authorized(film_id,user))

@router.post('/films/{film_id}/prepare-recovery')
async def prepare_recovery(film_id:str,body:Approval,user=Depends(require_auth)):
    from services.film_recovery import recovery_plan
    film=await authorized(film_id,user)
    if film['revision']!=body.revision:raise HTTPException(409,'O filme mudou. Atualize a tela.')
    if (film.get('recoveryPlan') or {}).get('revision')==film['revision'] and film['status']=='storyboard_approved':return view(film)
    try:plan=recovery_plan(film)
    except ValueError as exc:raise HTTPException(409,str(exc)) from None
    values={'recoveryPlan':plan,'budgetApproval':None,'status':'storyboard_approved','updatedAt':now()}
    done=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':film['status'],'updatedAt':film['updatedAt']},{'$set':values})
    if not done.matched_count:raise HTTPException(409,'O filme mudou. Atualize a tela antes de preparar a recuperação.')
    return view({**film,**values})

@router.post('/films/{film_id}/reconcile-credit-rejection')
async def reconcile_credit(film_id:str,body:CreditReconciliation,user=Depends(require_auth)):
    film=await authorized(film_id,user)
    if not has_role(user,'super_admin'):raise HTTPException(403,'A reconciliação legada exige super_admin e conferência no histórico Runway.')
    if not body.verifiedNoTask or film['revision']!=body.revision:
        raise HTTPException(409,'Confirme a recusa por saldo, sem tarefa aceita, na versão atual.')
    from services.film_credit_recovery import reconcile_credit_rejection
    try:op,limit=reconcile_credit_rejection(film,body.operation,body.requestId,str(user.get('user_id') or user.get('id')),now())
    except ValueError as exc:raise HTTPException(409,str(exc)) from None
    values={f'operations.{body.operation}':op,'recoveryBudget':limit,'status':'failed','runId':None,
        'error':'Recusa por saldo reconciliada após conferência administrativa. Mídias preservadas; prepare e aprove somente o orçamento restante.','updatedAt':now()}
    done=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':'unknown',
        'updatedAt':film['updatedAt'],f'operations.{body.operation}.status':'unknown',
        f'operations.{body.operation}.taskId':{'$exists':False}},{'$set':values})
    if not done.modified_count:raise HTTPException(409,'O filme mudou. Atualize, sem reenviar.')
    return view({**film,**values})

@router.post('/films/{film_id}/approve-budget')
async def approve_budget(film_id:str,body:BudgetApproval,user=Depends(require_auth)):
    film=await authorized(film_id,user);editable(film,body.revision)
    try:
        priced=quote(film)
        if film.get('recoveryBudget') and body.ceilingUsd>film['recoveryBudget']['remainingCeilingUsd']+1e-9:
            raise ValueError('O limite restante não pode ultrapassar o teto original descontadas as mídias já produzidas.')
        if not body.consent or body.quoteId!=priced['id'] or body.ceilingUsd<priced['estimatedUsd']:
            raise ValueError('Confirme o orçamento atual e um limite suficiente para as chamadas planejadas.')
    except ValueError as exc:raise HTTPException(400,str(exc)) from None
    values={'status':'budget_approved','updatedAt':now(),'budgetApproval':{'revision':body.revision,'quoteId':priced['id'],
        'ceilingUsd':body.ceilingUsd,'token':str(uuid.uuid4()),'userId':str(user.get('user_id') or user.get('id')),'at':now()}}
    from services.approved_budgets import snapshot
    from services.film_exchange import usd_brl_reference
    try:priced['exchange']=await usd_brl_reference()
    except Exception:priced['exchange']={}
    values['budgetApproval']['quoteSnapshot']=priced
    prior=film.get('budgetApproval') or {}
    if prior.get('quoteId')==priced['id']:
        values['budgetApproval']['at']=prior['at']
        if prior.get('quoteSnapshot'):priced=prior['quoteSnapshot'];values['budgetApproval']['quoteSnapshot']=priced
    event=snapshot('educational_films',film,priced,values['budgetApproval'],values['budgetApproval']['at'])
    done=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':film['status']},{'$set':values,'$addToSet':{'approvedCostHistory':event}})
    if not done.matched_count:raise HTTPException(409,'O filme mudou. Atualize a tela.')
    return view({**film,**values})

@router.post('/films/{film_id}/generate')
async def generate(film_id:str,body:Approval,user=Depends(require_auth)):
    film=await authorized(film_id,user)
    if film['status']!='budget_approved':raise HTTPException(409,'Aprove o storyboard e o orçamento antes de gerar mídias.')
    try:require_ready(film,body.revision)
    except ValueError as exc:raise HTTPException(400,str(exc)) from None
    approved=datetime.fromisoformat(film['budgetApproval']['at'])
    if datetime.now(timezone.utc)-approved>timedelta(hours=24):raise HTTPException(409,'A aprovação expirou. Confira e aprove o orçamento novamente.')
    voice_required=film['board'].get('narrationEnabled',True)
    if not runway_ai.configured() or not all(runway_narration.media_tools()) or (voice_required and (not runway_narration.available() or not narration_allowed(user))):
        raise HTTPException(503,'Confira Runway, ElevenLabs, vozes PT-BR, FFmpeg/FFprobe e as permissões da empresa. Nenhuma mídia foi solicitada.')
    if film['board'].get('workflow')=='runway_script':
        try:
            balance=await runway_ai.request('GET','organization')
            required=sum(i['usd'] for i in quote(film)['items'] if 'ElevenLabs' not in i['label'])*100
            if float(balance['creditBalance'])+1e-6<required:
                raise HTTPException(409,f'Saldo Runway insuficiente: são necessários {required:.0f} créditos para as etapas restantes. Nenhuma chamada paga foi iniciada.')
        except HTTPException:raise
        except Exception:raise HTTPException(503,'Não foi possível conferir o saldo Runway. Nenhuma chamada paga foi iniciada.') from None
    run_id=str(uuid.uuid4());values={'status':'generating','runId':run_id,'heartbeat':now(),'error':None,'progress':'Na fila de produção','updatedAt':now()}
    claim=await db.educational_films.update_one({'id':film_id,'revision':body.revision,'status':'budget_approved',
        'budgetApproval.token':film['budgetApproval']['token']},{'$set':values})
    if not claim.modified_count:raise HTTPException(409,'Já existe uma produção para essa aprovação. Atualize o status, sem repetir o envio.')
    task=asyncio.create_task(run(film_id,run_id,db,PROJECTS_DIR));TASKS.add(task);task.add_done_callback(TASKS.discard)
    return view({**film,**values})

@router.post('/films/{film_id}/recover-interrupted')
async def interrupted(film_id:str,user=Depends(require_auth)):
    film=await authorized(film_id,user)
    stamp=datetime.fromisoformat(film.get('heartbeat') or film['updatedAt'])
    if film['status'] not in ('generating','planning') or datetime.now(timezone.utc)-stamp<timedelta(minutes=10):
        raise HTTPException(409,'A tarefa ainda pode estar ativa. Aguarde; nenhuma geração foi repetida.')
    uncertain=any(o.get('status') in ('sending','unknown') for o in film.get('operations',{}).values())
    await db.educational_films.update_one({'id':film_id,'status':film['status'],'updatedAt':film['updatedAt']},
        {'$set':{'status':'unknown' if uncertain else 'failed','error':'Execução interrompida. Resultados prontos preservados. Envios não confirmados não serão repetidos.','budgetApproval':None,'runId':None,'updatedAt':now()}})
    return view(await authorized(film_id,user))
