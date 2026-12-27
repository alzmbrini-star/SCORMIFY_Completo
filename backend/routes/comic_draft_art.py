"""Manage a draft-only HQ picture run, independent of course generation."""
from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from routes.auth import require_agent_access
from routes.deps import db
from services import comic_draft_art as art
from services import comic_draft_assembly
from services.comic_course import Interaction
from services.film_exchange import usd_brl_reference


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slide: int = Field(ge=1, le=500, strict=True)
    interaction: Interaction


class References(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slide: int = Field(ge=1, le=500, strict=True)
    panel: int = Field(ge=1, le=3, strict=True)
    characters: list[str] = Field(min_length=2, max_length=3)


class Review(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expectedSlides: int = Field(ge=2, le=500, strict=True)
    expectedPanels: int = Field(ge=1, le=90, strict=True)
    coverCredit: str = Field(min_length=10, max_length=240)
    questions: list[Question] = Field(min_length=1, max_length=30)
    references: list[References] = Field(min_length=1, max_length=90)
    ceilingBrl: str = Field(pattern=r'^\d{1,4}\.\d{2}$')
    previewId: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    confirm: StrictBool = False


class Start(BaseModel):
    model_config = ConfigDict(extra='forbid')
    planId: str = Field(pattern=r'^[a-f0-9]{32}$')


class Assemble(Start):
    expectedSlides: int = Field(ge=2, le=500, strict=True)
    expectedFrames: int = Field(ge=1, le=90, strict=True)


async def owned(session_id, user):
    from routes.agent import _owned_diagnostic_session
    return await _owned_diagnostic_session(session_id, user)


def register(router):
    @router.get('/agent/sessions/{session_id}/comic-draft-art')
    async def status(session_id: str, response: Response, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        response.headers['Cache-Control'] = 'no-store'
        meta = dict(session.get(art.FIELD) or {})
        if not meta:
            return {'plan': None, 'frames': [], 'readOnly': True}
        if (meta['status'] == 'running' and
                datetime.fromisoformat(meta['updatedAt']) < datetime.now(timezone.utc) - timedelta(minutes=6)):
            meta['status'] = 'unconfirmed'
        scope = {'sessionId': session_id, 'ownerId': session['userId'], 'planId': meta['id']}
        frames = await db.agent_comic_draft_frames.find(scope, {'data': 0}).sort([('slide', 1), ('panel', 1)]).to_list(90)
        assembly = await comic_draft_assembly.existing(db, session, meta['id']) if meta['status'] == 'complete' else None
        return {'plan': meta, 'readOnly': True, 'assembly': assembly,
                'slides': len((session.get('storyboard') or {}).get('slides') or []),
                'frames': [{'id': row['_id'], 'slide': row['slide'], 'panel': row['panel'], 'status': row['status']}
                           for row in frames]}

    @router.post('/agent/sessions/{session_id}/comic-draft-art/review')
    async def review(session_id: str, data: Review, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        exchange = await usd_brl_reference()
        patch = data.model_dump(exclude={'previewId', 'confirm'})
        try:
            if not data.confirm:
                _, _, summary = art.revise(session, patch, exchange)
                return {**summary, 'saved': False, 'readOnly': True}
            if not data.previewId:
                raise ValueError('Confira a prévia das revisões antes de salvar.')
            return await art.apply(db, session, patch, exchange, data.previewId)
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/agent/sessions/{session_id}/comic-draft-art/start')
    async def start(session_id: str, data: Start, background: BackgroundTasks, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        try:
            prepared, references = await art.start(db, session, await usd_brl_reference(), data.planId)
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(409, str(exc)) from None
        background.add_task(art.render, db, session, prepared, references)
        return {'status': 'running', 'planId': data.planId}

    @router.post('/agent/sessions/{session_id}/comic-draft-art/assemble')
    async def assemble(session_id: str, data: Assemble, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        try:
            return await comic_draft_assembly.assemble(
                db, session, data.planId, data.expectedSlides, data.expectedFrames)
        except (ValueError, KeyError, TypeError) as exc:
            if type(exc) is ValueError:
                raise HTTPException(409, str(exc)) from None
            raise HTTPException(409, 'Não foi possível validar a montagem com o material salvo.') from None

    @router.get('/agent/sessions/{session_id}/comic-draft-art/frames/{frame_id}')
    async def frame(session_id: str, frame_id: str, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        meta = session.get(art.FIELD) or {}
        if not meta or len(frame_id) != 64 or any(c not in '0123456789abcdef' for c in frame_id):
            raise HTTPException(404, 'Quadro indisponível.')
        found = await db.agent_comic_draft_frames.find_one({'_id': frame_id, 'sessionId': session_id,
            'ownerId': session['userId'], 'planId': meta['id'], 'status': 'ready'}, {'data': 1})
        if not found or not found.get('data'):
            raise HTTPException(404, 'Quadro indisponível.')
        return Response(bytes(found['data']), media_type='image/png', headers={'Cache-Control': 'private, no-store'})
