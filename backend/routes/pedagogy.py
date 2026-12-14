"""Read-only review, isolated proposal jobs and explicit source-preserving apply."""
import copy,json
from datetime import datetime,timezone
from fastapi import Depends,HTTPException,Request,BackgroundTasks
from routes.auth import require_agent_access
from routes.deps import db
from services import pedagogical_review as review

async def owned(ident,user):
    from routes.agent import _owned_diagnostic_session
    return await _owned_diagnostic_session(ident,user)

def mutable(session):
    continuation=bool(session.get('continuation'))
    if session.get('projectId') or (session.get('pilot') and not continuation) or session.get('step') not in ('structured','storyboarded'):
        raise HTTPException(409,'Somente rascunhos completos sem curso vinculado ou geração ativa; cursos e pilotos existentes não são modificados.')
    if continuation:
        from services.pilot_continuation import teaching_scope
        try:teaching_scope(session,session['structure'])
        except ValueError as exc:raise HTTPException(409,str(exc))

async def body(request):
    raw=await request.body()
    if len(raw)>32000:raise HTTPException(413,'Pedido muito grande.')
    try:
        value=json.loads(raw)
        if not isinstance(value,dict):raise ValueError()
        return value
    except (ValueError,TypeError):raise HTTPException(422,'Pedido inválido.')

