"""Authenticated read-only diagnostic and explicit local checkpoint recovery."""
from fastapi import Depends,HTTPException,Response
from pydantic import BaseModel,Field
from routes.auth import require_agent_access
from routes.deps import db


class Confirmation(BaseModel):
    revision:str=Field(min_length=64,max_length=64,pattern='^[a-f0-9]+$')
    confirm:bool=False


class FlashcardProposal(BaseModel):
    batch:int=Field(ge=1,le=500)
    layout:dict


class FlashcardConfirmation(FlashcardProposal):
    revision:str=Field(min_length=64,max_length=64,pattern='^[a-f0-9]+$')
    confirm:bool=False


def register(router):
    async def owner(session_id,user):
        from routes.agent import _owned_diagnostic_session
        session=await _owned_diagnostic_session(session_id,user)
        if session.get('userId')!=user['user_id']:raise HTTPException(403,'Diagnóstico privado ao proprietário do rascunho.')
        return session

    @router.get('/agent/sessions/{session_id}/partial-storyboard-diagnostic')
    async def inspect(session_id:str,response:Response,user:dict=Depends(require_agent_access)):
        from services.storyboard_partial_diagnostic import inspect as service
        session=await owner(session_id,user)
        response.headers['Cache-Control']='no-store'
        try:return await service(db,session)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))

    @router.post('/agent/sessions/{session_id}/recover-received-partial-storyboard')
    async def recover(session_id:str,data:Confirmation,user:dict=Depends(require_agent_access)):
        from services.storyboard_partial_diagnostic import recover as service
        session=await owner(session_id,user)
        try:return await service(db,session,data.revision,data.confirm)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))

    @router.get('/agent/sessions/{session_id}/saved-panel-split-preview')
    async def panel_preview(session_id:str,response:Response,user:dict=Depends(require_agent_access)):
        from services.storyboard_reviewed_resume import correction_preview
        session=await owner(session_id,user);response.headers['Cache-Control']='no-store'
        try:return await correction_preview(db,session)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))

    @router.post('/agent/sessions/{session_id}/confirm-saved-panel-split')
    async def panel_confirm(session_id:str,data:Confirmation,user:dict=Depends(require_agent_access)):
        from services.storyboard_reviewed_resume import apply_correction
        session=await owner(session_id,user)
        try:return await apply_correction(db,session,data.revision,data.confirm)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))

    @router.get('/agent/sessions/{session_id}/reviewed-partial-resume-preview')
    async def resume_preview(session_id:str,response:Response,user:dict=Depends(require_agent_access)):
        from services.storyboard_reviewed_resume import resume_preview as service
        session=await owner(session_id,user);response.headers['Cache-Control']='no-store'
        try:return await service(db,session)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))

    @router.post('/agent/sessions/{session_id}/saved-flashcards-preview')
    async def flashcards_preview(session_id:str,data:FlashcardProposal,user:dict=Depends(require_agent_access)):
        from services.storyboard_flashcard_repair import preview
        session=await owner(session_id,user)
        try:return await preview(db,session,data.batch,data.layout)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))

    @router.post('/agent/sessions/{session_id}/confirm-saved-flashcards')
    async def flashcards_confirm(session_id:str,data:FlashcardConfirmation,user:dict=Depends(require_agent_access)):
        from services.storyboard_flashcard_repair import apply
        session=await owner(session_id,user)
        try:return await apply(db,session,data.batch,data.layout,data.revision,data.confirm)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))

    @router.post('/agent/sessions/{session_id}/close-expired-partial-storyboard')
    async def close_expired(session_id:str,data:Confirmation,user:dict=Depends(require_agent_access)):
        from services.storyboard_flashcard_repair import close_expired as service
        session=await owner(session_id,user)
        try:return await service(db,session,data.revision,data.confirm)
        except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))
    return inspect,recover
