"""Authenticated, local comic review; never starts models or media generation."""
import json
import hashlib
from datetime import datetime,timezone
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool
from routes.auth import require_agent_access
from routes.deps import db
from services import comic_course as comic


class FlashcardEnvelopeConfirmation(BaseModel):
    previewId: str = Field(min_length=64, max_length=64, pattern=r'^[a-f0-9]+$')
    confirm: StrictBool = False


class TimelineEditorialStep(BaseModel):
    label: str = Field(min_length=5, max_length=90)
    text: str = Field(min_length=30, max_length=600)
    example: str = Field(min_length=30, max_length=600)

    model_config = {'extra': 'forbid'}


class TimelineEditorialPreview(BaseModel):
    steps: list[TimelineEditorialStep] = Field(min_length=5, max_length=5)

    model_config = {'extra': 'forbid'}


class TimelineEditorialConfirmation(TimelineEditorialPreview, FlashcardEnvelopeConfirmation):
    pass


def register(router):
    from routes.comic_cast import register as register_comic_cast
    from routes.comic_draft_art import register as register_draft_art
    register_comic_cast(router)
    register_draft_art(router)

    @router.post('/agent/sessions/{session_id}/confirm-received-flashcard-envelope/{batch_number}')
    async def confirm_envelope(session_id: str, batch_number: int, data: FlashcardEnvelopeConfirmation,
                               user: dict = Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        from services.storyboard_flashcard_envelope import save_received_deck
        if not data.confirm:
            raise HTTPException(409, 'Confirme a prévia dos cartões recebidos antes de salvar.')
        session = await _owned_diagnostic_session(session_id, user)
        try:
            return await save_received_deck(db, session, user['user_id'], batch_number, data.previewId)
        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/agent/sessions/{session_id}/confirm-received-timeline/{batch_number}')
    async def confirm_timeline(session_id: str, batch_number: int, data: FlashcardEnvelopeConfirmation,
                               user: dict = Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        from services.storyboard_flashcard_envelope import save_received_deck
        if not data.confirm:
            raise HTTPException(409, 'Confirme a prévia das três etapas recebidas antes de salvar.')
        session = await _owned_diagnostic_session(session_id, user)
        try:
            return await save_received_deck(db, session, user['user_id'], batch_number, data.previewId, kind='timeline')
        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPException(409, str(exc)) from None

    async def editorial(session_id, batch_number, data, user, revision=None):
        from routes.agent import _owned_diagnostic_session
        from services.storyboard_flashcard_envelope import save_received_deck
        session = await _owned_diagnostic_session(session_id, user)
        try:
            steps = [step.model_dump() for step in data.steps]
            return await save_received_deck(db, session, user['user_id'], batch_number, revision,
                                            kind='timeline', editorial_steps=steps)
        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/agent/sessions/{session_id}/preview-editorial-timeline/{batch_number}')
    async def preview_editorial_timeline(session_id: str, batch_number: int, data: TimelineEditorialPreview,
                                         user: dict = Depends(require_agent_access)):
        return await editorial(session_id, batch_number, data, user)

    @router.post('/agent/sessions/{session_id}/confirm-editorial-timeline/{batch_number}')
    async def confirm_editorial_timeline(session_id: str, batch_number: int, data: TimelineEditorialConfirmation,
                                         user: dict = Depends(require_agent_access)):
        if not data.confirm:
            raise HTTPException(409, 'Confirme a prévia editorial antes de salvar.')
        return await editorial(session_id, batch_number, data, user, data.previewId)

    @router.post('/agent/sessions/{session_id}/recover-partial-storyboard/{batch_number}')
    async def recover_partial(session_id:str,batch_number:int,request:Request,user:dict=Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        from services.storyboard_jobs import input_fingerprint,run_is_live
        from services.storyboard_inventory import planned_batches
        from services.storyboard_partial import inspect_partial
        from services.agent_language import normalize_structure_language
        from services.storytelling import plan_storytelling
        session=await _owned_diagnostic_session(session_id,user)
        if session.get('projectId') or session.get('step')!='structured':
            raise HTTPException(409,'Somente rascunho próprio parado, sem curso vinculado.')
        raw=await request.body()
        if len(raw)>5000:raise HTTPException(413,'Pedido muito extenso.')
        try:
            data=json.loads(raw)
            if not isinstance(data,dict):raise ValueError('Pedido inválido.')
            config=session.get('config') or {}
            fingerprint=input_fingerprint(session.get('contentText',''),session.get('structure') or {},config)
            if data.get('fingerprint')!=fingerprint:raise ValueError('O rascunho mudou; consulte novamente.')
            run=await db.agent_storyboard_runs.find_one({'_id':session_id}) or {}
            if run_is_live(run):raise ValueError('Aguarde a execução ativa; nenhuma recuperação será gravada.')
            cache=(run.get('cacheKey') if run.get('fingerprint')==fingerprint else None) or fingerprint
            _,batches=planned_batches(plan_storytelling(normalize_structure_language(session['structure'],config),config))
            if not 1<=batch_number<=len(batches):raise ValueError('Lote inexistente.')
            source=batches[batch_number-1]
            key=hashlib.sha256((session_id+':'+cache+':'+str(batch_number)).encode()).hexdigest()+':candidate'
            candidate=await db.agent_storyboard_batches.find_one({'_id':key,'sessionId':session_id})
            if not candidate or candidate.get('sourceIds')!=[s.get('id') for s in source]:raise ValueError('Resposta de outra versão; nada será recuperado.')
            if candidate.get('comicRepair'):raise ValueError('Há complementação HQ confirmada; use a revisão própria, sem substituí-la.')
            snapshot=inspect_partial(candidate.get('response'),source,config)
            if data.get('sourceDigest')!=snapshot['sourceDigest']:raise ValueError('A resposta mudou; consulte novamente.')
            preview_id=comic.digest({'fingerprint':fingerprint,'snapshot':snapshot})
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(422,str(exc))
        if data.get('confirm') is not True:
            return {'previewId':preview_id,'snapshot':snapshot,'aiCalls':0,'generated':False,'applied':False}
        if data.get('previewId')!=preview_id:raise HTTPException(409,'Confira a prévia atual antes de confirmar.')
        previous=candidate.get('partialRecovery')
        if previous:
            if previous.get('previewId')==preview_id:return {'confirmed':True,'alreadySaved':True,'aiCalls':0,'originalPreserved':True}
            raise HTTPException(409,'Já existe uma recuperação; nenhum registro será sobrescrito.')
        # Recheck ownership, exact inputs and run/cache immediately before CAS.
        current=await _owned_diagnostic_session(session_id,user)
        live=await db.agent_storyboard_runs.find_one({'_id':session_id}) or {}
        if (current.get('projectId') or current.get('step')!='structured'
            or input_fingerprint(current.get('contentText',''),current.get('structure') or {},current.get('config') or {})!=fingerprint
            or run_is_live(live) or live.get('cacheKey')!=run.get('cacheKey')):
            raise HTTPException(409,'O rascunho ou a execução mudou; nada foi sobrescrito.')
        recovery={'fingerprint':fingerprint,'previewId':preview_id,'snapshot':snapshot,
                  'confirmedBy':user['user_id'],'confirmedAt':datetime.now(timezone.utc).isoformat()}
        changed=await db.agent_storyboard_batches.update_one({'_id':key,'sessionId':session_id,
            'response':candidate['response'],'sourceIds':candidate['sourceIds'],
            'partialRecovery':{'$exists':False},'comicRepair':{'$exists':False}}, {'$set':{'partialRecovery':recovery}})
        if changed.matched_count!=1:raise HTTPException(409,'O registro mudou; consulte novamente, sem reenviar à IA.')
        return {'confirmed':True,'aiCalls':0,'originalPreserved':True,'draftPreserved':True,
                'recoveredSlides':snapshot['recoveredSlides']}

    @router.post('/agent/sessions/{session_id}/comic-response-review/{batch_number}')
    async def complete_response(session_id:str,batch_number:int,request:Request,user:dict=Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        from services.storyboard_jobs import input_fingerprint,run_is_live
        from services.storyboard_inventory import planned_batches
        from services.agent_language import normalize_structure_language
        from services.storytelling import plan_storytelling
        session=await _owned_diagnostic_session(session_id,user)
        config=session.get('config') or {}
        if not comic.enabled(config) or session.get('projectId') or session.get('step')!='structured':
            raise HTTPException(409,'Somente resposta HQ recebida de rascunho novo e parado, sem alterar cursos.')
        raw=await request.body()
        if len(raw)>100000:raise HTTPException(413,'Proposta muito extensa.')
        try:
            data=json.loads(raw)
            if not isinstance(data,dict):raise ValueError('Pedido inválido.')
            fingerprint=input_fingerprint(session.get('contentText',''),session.get('structure') or {},config)
            if data.get('fingerprint')!=fingerprint:raise ValueError('A estrutura/configuração mudou; consulte o inventário novamente.')
            run=await db.agent_storyboard_runs.find_one({'_id':session_id}) or {}
            if run_is_live(run):raise ValueError('Aguarde a execução ativa antes de revisar a resposta.')
            cache=(run.get('cacheKey') if run.get('fingerprint')==fingerprint else None) or fingerprint
            _,batches=planned_batches(plan_storytelling(normalize_structure_language(session['structure'],config),config))
            if batch_number<1 or batch_number>len(batches):raise ValueError('Lote inexistente.')
            source=batches[batch_number-1]
            key=hashlib.sha256((session_id+':'+cache+':'+str(batch_number)).encode()).hexdigest()+':candidate'
            candidate=await db.agent_storyboard_batches.find_one({'_id':key,'sessionId':session_id})
            if not candidate or candidate.get('sourceIds')!=[s.get('id') for s in source]:raise ValueError('Resposta original não corresponde aos slides atuais.')
            original=candidate.get('response')
            if data.get('sourceDigest')!=comic.digest(original):raise ValueError('A resposta original mudou; revise novamente.')
            changes=[]
            if 'speakerFixes' in data:
                if session.get('userId')!=user.get('user_id') or 'lessons' in data:
                    raise ValueError('A correção de falas é exclusiva do autor e não pode ser combinada com outra revisão.')
                proposed,changes=comic.correct_saved_speakers(original,source,config,data['speakerFixes'])
            else:
                proposed=comic.complete_missing_response(original,source,config,data.get('lessons'))
            preview_id=comic.digest({'fingerprint':fingerprint,'sourceDigest':data['sourceDigest'],'response':proposed})
            review=comic.inspect_saved_response(proposed,source,config)
            if not all(s['valid'] for s in review):raise ValueError('O lote ainda tem campos inválidos; não será confirmado.')
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(422,str(exc))
        if data.get('confirm') is not True:
            return {'previewId':preview_id,'review':review,'speakerChanges':changes,'generated':False,'aiCalls':0,'applied':False}
        if data.get('previewId')!=preview_id:raise HTTPException(409,'Prepare e confira a proposta antes de confirmar.')
        repair={'version':1,'fingerprint':fingerprint,'sourceDigest':data['sourceDigest'],'sourceIds':candidate['sourceIds'],
                'response':proposed,'previewId':preview_id,'confirmedBy':user['user_id'],'confirmedAt':datetime.now(timezone.utc).isoformat()}
        existing=candidate.get('comicRepair')
        if existing:
            if existing.get('previewId')==preview_id:return {'confirmed':True,'aiCalls':0,'alreadySaved':True}
            raise HTTPException(409,'Já há uma complementação confirmada; o original e a revisão foram preservados.')
        # Compare the owner draft again, and lease state, before annotating its immutable response.
        current=await _owned_diagnostic_session(session_id,user)
        if (current.get('projectId') or current.get('step')!='structured' or input_fingerprint(current.get('contentText',''),current.get('structure') or {},current.get('config') or {})!=fingerprint):
            raise HTTPException(409,'O rascunho mudou durante a confirmação.')
        live=await db.agent_storyboard_runs.find_one({'_id':session_id}) or {}
        if (run_is_live(live) or live.get('runId')!=run.get('runId') or live.get('cacheKey')!=run.get('cacheKey')):
            raise HTTPException(409,'A execução mudou; nenhuma revisão foi gravada.')
        changed=await db.agent_storyboard_batches.update_one({'_id':key,'sessionId':session_id,'response':original,
            'sourceIds':candidate['sourceIds'],'comicRepair':{'$exists':False}},{'$set':{'comicRepair':repair}})
        if changed.matched_count!=1:raise HTTPException(409,'A revisão mudou; nada foi sobrescrito.')
        return {'confirmed':True,'aiCalls':0,'originalPreserved':True}

    @router.get('/agent/sessions/{session_id}/comic-review')
    async def saved(session_id: str, user: dict = Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        session = await _owned_diagnostic_session(session_id, user)
        if not session:
            raise HTTPException(404, 'Rascunho não encontrado.')
        if not comic.enabled(session.get('config') or {}):
            raise HTTPException(409, 'Selecione Curso em Quadrinhos na Configuração.')
        try:
            lessons = comic.specifications(session.get('storyboard') or {}, session['config'])
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        revision = comic.revision(session)
        return {'revision': revision, 'lessons': lessons, 'confirmed': (session.get('comicApproval') or {}).get('revision') == revision, 'readOnly': True}

    @router.post('/agent/sessions/{session_id}/comic-review')
    async def review(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        session = await _owned_diagnostic_session(session_id, user)
        if not session:
            raise HTTPException(404, 'Rascunho não encontrado.')
        if not comic.enabled(session.get('config') or {}):
            raise HTTPException(409, 'Selecione Curso em Quadrinhos na Configuração e prepare o Storyboard.')
        if session.get('projectId') or session.get('step') != 'storyboarded' or session.get('generationPaidOperations') or (session.get('generationBudgetApproval') or {}).get('consumedAt'):
            raise HTTPException(409, 'HQ: somente rascunhos novos, sem curso vinculado ou geração iniciada. Nada foi alterado.')
        raw = await request.body()
        if len(raw) > 500000:
            raise HTTPException(413, 'Revisão muito extensa.')
        try:
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError('Pedido inválido.')
            if body.get('revision') != comic.revision(session):
                raise ValueError('O Storyboard ou a configuração mudou; recarregue e revise novamente.')
            edits = body.get('lessons')
            proposed = comic.revised_storyboard(session, edits)
            preview_id = comic.digest({'revision': body['revision'], 'storyboard': proposed})
            from services.teaching_copy import lesson_html, visible_teaching_text
            previews = [{'index': index, 'title': proposed['slides'][int(index)].get('title',''),
                         'html': comic.render(spec, proposed['slides'][int(index)].get('title',''), explanation=visible_teaching_text(lesson_html(proposed['slides'][int(index)])))}
                        for index, spec in comic.specifications(proposed, session['config']).items()]
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, str(exc))
        if body.get('confirm') is not True:
            return {'previewId': preview_id, 'previews': previews, 'applied': False, 'aiCalls': 0}
        if body.get('previewId') != preview_id:
            raise HTTPException(409, 'Prepare e confira a prévia atual antes de confirmar.')
        if session.get('comicDraftArt'):
            raise HTTPException(409, 'As revisões já estão vinculadas a um plano de quadros do rascunho.')
        approval = {'revision': comic.revision({**session, 'storyboard': proposed}), 'previewId': preview_id}
        changed = await db.agent_sessions.update_one({'id': session_id, 'userId': session['userId'],
            'projectId': None, 'step': 'storyboarded', 'storyboard': session['storyboard'], 'config': session['config'],
            'generationPaidOperations': session.get('generationPaidOperations'),
            'comicDraftArt': {'$exists': False},
            'generationBudgetApproval':session.get('generationBudgetApproval')},
            {'$set': {'storyboard': proposed, 'comicApproval': approval, 'generationBudgetApproval': None}})
        if changed.matched_count != 1:
            raise HTTPException(409, 'O rascunho mudou durante a confirmação. Nada foi sobrescrito.')
        return {'storyboard': proposed, 'confirmed': True, 'aiCalls': 0}