def register(router):
    @router.get('/agent/sessions/{session_id}/pedagogy-review')
    async def report(session_id:str,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user)
        return {'report':review.report(session)}

    @router.post('/agent/sessions/{session_id}/pedagogy-grouping')
    async def grouping(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);data=await body(request);mutable(session)
        try:proposal=review.grouping_preview(session)
        except ValueError as exc:raise HTTPException(409,str(exc))
        revision=review.fingerprint(session);ident=review.digest({'revision':revision,'proposal':proposal})
        if data.get('confirm') is not True:
            return {'previewId':ident,'structure':proposal,'report':review.report({**session,'structure':proposal,'storyboard':None}),'applied':False,'aiCalls':0}
        if data.get('previewId')!=ident:raise HTTPException(409,'A prévia mudou; nada foi aplicado.')
        changed=await db.agent_sessions.update_one({'id':session_id,'userId':user['user_id'],'projectId':None,
            'structure':session['structure'],'storyboard':session.get('storyboard'),'config':session.get('config'),'didacticSources':session.get('didacticSources'),'step':session.get('step')},
            {'$set':{'structure':proposal,'storyboard':None,'step':'structured','didacticSourceApproval':None,'generationBudgetApproval':None,'pedagogyPolicyVersion':1,
                'config':{**(session.get('config') or {}),'pedagogyComposition':True}}})
        if changed.matched_count!=1:raise HTTPException(409,'O rascunho mudou durante a confirmação.')
        return {'structure':proposal,'applied':True}

    @router.post('/agent/sessions/{session_id}/pedagogy-draft-quote')
    async def quote(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);data=await body(request);mutable(session)
        from services.pedagogy_drafting import quote
        from services.film_exchange import usd_brl_reference
        try:result=quote(session,data.get('moduleId'),await usd_brl_reference())
        except ValueError as exc:raise HTTPException(409,str(exc))
        ident=review.digest([user['user_id'],session_id,result['revision'],result['moduleId']])
        saved=await db.agent_pedagogy_runs.find_one({'_id':ident,'userId':user['user_id']},{'_id':0})
        return {'quote':result,'run':saved,'applied':False}

    @router.post('/agent/sessions/{session_id}/pedagogy-draft-propose')
    async def propose(session_id:str,request:Request,background_tasks:BackgroundTasks,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);data=await body(request);mutable(session)
        from services.pedagogy_drafting import quote,run
        from services.film_exchange import usd_brl_reference
        from services.agent_remaining_cost import money
        try:current=quote(session,data.get('moduleId'),await usd_brl_reference())
        except ValueError as exc:raise HTTPException(409,str(exc))
        ceiling=money(data.get('ceilingBrl'))
        if data.get('confirm') is not True or not current['complete'] or data.get('quoteId')!=current['id'] or ceiling is None or ceiling<money(current['estimatedBrl']):
            raise HTTPException(409,'Revise e aprove o custo de uma proposta textual; isso não aplica mudanças.')
        ident=review.digest([user['user_id'],session_id,current['revision'],current['moduleId']])
        record={'_id':ident,'id':ident,'sessionId':session_id,'userId':user['user_id'],'companyId':session.get('companyId'),
            'moduleId':current['moduleId'],'revision':current['revision'],'status':'running','quote':current,
            'ceilingBrl':float(ceiling),'reservedUsd':current['unitUsd'],'approvedAt':datetime.now(timezone.utc).isoformat(),
            'notice':'Reserva de uma única chamada antes do envio. Proposta isolada; não altera o rascunho nem aprova mídias.'}
        claimed=await db.agent_pedagogy_runs.update_one({'_id':ident},{'$setOnInsert':record},upsert=True)
        if claimed.upserted_id is not None:background_tasks.add_task(run,db,record,copy.deepcopy(session))
        return {'runId':ident,'status':'processing','applied':False,'message':'Acompanhe a mesma proposta; não há novo envio ao repetir esta requisição.'}

    @router.post('/agent/sessions/{session_id}/pedagogy-draft-import')
    async def import_written(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);data=await body(request);mutable(session)
        if data.get('confirm') is not True or data.get('revision')!=review.fingerprint(session):
            raise HTTPException(409,'Confirme a proposta escrita na revisão atual; não haverá chamada de IA.')
        try:
            _,blocks=review.source_input(session,data.get('moduleId'))
            lessons=review.validate_teaching({'lessons':data.get('lessons')},blocks)
            proposal=review.apply_teaching(session,data['moduleId'],lessons)
            if session.get('continuation'):
                from services.pilot_continuation import teaching_scope
                teaching_scope(session,proposal)
        except ValueError as exc:raise HTTPException(422,str(exc))
        ident='written_'+review.digest([user['user_id'],session_id,data['revision'],data['moduleId'],lessons])
        record={'_id':ident,'id':ident,'sessionId':session_id,'userId':user['user_id'],'companyId':session.get('companyId'),
            'moduleId':data['moduleId'],'revision':data['revision'],'status':'completed','lessons':lessons,
            'source':'written_import','aiCalls':0,'costBrl':0,'reservedUsd':0,
            'completedAt':datetime.now(timezone.utc).isoformat(),
            'notice':'Proposta escrita importada e validada sem provedor. Tentativas pagas anteriores permanecem intactas; isso não comprova estorno nem aplica o texto automaticamente.'}
        await db.agent_pedagogy_runs.update_one({'_id':ident},{'$setOnInsert':record},upsert=True)
        saved=await db.agent_pedagogy_runs.find_one({'_id':ident,'sessionId':session_id,'userId':user['user_id']},{'_id':0})
        return {'run':saved,'applied':False,'aiCalls':0,'costBrl':0}

    @router.get('/agent/sessions/{session_id}/pedagogy-draft-status/{run_id}')
    async def status(session_id:str,run_id:str,user:dict=Depends(require_agent_access)):
        await owned(session_id,user)
        saved=await db.agent_pedagogy_runs.find_one({'_id':run_id,'sessionId':session_id,'userId':user['user_id']},{'_id':0})
        if not saved:raise HTTPException(404,'Proposta não encontrada.')
        return {'run':saved,'applied':False}

    @router.post('/agent/sessions/{session_id}/pedagogy-draft-apply')
    async def apply(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
        session=await owned(session_id,user);data=await body(request);mutable(session)
        saved=await db.agent_pedagogy_runs.find_one({'_id':data.get('runId'),'sessionId':session_id,'userId':user['user_id']},{'_id':0})
        if data.get('confirm') is not True or not saved or saved.get('status')!='completed' or saved.get('revision')!=review.fingerprint(session):
            raise HTTPException(409,'A proposta precisa estar concluída e corresponder ao rascunho atual.')
        try:proposal=review.apply_teaching(session,saved['moduleId'],saved['lessons'])
        except ValueError as exc:raise HTTPException(409,str(exc))
        scope={}
        if session.get('continuation'):
            from services.pilot_continuation import teaching_scope
            try:scope={'pilot':teaching_scope(session,proposal),'pilotStoryboardApproval':None}
            except ValueError as exc:raise HTTPException(409,str(exc))
        changed=await db.agent_sessions.update_one({'id':session_id,'userId':user['user_id'],'projectId':None,
            'structure':session['structure'],'storyboard':session.get('storyboard'),'config':session.get('config'),'didacticSources':session.get('didacticSources'),'step':session.get('step')},
            {'$set':{'structure':proposal,'storyboard':None,'step':'structured','didacticSourceApproval':None,'generationBudgetApproval':None,
                **scope,'pedagogyPolicyVersion':1,'pedagogyTeachingApproval':{'runId':saved['id'],'approvedBy':user['user_id'],'revision':review.digest(proposal)}}})
        if changed.matched_count!=1:raise HTTPException(409,'O rascunho mudou; nada foi aplicado.')
        return {'structure':proposal,'applied':True}
