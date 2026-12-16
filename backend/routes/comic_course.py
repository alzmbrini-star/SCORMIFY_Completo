"""Authenticated, local comic review; never starts models or media generation."""
import json
from fastapi import Depends, HTTPException, Request
from routes.auth import require_agent_access
from routes.deps import db
from services import comic_course as comic


def register(router):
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
        approval = {'revision': comic.revision({**session, 'storyboard': proposed}), 'previewId': preview_id}
        changed = await db.agent_sessions.update_one({'id': session_id, 'userId': session['userId'],
            'projectId': None, 'step': 'storyboarded', 'storyboard': session['storyboard'], 'config': session['config'],
            'generationPaidOperations': session.get('generationPaidOperations'),
            'generationBudgetApproval':session.get('generationBudgetApproval')},
            {'$set': {'storyboard': proposed, 'comicApproval': approval, 'generationBudgetApproval': None}})
        if changed.matched_count != 1:
            raise HTTPException(409, 'O rascunho mudou durante a confirmação. Nada foi sobrescrito.')
        return {'storyboard': proposed, 'confirmed': True, 'aiCalls': 0}
