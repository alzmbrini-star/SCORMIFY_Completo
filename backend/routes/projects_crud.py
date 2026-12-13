"""Top-level project CRUD + Course + Job + PPT upload + design templates.

Extracted from the old monolithic routes/projects.py. This module holds the
"entry-point" routes: creating/reading/updating/deleting a project and the
PPT upload pipeline that creates projects from PowerPoint files.
"""
from fastapi import APIRouter, HTTPException, UploadFile, File, BackgroundTasks, Request, Depends
from pydantic import BaseModel, Field
from typing import List, Optional
from pathlib import Path
import uuid
import shutil
import logging
import aiofiles

from routes.deps import (
    db, now_utc, serialize_doc, get_project_by_id, update_project,
    PROJECTS_DIR, UPLOADS_DIR, jobs, create_job, get_job
)
from routes.auth import require_auth, has_role
from routes.projects_common import (
    load_authorized_project,
    process_ppt_upload,
    resolve_company_id_for_creation,
    can_change_project_company,
    can_access_project,
)
from models import (
    Project, ProjectCreate, ProjectUpdate, Slide, JobStatus
)

logger = logging.getLogger("server")

router = APIRouter(tags=["Projects"])


# Project-owned records stored outside the main ``projects`` document. Keep
# this list explicit: company assets, users and brand kits are deliberately
# not included because they are shared by multiple courses.
PROJECT_CLEANUP_FILTERS = {
    "project_assets": lambda project_id: {"project_id": project_id},
    "agent_sessions": lambda project_id: {"projectId": project_id},
    "ppt_uploads": lambda project_id: {"projectId": project_id},
    "ppt_assessment_sources": lambda project_id: {"projectId": project_id},
    "ppt_assessment_drafts": lambda project_id: {"projectId": project_id},
    "assessment_questions": lambda project_id: {"projectId": project_id},
    "questions": lambda project_id: {"projectId": project_id},
    "assessment_generation_jobs": lambda project_id: {"projectId": project_id},
    "quiz_attempts": lambda project_id: {"projectId": project_id},
    "scenarios": lambda project_id: {"project_id": project_id},
    "generation_tasks": lambda project_id: {"project_id": project_id},
    "aesthetic_analyses": lambda project_id: {"projectId": project_id},
    "aesthetic_snapshots": lambda project_id: {"projectId": project_id},
    "analysis_cache": lambda project_id: {
        "$or": [
            {"projectId": project_id},
            {"key": f"course_analysis_{project_id}"},
        ]
    },
    "course_snapshots": lambda project_id: {"projectId": project_id},
    "improvement_previews": lambda project_id: {"projectId": project_id},
    "improvement_approvals": lambda project_id: {"projectId": project_id},
    "apply_jobs": lambda project_id: {"projectId": project_id},
    "tutor_logs": lambda project_id: {"projectId": project_id},
    "tutor_feedback": lambda project_id: {"projectId": project_id},
    "image_gallery": lambda project_id: {"projectId": project_id},
    "leonardo_generations": lambda project_id: {"projectId": project_id},
    "krea_generations": lambda project_id: {"projectId": project_id},
    "kling_generations": lambda project_id: {"projectId": project_id},
    "gamma_generations": lambda project_id: {"projectId": project_id},
    "gamma_refreshes": lambda project_id: {"projectId": project_id},
    "gamma_refresh_backups": lambda project_id: {"projectId": project_id},
    "tts_generations": lambda project_id: {
        "$or": [{"projectId": project_id}, {"project_id": project_id}]
    },
    "heygen_videos": lambda project_id: {
        "$or": [{"projectId": project_id}, {"project_id": project_id}]
    },
    "heygen_batches": lambda project_id: {
        "$or": [{"projectId": project_id}, {"project_id": project_id}]
    },
    "export_logs": lambda project_id: {"projectId": project_id},
    "usage_logs": lambda project_id: {"projectId": project_id},
    "jobs": lambda project_id: {
        "$or": [{"projectId": project_id}, {"project_id": project_id}]
    },
}


async def delete_project_owned_records(project_id: str) -> dict:
    """Delete MongoDB records exclusively owned by *project_id*.

    The operation is retry-safe. The main project document is intentionally
    deleted by the caller only after all related collections have succeeded,
    so a temporary database failure does not hide a course while leaving its
    largest assets orphaned.
    """
    deleted = {}
    # Gamma originals are chunked in GridFS, not oversized BSON asset records.
    from motor.motor_asyncio import AsyncIOMotorGridFSBucket
    gamma_bucket = AsyncIOMotorGridFSBucket(db, bucket_name='gamma_exports')
    async for original in db['gamma_exports.files'].find({'metadata.projectId': project_id}, {'_id': 1}):
        await gamma_bucket.delete(original['_id'])
    for collection_name, build_filter in PROJECT_CLEANUP_FILTERS.items():
        result = await db[collection_name].delete_many(build_filter(project_id))
        if result.deleted_count:
            deleted[collection_name] = result.deleted_count
    return deleted


# ---------------------------------------------------------------------------
# Project CRUD
# ---------------------------------------------------------------------------

from services.astryx_prototype import AstryxContent
from services.astryx_appearance import Appearance
from services.slide_layouts import LayoutRequest


@router.post('/projects/{project_id}/slide-layouts/preview')
async def slide_layout_preview(project_id:str,data:LayoutRequest,user:dict=Depends(require_auth),request:Request=None):
    _astryx_editor(user)
    await load_authorized_project(project_id,user)
    raw=await db.projects.find_one({'id':project_id},{'_id':0})
    if not raw:raise HTTPException(404,'Projeto não encontrado.')
    from services.slide_layouts import preview
    import asyncio
    from routes.export import _get_external_url
    try:return await asyncio.to_thread(preview,raw,data,_get_external_url(request))
    except ValueError as exc:raise HTTPException(422,str(exc))


@router.post('/projects/{project_id}/slide-layouts/apply')
async def slide_layout_apply(project_id:str,data:LayoutRequest,user:dict=Depends(require_auth)):
    _astryx_editor(user)
    await load_authorized_project(project_id,user)
    raw=await db.projects.find_one({'id':project_id},{'_id':0})
    if not raw:raise HTTPException(404,'Projeto não encontrado.')
    from services.slide_layouts import plan,token
    if not data.confirm or data.fingerprint!=token(raw,data.layout,data.slideIds):raise HTTPException(409,'Confirme uma prévia atual do curso e destas opções.')
    try:changes,rows,_=plan(raw,data.layout,data.slideIds)
    except ValueError as exc:raise HTTPException(422,str(exc))
    if not changes:raise HTTPException(422,'Nenhum slide compatível; nada foi alterado.')
    from services.layout_recovery import backup_layout_source
    backup=await backup_layout_source(db,raw,user.get('user_id'),changes)
    guard={'id':project_id,'course':raw['course']}
    if 'updatedAt' in raw:guard['updatedAt']=raw['updatedAt']
    result=await db.projects.update_one(guard,{'$set':{**changes,'updatedAt':now_utc().isoformat()}})
    if result.matched_count!=1:raise HTTPException(409,'O curso mudou. Nenhuma edição foi sobrescrita; prepare nova prévia.')
    return {'changed':len(changes),'backupId':backup,'rows':rows}


class AstryxAppearanceRequest(BaseModel):
    appearance: Appearance
    fingerprint: Optional[str] = None


class AstryxRevisionRequest(AstryxAppearanceRequest):
    slideIds: List[str] = Field(default_factory=list, max_length=500)
    requestId: Optional[str] = None


@router.get('/projects/{project_id}/astryx-revision')
async def astryx_revision_options(project_id: str, user: dict = Depends(require_auth)):
    _astryx_editor(user)
    await load_authorized_project(project_id,user)
    raw=await db.projects.find_one({'id':project_id},{'_id':0})
    from services.astryx_revision import revision_plan
    from services.astryx_appearance import catalog
    try: _,rows=revision_plan(raw,[],{})
    except ValueError as exc:raise HTTPException(422,str(exc))
    return {**catalog(),'slides':rows}


@router.post('/projects/{project_id}/astryx-revision/preview')
async def astryx_revision_preview(project_id: str, data: AstryxRevisionRequest, user: dict = Depends(require_auth)):
    _astryx_editor(user)
    await load_authorized_project(project_id,user)
    raw=await db.projects.find_one({'id':project_id},{'_id':0})
    from services.astryx_revision import revision_plan, source_token
    try: _,rows=revision_plan(raw,data.slideIds,data.appearance.model_dump())
    except ValueError as exc:raise HTTPException(422,str(exc))
    return {'slides':rows,'fingerprint':source_token(raw)}


@router.post('/projects/{project_id}/astryx-revision/create')
async def astryx_revision_create(project_id: str, data: AstryxRevisionRequest, user: dict = Depends(require_auth)):
    _astryx_editor(user)
    await load_authorized_project(project_id,user)
    raw=await db.projects.find_one({'id':project_id},{'_id':0})
    from services.astryx_revision import create_revision
    try:return await create_revision(db,raw,data.slideIds,data.appearance.model_dump(),data.fingerprint,data.requestId,user.get('user_id'),now_utc().isoformat(),PROJECTS_DIR)
    except (ValueError,TypeError,AttributeError) as exc:raise HTTPException(409,str(exc))


@router.get('/design-prototypes/astryx/appearance-options')
async def astryx_appearance_options(user: dict = Depends(require_auth)):
    _astryx_editor(user)
    from services.astryx_appearance import catalog
    return catalog()


@router.get('/projects/{project_id}/astryx-appearance')
async def astryx_project_appearance(project_id: str, user: dict = Depends(require_auth)):
    _astryx_editor(user)
    await load_authorized_project(project_id, user)
    raw = await db.projects.find_one({'id':project_id}, {'_id':0})
    if not raw: raise HTTPException(404, 'Projeto não encontrado.')
    from services.astryx_appearance import catalog, appearance_plan
    options = raw.get('course',{}).get('metadata',{}).get('astryxAppearance',{})
    _, previews = appearance_plan(raw, options)
    return {**catalog(), 'appearance':options, 'eligible':len(previews)}


@router.post('/projects/{project_id}/astryx-appearance/preview')
async def astryx_project_preview(project_id: str, data: AstryxAppearanceRequest, user: dict = Depends(require_auth)):
    _astryx_editor(user)
    await load_authorized_project(project_id, user)
    raw = await db.projects.find_one({'id':project_id}, {'_id':0})
    if not raw: raise HTTPException(404, 'Projeto não encontrado.')
    from services.astryx_appearance import appearance_plan
    from services.agent_quality import fingerprint
    _, previews = appearance_plan(raw, data.appearance.model_dump())
    return {'slides':previews, 'fingerprint':fingerprint(raw), 'totalSlides':len(raw.get('course',{}).get('slides',[]))}


@router.post('/projects/{project_id}/astryx-appearance/apply')
async def astryx_project_apply(project_id: str, data: AstryxAppearanceRequest, user: dict = Depends(require_auth)):
    _astryx_editor(user)
    await load_authorized_project(project_id, user)
    raw = await db.projects.find_one({'id':project_id}, {'_id':0})
    if not raw: raise HTTPException(404, 'Projeto não encontrado.')
    from services.astryx_appearance import appearance_plan
    from services.agent_quality import fingerprint
    if data.fingerprint != fingerprint(raw):
        raise HTTPException(409, 'O curso mudou. Prepare uma nova prévia antes de aplicar.')
    changes, previews = appearance_plan(raw, data.appearance.model_dump())
    if not previews: raise HTTPException(422, 'Este curso não possui telas Astryx compatíveis. Nenhum slide foi convertido.')
    from services.layout_recovery import backup_layout_source
    backup = await backup_layout_source(db, raw, user.get('user_id'), changes)
    guard = {'id':project_id, 'course':raw['course']}
    if 'updatedAt' in raw: guard['updatedAt']=raw['updatedAt']
    result = await db.projects.update_one(guard, {'$set':{**changes,'updatedAt':now_utc().isoformat()}})
    if result.matched_count != 1:
        raise HTTPException(409, 'O curso mudou durante a aplicação. Nenhuma edição foi sobrescrita.')
    return {'changed':True,'backupId':backup,'styledElements':len(previews)}


async def _original_recovery_source(project_id, user):
    _astryx_editor(user)
    await load_authorized_project(project_id, user)
    project = await db.projects.find_one({'id': project_id}, {'_id': 0})
    session = await db.agent_sessions.find_one(
        {'projectId': project_id, 'userId': user.get('user_id')}, {'_id': 0})
    if not session:
        raise HTTPException(404, 'Não foi encontrado um rascunho de origem deste curso para seu usuário.')
    return project, session


@router.get('/projects/{project_id}/original-slides-recovery')
async def original_recovery_preview(project_id: str, user: dict = Depends(require_auth)):
    from services.original_slides_recovery import preview
    project, session = await _original_recovery_source(project_id, user)
    try:
        return preview(project, session)
    except ValueError as exc:
        raise HTTPException(409, str(exc))


class OriginalRecoveryRequest(BaseModel):
    fingerprint: str
    confirm: bool = False


@router.post('/projects/{project_id}/original-slides-recovery')
async def original_recovery_apply(project_id: str, data: OriginalRecoveryRequest,
                                  user: dict = Depends(require_auth)):
    if not data.confirm:
        raise HTTPException(400, 'Confirme a recuperação após revisar a prévia.')
    from services.original_slides_recovery import recover
    from services.layout_recovery import backup_layout_source
    project, session = await _original_recovery_source(project_id, user)
    async def reload_session():
        return (await _original_recovery_source(project_id, user))[1]
    try:
        return await recover(db, project, session, data.fingerprint, user['user_id'],
                             reload_session, backup_layout_source)
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@router.get('/projects/{project_id}/original-slides-visual')
async def original_visual_preview(project_id: str, previewIndex: int = 0,
                                   user: dict = Depends(require_auth)):
    from services.source_visual_composition import plan
    project, session = await _original_recovery_source(project_id, user)
    try:
        slides, review = plan(project, session)
        if not 0 <= previewIndex < len(slides):
            raise HTTPException(422, 'Escolha um slide válido da revisão.')
        return {**review, 'previewIndex':previewIndex,
                'html':slides[previewIndex]['elements'][0]['htmlContent']}
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@router.post('/projects/{project_id}/original-slides-visual')
async def original_visual_apply(project_id: str, data: OriginalRecoveryRequest,
                                 user: dict = Depends(require_auth)):
    if not data.confirm:
        raise HTTPException(400, 'Revise a composição antes de confirmar.')
    from services.source_visual_composition import apply
    from services.layout_recovery import backup_layout_source
    project, session = await _original_recovery_source(project_id, user)
    async def reload_session():
        return (await _original_recovery_source(project_id, user))[1]
    try:
        return await apply(db, project, session, data.fingerprint, user['user_id'],
                           reload_session, backup_layout_source)
    except ValueError as exc:
        raise HTTPException(409, str(exc))


def _astryx_editor(user):
    from routes.auth import has_any_role
    if not has_any_role(user, 'editor', 'company_admin'):
        raise HTTPException(403, 'O protótipo Astryx requer permissão de edição.')


@router.get('/design-prototypes/astryx/defaults')
async def astryx_defaults(user: dict = Depends(require_auth)):
    _astryx_editor(user)
    return AstryxContent().model_dump()


@router.post('/design-prototypes/astryx/preview')
async def astryx_preview(data: AstryxContent, user: dict = Depends(require_auth)):
    _astryx_editor(user)
    from services.astryx_prototype import prototype_project
    return prototype_project(data)


@router.post('/design-prototypes/astryx/export/{kind}')
async def astryx_export(kind: str, data: AstryxContent, user: dict = Depends(require_auth)):
    """Export an unsaved snapshot with the same production exporters, no DB writes."""
    _astryx_editor(user)
    if kind not in ('html', 'scorm'):
        raise HTTPException(400, 'Escolha HTML ou SCORM.')
    import asyncio
    import tempfile
    from fastapi.responses import Response
    from services.astryx_prototype import prototype_project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    snapshot = prototype_project(data)
    with tempfile.TemporaryDirectory(prefix='astryx-preview-') as scratch:
        if kind == 'html':
            result = await generate_standalone_html(snapshot, scratch)
            payload = result.encode('utf-8')
        else:
            path = await asyncio.to_thread(export_scorm_package, Project(**snapshot), scratch, scratch)
            payload = Path(path).read_bytes()
    ext, media = ('html', 'text/html') if kind == 'html' else ('zip', 'application/zip')
    return Response(payload, media_type=media, headers={
        'Content-Disposition': f'attachment; filename="Prototipo_Astryx.{ext}"', 'Cache-Control': 'no-store'})


class AstryxCreate(BaseModel):
    content: AstryxContent
    requestId: uuid.UUID
    sourceProjectId: Optional[str] = None


@router.post('/design-prototypes/astryx/create')
async def astryx_create(data: AstryxCreate, user: dict = Depends(require_auth)):
    """Explicit creation only: a separate three-slide project, never an update."""
    _astryx_editor(user)
    import hashlib
    import json
    from services.astryx_prototype import prototype_project, creation_id
    company_id = await resolve_company_id_for_creation(user)
    if data.sourceProjectId:
        original = await load_authorized_project(data.sourceProjectId, user)
        company_id = original.get('companyId')
    project_id = creation_id(user.get('user_id'), data.requestId)
    fingerprint = hashlib.sha256(json.dumps([data.content.model_dump(), company_id, data.sourceProjectId], sort_keys=True).encode()).hexdigest()
    snapshot = prototype_project(data.content, project_id)
    timestamp = now_utc().isoformat()
    snapshot.update(userId=user.get('user_id'), companyId=company_id, createdAt=timestamp,
                    updatedAt=timestamp, astryxContentHash=fingerprint)
    # _id namespace is deterministic and cannot match regular course IDs.
    key = 'astryx-prototype:' + project_id
    await db.projects.update_one({'_id': key}, {'$setOnInsert': snapshot}, upsert=True)
    stored = await db.projects.find_one({'_id': key}, {'_id': 0})
    if stored.get('astryxContentHash') != fingerprint or stored.get('userId') != user.get('user_id'):
        raise HTTPException(409, 'Esta solicitação já criou outra versão. Abra o protótipo novamente.')
    return {'projectId': project_id, 'slidesCount': 3, 'message': 'Novo protótipo criado; cursos existentes preservados.'}

@router.get("/projects", response_model=List[dict])
async def list_projects(user: dict = Depends(require_auth)):
    """List projects visible to the current user.

    - super_admin: sees ALL projects (including legacy ones without companyId)
    - any other role (company_admin, editor, aprovador, ...): sees only
      projects where companyId == user.companyId.

    Returns a LIGHT projection (only metadata + first slide for thumbnail) so
    the response stays small enough to fit through the production gateway.
    Companies with many heavy projects (slides+inlined media) were hitting
    520 Bad Gateway because the full-document response could exceed
    50+ MB. Frontend (Dashboard.jsx) only needs first slide for the
    SlideMinPreview thumbnail and a slide count.
    """
    pipeline = []
    if not has_role(user, "super_admin"):
        user_company = user.get("companyId")
        if not user_company:
            return []
        pipeline.append({"$match": {"companyId": user_company}})
    pipeline.extend([
        {"$sort": {"createdAt": -1}},
        {"$limit": 500},
        {"$project": {
            "_id": 0,
            "id": 1,
            "name": 1,
            "title": 1,
            "description": 1,
            "tags": 1,
            "createdAt": 1,
            "updatedAt": 1,
            "userId": 1,
            "companyId": 1,
            "source": 1,
            "agentSessionId": 1,
            "createdByAgent": 1,
            "singlePageMode": 1,
            "vlibras": 1,
            "approvalStatus": 1,
            "course": {
                "metadata": "$course.metadata",
                "width": "$course.width",
                "height": "$course.height",
                # Only first slide for the thumbnail preview
                "slides": {"$slice": [{"$ifNull": ["$course.slides", []]}, 1]},
                # Total slide count for the badge
                "slidesCount": {"$size": {"$ifNull": ["$course.slides", []]}},
            },
        }},
    ])
    projects = await db.projects.aggregate(pipeline).to_list(500)
    return projects


@router.post("/projects", response_model=dict)
async def create_project(data: ProjectCreate, user: dict = Depends(require_auth)):
    """Create a new project. Automatically tags it with the creator's
    userId and companyId so per-company isolation works downstream.

    Super_admins may pass `companyId` in the body to attribute the project
    to a specific client company (used when service-providers manage
    multiple companies and need cost reporting per company).
    """
    project = Project(name=data.name, description=data.description)
    project.course.metadata.title = data.name
    project.course.slides = [Slide(title="Slide 1", order=0, background="#FFFFFF")]

    project_dict = project.model_dump()
    project_dict['createdAt'] = project.createdAt.isoformat()
    project_dict['updatedAt'] = project.updatedAt.isoformat()
    project_dict['course']['createdAt'] = project.course.createdAt.isoformat()
    project_dict['course']['updatedAt'] = project.course.updatedAt.isoformat()
    project_dict['source'] = 'manual'
    project_dict['userId'] = user.get('user_id')
    project_dict['companyId'] = await resolve_company_id_for_creation(user, data.companyId)

    await db.projects.insert_one(project_dict)

    project_dir = PROJECTS_DIR / project.id
    (project_dir / "assets").mkdir(parents=True, exist_ok=True)

    return serialize_doc(project_dict)


@router.get("/projects/{project_id}", response_model=dict)
async def get_project(project_id: str, user: dict = Depends(require_auth)):
    """Get project by ID. Enforces per-company access isolation."""
    project = await load_authorized_project(project_id, user)

    # Sanitize any non-string htmlContent (from previous AI bugs)
    from services.docx_assets import repair_reference_html
    needs_fix = repair_reference_html(project.get('course', {}))
    for slide in project.get("course", {}).get("slides", []):
        for el in slide.get("elements", []):
            hc = el.get("htmlContent")
            if hc is not None and not isinstance(hc, str):
                if isinstance(hc, dict):
                    parts = []
                    for k, v in hc.items():
                        if isinstance(v, str):
                            parts.append(f"<p><strong>{k}</strong>: {v}</p>")
                        elif isinstance(v, list):
                            for item in v:
                                if isinstance(item, dict):
                                    label = item.get("label", item.get("title", ""))
                                    desc = item.get("description", item.get("text", ""))
                                    parts.append(f"<p><strong>{label}</strong>: {desc}</p>")
                    el["htmlContent"] = "\n".join(parts) if parts else ""
                else:
                    el["htmlContent"] = str(hc) if hc else ""
                needs_fix = True

    if needs_fix:
        await update_project(project_id, {"course": project["course"]})

    return project


@router.get("/projects/{project_id}/quality-review")
async def preview_quality_review(project_id: str, user: dict = Depends(require_auth)):
    await load_authorized_project(project_id, user)
    raw = await db.projects.find_one({'id': project_id}, {'_id': 0})
    if not raw: raise HTTPException(404, 'Projeto não encontrado.')
    from services.agent_quality import quality_plan, fingerprint
    changes, report = quality_plan(raw)
    count = await db.questions.count_documents({'projectId': project_id})
    return {'fingerprint': fingerprint(raw), 'slides': len(raw.get('course', {}).get('slides', [])),
            'questions': count, 'changes': report, 'fields': len(changes), 'course': raw.get('course', {})}


@router.post("/projects/{project_id}/quality-review")
async def apply_quality_review(project_id: str, request: Request, user: dict = Depends(require_auth)):
    await load_authorized_project(project_id, user)
    raw = await db.projects.find_one({'id': project_id}, {'_id': 0})
    if not raw: raise HTTPException(404, 'Projeto não encontrado.')
    from services.agent_quality import quality_plan, fingerprint
    body = await request.json()
    if body.get('fingerprint') != fingerprint(raw):
        raise HTTPException(409, 'O curso mudou. Reabra a revisão antes de aplicar.')
    changes, report = quality_plan(raw)
    if not changes: return {'changed': False, 'changes': []}
    from services.layout_recovery import backup_layout_source
    backup = await backup_layout_source(db, raw, user.get('user_id'), changes)
    # Fence against any simultaneous edit, even if it omitted updatedAt.
    guard = {'id': project_id, 'course': raw['course']}
    if 'updatedAt' in raw: guard['updatedAt'] = raw['updatedAt']
    result = await db.projects.update_one(guard, {'$set': {**changes, 'updatedAt': now_utc().isoformat()}})
    if result.matched_count != 1:
        raise HTTPException(409, 'O curso mudou durante a revisão. Nenhuma edição foi sobrescrita.')
    return {'changed': True, 'changes': report, 'backupId': backup,
            'message': 'Ajustes salvos. Slides, banco de questões, notas e configurações preservados.'}


@router.post("/projects/{project_id}/recover-activity-layout")
async def recover_activity_layout(project_id: str, request: Request, user: dict = Depends(require_auth)):
    """Explicit, backed-up metadata recovery, guarded against concurrent edits."""
    await load_authorized_project(project_id, user)
    raw = await db.projects.find_one({'id':project_id}, {'_id':0})
    if not raw: raise HTTPException(404, 'Projeto não encontrado.')
    body = await request.json()
    revision = raw.get('updatedAt')
    normalized_revision = revision.isoformat() if hasattr(revision, 'isoformat') else revision
    if body.get('expectedUpdatedAt') != normalized_revision:
        raise HTTPException(409, 'O projeto foi alterado. Reabra o curso antes de restaurar o enquadramento.')
    from services.layout_recovery import layout_recovery_plan, reference_layout_plan, backup_layout_source
    skipped = []
    if body.get('referenceCourse') is not None:
        try: changes, slides, skipped = reference_layout_plan(raw, body['referenceCourse'])
        except (ValueError, TypeError, KeyError) as exc: raise HTTPException(400, str(exc))
    else: changes, slides = layout_recovery_plan(raw)
    if not changes: return {'recoveredSlides':[], 'skippedSlides':skipped, 'message':'Nenhum enquadramento compatível encontrado. O curso não foi alterado.'}
    # A failed backup aborts the recovery; never save without a recoverable copy.
    recovery_id = await backup_layout_source(db, raw, user.get('user_id'), changes)
    guard = {'id':project_id, 'updatedAt':revision} if 'updatedAt' in raw else {'id':project_id, 'updatedAt':{'$exists':False}}
    result = await db.projects.update_one(guard, {'$set':{**changes, 'updatedAt':now_utc().isoformat()}})
    if result.matched_count != 1:
        raise HTTPException(409, 'O projeto mudou durante a restauração. Nenhum enquadramento foi sobrescrito. Reabra o curso e tente novamente.')
    logger.info('Layout recovery %s: project=%s slides=%s metadata-only fields=%d', recovery_id, project_id, slides, len(changes))
    return {'recoveredSlides':slides, 'skippedSlides':skipped, 'recoveryId':recovery_id, 'message':'Enquadramento restaurado. Conteúdo preservado.'}


@router.post("/projects/{project_id}/recover-export-copy")
async def recover_export_copy(project_id: str, request: Request, user: dict = Depends(require_auth)):
    """Explicit complete recovery into a separate draft, with tenant fencing."""
    original = await load_authorized_project(project_id,user)
    body = await request.json()
    from services.course_recovery_copy import recovered_project
    try:
        recovered = recovered_project(original,body.get('referenceCourse'),user.get('user_id'),now_utc().isoformat(),body.get('requestId'))
    except (ValueError,TypeError,KeyError) as exc:
        raise HTTPException(400,str(exc))
    # Stable unique Mongo key makes a retry of this request return the same copy.
    # Never update the original project or overwrite edits to a recovered draft.
    key='html-recovery:'+recovered['id']
    await db.projects.update_one({'_id':key},{'$setOnInsert':recovered},upsert=True)
    return {'projectId':recovered['id'],'name':recovered['name'],'slidesCount':len(recovered['course']['slides']),
            'message':'Cópia criada. O curso original não foi alterado. Links externos antigos podem exigir atualização.'}


@router.put("/projects/{project_id}", response_model=dict)
async def update_project_endpoint(project_id: str, data: ProjectUpdate, user: dict = Depends(require_auth)):
    """Update project. Enforces per-company access isolation.

    Returns a lightweight ack instead of the full project document — projects
    can grow to many MB (slides + base64-inlined media + htmlContent), and
    serialising the whole thing here was causing 502 Bad Gateway in production
    (proxy timeout / response too large). Frontend re-fetches via GET when it
    needs the fresh state.

    `companyId` in the body re-assigns the project to a different company.
    Only super_admin may use this — other roles have it silently dropped.
    """
    await load_authorized_project(project_id, user)
    update_data = data.model_dump(exclude_unset=True)

    # Company re-assignment guard
    if 'companyId' in update_data:
        new_company_id = update_data.get('companyId')
        if not can_change_project_company(user):
            # Silently drop — non-super-admins cannot reattribute projects
            update_data.pop('companyId', None)
        elif new_company_id:
            # Validate target company exists
            company = await db.companies.find_one({"id": new_company_id}, {"_id": 0, "id": 1})
            if not company:
                raise HTTPException(status_code=400, detail=f"Company '{new_company_id}' not found")

    if 'name' in update_data:
        update_data['course.metadata.title'] = update_data['name']

    await update_project(project_id, update_data)

    return {"success": True, "id": project_id, "updated": list(update_data.keys())}


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str, user: dict = Depends(require_auth)):
    """Delete a project and all course-owned records and binary assets.

    Company-level resources (brand kit/library, users and settings) remain
    untouched because they can be shared by other projects.
    """
    await load_authorized_project(project_id, user)

    try:
        cleanup = await delete_project_owned_records(project_id)
        project_result = await db.projects.delete_one({"id": project_id})
    except Exception as exc:
        logger.exception("Failed cascading deletion for project %s", project_id)
        raise HTTPException(
            status_code=503,
            detail="Não foi possível concluir a limpeza do curso. Tente novamente.",
        ) from exc

    project_dir = PROJECTS_DIR / project_id
    if project_dir.exists():
        shutil.rmtree(project_dir)

    logger.info(
        "Project %s deleted with related records: %s", project_id, cleanup
    )
    return {
        "message": "Project deleted",
        "deleted": {
            "projects": project_result.deleted_count,
            **cleanup,
        },
    }


# ---------------------------------------------------------------------------
# Static simulator repair (legacy helper for old AI-generated courses)
# ---------------------------------------------------------------------------

@router.post("/projects/{project_id}/duplicate", response_model=dict)
async def duplicate_project(project_id: str, user: dict = Depends(require_auth)):
    """Deep-copy a project into a new one (admins only).

    RBAC:
      • super_admin  → may duplicate any project.
      • company_admin → only projects in their own company; the copy is also
        tagged with the caller's company.
      • other roles → 403.

    What gets copied:
      • The full course tree (slides, elements, quizzes, animations, etc.)
      • The project's assets directory (uploaded media, background images).

    What gets regenerated (to avoid collisions when both projects are open):
      • project.id
      • every slide.id
      • every element.id
      • timestamps
      • name gains " (Cópia)" suffix
      • createdBy/companyId reflect the CALLER, not the original owner —
        so a super_admin duplicating a course into their own company for
        editing does not accidentally leave the original ownership metadata.
    """
    role = user.get("role")
    if role not in ("super_admin", "company_admin"):
        raise HTTPException(status_code=403, detail="Somente admins podem duplicar cursos")

    # Reuse the same access check the rest of the app uses so we don't leak
    # projects across companies.
    original = await load_authorized_project(project_id, user)
    if not original:
        raise HTTPException(status_code=404, detail="Curso não encontrado")

    # Deep copy — Mongo docs are dicts of JSON-serializable primitives, so
    # a json round-trip is the safest way to avoid shared references.
    import copy
    import json as _json
    from datetime import datetime, timezone as _tz
    new_doc = copy.deepcopy(original)
    # Drop any residual _id in case load_authorized_project ever starts
    # including it (currently it doesn't).
    new_doc.pop("_id", None)

    new_project_id = str(uuid.uuid4())
    new_doc["id"] = new_project_id
    new_doc["name"] = f"{original.get('name', 'Curso')} (Cópia)"
    new_doc["source"] = "duplicate"
    new_doc["userId"] = user.get("user_id")
    new_doc["companyId"] = await resolve_company_id_for_creation(user, None)
    now_iso = datetime.now(_tz.utc).isoformat()
    new_doc["createdAt"] = now_iso
    new_doc["updatedAt"] = now_iso
    if isinstance(new_doc.get("course"), dict):
        new_doc["course"]["createdAt"] = now_iso
        new_doc["course"]["updatedAt"] = now_iso
        # Regenerate slide/element ids so cross-project undo/history or
        # in-memory caches in the editor don't collide.
        for slide in new_doc["course"].get("slides") or []:
            slide["id"] = str(uuid.uuid4())
            for el in slide.get("elements") or []:
                el["id"] = str(uuid.uuid4())

    await db.projects.insert_one(new_doc)

    # Best-effort asset directory copy. If it fails, we don't roll back —
    # the duplicated course will just miss its uploaded media until re-added.
    try:
        src_dir = PROJECTS_DIR / project_id
        dst_dir = PROJECTS_DIR / new_project_id
        if src_dir.exists():
            shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True)
        else:
            (dst_dir / "assets").mkdir(parents=True, exist_ok=True)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[duplicate {project_id}->{new_project_id}] asset copy failed: {e}")

    logger.info(
        f"[duplicate] user={user.get('user_id')} role={role} "
        f"src={project_id} -> dst={new_project_id}"
    )
    # Round-trip through serialize_doc to strip any residual ObjectId
    return serialize_doc(new_doc)



@router.post("/projects/{project_id}/fix-simulators")
async def fix_simulators(project_id: str, user: dict = Depends(require_auth)):
    """Detect and fix static simulators in a course by adding JavaScript interactivity."""
    import re as _re

    project = await load_authorized_project(project_id, user)
    slides = project.get("course", {}).get("slides", [])
    fixed_count = 0

    for slide in slides:
        elements = slide.get("elements", [])
        title = str(slide.get("title") or "")
        visible_text = " ".join(
            str(el.get("htmlContent") or el.get("content") or "")
            for el in elements
        )
        is_named_simulator = bool(_re.search(r"simula(?:ção|cao)\s*:", title + " " + visible_text, _re.IGNORECASE))
        has_functional_document = False
        if is_named_simulator:
            from services.ai_agent import _interactive_html_is_functional
            has_functional_document = any(
                el.get("type") == "html"
                and _interactive_html_is_functional(el.get("htmlContent", ""), "simulator")
                for el in elements
            )
        if is_named_simulator and not has_functional_document:
            from services.ai_agent import _build_simulator_fallback_html, _wrap_interactive_fullbleed
            from models import generate_id
            fallback_context = {
                "title": title or "Simulação prática",
                "elements": elements,
                "moduleName": slide.get("moduleName", ""),
            }
            slide["elements"] = [{
                "id": generate_id(),
                "type": "html",
                "htmlContent": _wrap_interactive_fullbleed(_build_simulator_fallback_html(fallback_context)),
                "x": 0, "y": 0, "width": 1920, "height": 820,
                "htmlDisplayMode": "fit", "zIndex": 1,
            }]
            fixed_count += 1
            continue

        for el in slide.get("elements", []):
            if el.get("type") not in ("html", "text"):
                continue
            hc = el.get("htmlContent", "")
            if not isinstance(hc, str):
                continue

            hc_lower = hc.lower()

            # Detect C-Rate simulator (buttons with C values but no onclick)
            is_crate_sim = ("c-rate" in hc_lower or "simulador" in hc_lower) and ("descarga" in hc_lower or "capacidade" in hc_lower)
            has_js = "onclick" in hc_lower or "<script" in hc_lower or "addEventListener" in hc_lower

            if is_crate_sim and not has_js:
                cap_match = _re.search(r'(\d+)\s*Ah', hc)
                capacity = int(cap_match.group(1)) if cap_match else 100

                crate_matches = _re.findall(r'([\d.]+)C\s*\((\d+)A\)', hc)
                if not crate_matches:
                    crate_matches = [("0.5", "50"), ("1", "100"), ("2", "200")]

                el["htmlContent"] = _build_crate_simulator(capacity, crate_matches)
                fixed_count += 1
                continue

            # Generic simulator detection (buttons without onclick)
            has_buttons = "<button" in hc_lower and "onclick" not in hc_lower
            has_display = "resultado" in hc_lower or "display" in hc_lower or "output" in hc_lower
            if has_buttons and has_display and not has_js:
                def _add_onclick(match):
                    btn_html = match.group(0)
                    if "onclick" not in btn_html.lower():
                        btn_html = btn_html.replace("<button", '<button onclick="this.style.opacity=0.7;setTimeout(()=>this.style.opacity=1,200)"', 1)
                    return btn_html

                new_hc = _re.sub(r'<button[^>]*>.*?</button>', _add_onclick, hc, flags=_re.DOTALL | _re.IGNORECASE)
                if new_hc != hc:
                    el["htmlContent"] = new_hc
                    fixed_count += 1

    if fixed_count > 0:
        course = project.get("course", {})
        course["slides"] = slides
        await update_project(project_id, {"course": course})

    return {
        "status": "ok",
        "fixed": fixed_count,
        "message": f"{fixed_count} simulador(es) corrigido(s)" if fixed_count > 0 else "Nenhum simulador estático encontrado"
    }


def _build_crate_simulator(capacity: int, crate_values: list) -> str:
    """Build a fully interactive C-Rate simulator with JavaScript."""
    buttons_html = ""
    for c_val, amps in crate_values:
        buttons_html += f'<button onclick="simulate({c_val}, {amps})" style="padding:12px 24px;border:none;border-radius:10px;background:linear-gradient(135deg,#6366f1,#8b5cf6);color:#fff;font-weight:700;font-size:15px;cursor:pointer;transition:all 0.3s;box-shadow:0 4px 15px rgba(99,102,241,0.4);" onmouseover="this.style.transform=\'translateY(-2px)\';this.style.boxShadow=\'0 6px 20px rgba(99,102,241,0.6)\'" onmouseout="this.style.transform=\'translateY(0)\';this.style.boxShadow=\'0 4px 15px rgba(99,102,241,0.4)\'">{c_val}C ({amps}A)</button>\n'

    return f'''<div style="font-family:'Segoe UI',system-ui,sans-serif;max-width:800px;margin:0 auto;padding:20px;">
  <div style="text-align:center;margin-bottom:24px;">
    <h2 style="color:#e2e8f0;font-size:26px;margin:0 0 8px 0;">Simulador de C-Rate</h2>
    <span style="background:linear-gradient(135deg,#6366f1,#8b5cf6);color:#fff;padding:6px 16px;border-radius:20px;font-size:13px;font-weight:600;">Capacidade: {capacity}Ah</span>
  </div>

  <div style="display:flex;gap:12px;justify-content:center;flex-wrap:wrap;margin-bottom:24px;">
    {buttons_html}
  </div>

  <div id="result-panel" style="background:linear-gradient(135deg,#1e293b,#0f172a);border:1px solid #334155;border-radius:16px;padding:24px;text-align:center;min-height:140px;display:flex;flex-direction:column;align-items:center;justify-content:center;transition:all 0.5s;">
    <div id="result-label" style="color:#94a3b8;font-size:14px;margin-bottom:8px;">Selecione uma taxa C acima</div>
    <div id="result-value" style="color:#22d3ee;font-size:42px;font-weight:800;line-height:1;"></div>
    <div id="result-details" style="color:#94a3b8;font-size:13px;margin-top:12px;"></div>
  </div>

  <div id="bar-container" style="margin-top:20px;display:none;">
    <div style="display:flex;justify-content:space-between;margin-bottom:6px;">
      <span style="color:#94a3b8;font-size:12px;">0%</span>
      <span id="bar-label" style="color:#22d3ee;font-size:12px;font-weight:600;">100%</span>
    </div>
    <div style="background:#1e293b;border-radius:10px;height:20px;overflow:hidden;border:1px solid #334155;">
      <div id="bar-fill" style="height:100%;border-radius:10px;transition:width 1.5s ease-out,background 1s;width:100%;background:linear-gradient(90deg,#22d3ee,#6366f1);"></div>
    </div>
    <div style="display:flex;justify-content:space-between;margin-top:8px;">
      <span style="color:#64748b;font-size:11px;">Descarga Lenta</span>
      <span style="color:#64748b;font-size:11px;">Descarga Rapida</span>
    </div>
  </div>

  <div id="info-box" style="margin-top:20px;background:#1e293b;border-left:4px solid #6366f1;border-radius:0 8px 8px 0;padding:16px;display:none;">
    <p id="info-text" style="color:#cbd5e1;font-size:13px;line-height:1.6;margin:0;"></p>
  </div>

  <script>
    function simulate(cRate, amps) {{
      var capacity = {capacity};
      var hours = capacity / amps;
      var minutes = Math.round(hours * 60);
      var timeStr = hours >= 1 ? hours.toFixed(1) + ' horas' : minutes + ' minutos';

      document.getElementById('result-label').textContent = 'Tempo Estimado de Descarga';
      document.getElementById('result-value').textContent = timeStr;
      document.getElementById('result-details').textContent = 
        'Taxa: ' + cRate + 'C | Corrente: ' + amps + 'A | Capacidade: ' + capacity + 'Ah';

      var panel = document.getElementById('result-panel');
      panel.style.borderColor = '#6366f1';
      panel.style.boxShadow = '0 0 30px rgba(99,102,241,0.2)';

      var barContainer = document.getElementById('bar-container');
      barContainer.style.display = 'block';
      var barFill = document.getElementById('bar-fill');
      var pct = Math.max(10, Math.min(100, (1 / cRate) * 50));
      barFill.style.width = pct + '%';
      document.getElementById('bar-label').textContent = Math.round(pct) + '% eficiencia relativa';

      if (cRate >= 2) {{
        barFill.style.background = 'linear-gradient(90deg,#ef4444,#f97316)';
      }} else if (cRate >= 1) {{
        barFill.style.background = 'linear-gradient(90deg,#f59e0b,#22d3ee)';
      }} else {{
        barFill.style.background = 'linear-gradient(90deg,#22d3ee,#10b981)';
      }}

      var infoBox = document.getElementById('info-box');
      infoBox.style.display = 'block';
      var infoText = document.getElementById('info-text');
      if (cRate <= 0.5) {{
        infoText.innerHTML = '<strong>Taxa Baixa (' + cRate + 'C):</strong> Descarga lenta e controlada. Ideal para maximizar a vida util da bateria. Menor stress termico e quimico nas celulas.';
      }} else if (cRate <= 1) {{
        infoText.innerHTML = '<strong>Taxa Moderada (' + cRate + 'C):</strong> Equilibrio entre desempenho e longevidade. Uso tipico em aplicacoes padrao como veiculos eletricos em condicoes normais.';
      }} else {{
        infoText.innerHTML = '<strong>Taxa Alta (' + cRate + 'C):</strong> Descarga rapida com maior geracao de calor. Reduz a vida util da bateria. Usada em situacoes de alta demanda como aceleracao.';
      }}
    }}
  </script>
</div>'''


# ---------------------------------------------------------------------------
# Course get/save (legacy endpoints that mirror GET/PUT on /projects)
# ---------------------------------------------------------------------------

@router.get("/course/{project_id}")
async def get_course(project_id: str, user: dict = Depends(require_auth)):
    """Get course data for a project"""
    project = await load_authorized_project(project_id, user)
    return project.get('course', {})


@router.post("/course/{project_id}/save")
async def save_course(project_id: str, course_data: dict, user: dict = Depends(require_auth)):
    """Save course data"""
    existing = await load_authorized_project(project_id, user)
    from services.layout_recovery import layout_recovery_plan, layout_metadata_regression
    # Do not replace a complete saved layout with a partial activity-only
    # snapshot. Authoring metadata must survive saves as well as exports.
    if layout_metadata_regression(existing,course_data) or (not layout_recovery_plan(existing)[0] and layout_recovery_plan({'course':course_data})[0]):
        raise HTTPException(409, 'O salvamento descartaria o enquadramento de atividades. O curso anterior foi preservado. Reabra o projeto antes de continuar.')
    await update_project(project_id, {"course": course_data})
    return {"message": "Course saved"}


# ---------------------------------------------------------------------------
# Job status (for PPT background processing)
# ---------------------------------------------------------------------------

@router.get("/job/{job_id}", response_model=JobStatus)
async def get_job_status(job_id: str, user: dict = Depends(require_auth)):
    """Get a job only when it belongs to the caller's tenant."""
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if not has_role(user, "super_admin"):
        allowed = False
        user_company = user.get("companyId")
        job_company = job.get("companyId")

        if user_company and job_company:
            allowed = user_company == job_company
        elif job.get("projectId"):
            project = await get_project_by_id(job["projectId"])
            allowed = bool(project and can_access_project(user, project))
        elif job.get("userId"):
            allowed = job.get("userId") == user.get("user_id")

        if not allowed:
            # Do not reveal whether a job from another tenant exists.
            raise HTTPException(status_code=404, detail="Job not found")

    return JobStatus(**job)


# ---------------------------------------------------------------------------
# PPT Upload (chunked + legacy)
# ---------------------------------------------------------------------------

@router.post("/ppt/upload/init")
async def init_chunked_upload(request: Request, user: dict = Depends(require_auth)):
    """Initialize a chunked PPT upload - returns an upload_id"""
    body = await request.json()
    filename = body.get('filename', 'upload.pptx')
    total_size = body.get('totalSize', 0)
    requested_company_id = body.get('companyId')

    if not filename.lower().endswith(('.ppt', '.pptx')):
        raise HTTPException(status_code=400, detail="Tipo de arquivo invalido. Apenas PPT/PPTX sao permitidos.")

    if total_size > 100 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Arquivo muito grande. Tamanho maximo: 100MB.")

    upload_id = str(uuid.uuid4())
    upload_path = UPLOADS_DIR / f"chunk_{upload_id}"
    upload_path.mkdir(parents=True, exist_ok=True)

    upload_meta = {
        'filename': filename,
        'totalSize': total_size,
        'receivedSize': 0,
        'chunkCount': 0,
        'path': str(upload_path),
        'userId': user.get('user_id'),
        'companyId': await resolve_company_id_for_creation(user, requested_company_id),
    }

    # Store in memory AND MongoDB (survives restarts/deploys)
    jobs[f"upload_{upload_id}"] = upload_meta
    try:
        await db.ppt_uploads.update_one(
            {"uploadId": upload_id},
            {"$set": {"uploadId": upload_id, **upload_meta, "createdAt": now_utc().isoformat()}},
            upsert=True,
        )
    except Exception as e:
        logger.warning(f"Failed to persist upload meta to MongoDB (non-fatal): {e}")

    logger.info(f"Chunked upload initialized: {upload_id}, file={filename}, size={total_size}")
    return {"uploadId": upload_id}


@router.post("/ppt/upload/chunk/{upload_id}")
async def upload_chunk(
    upload_id: str,
    chunk: UploadFile = File(...),
    chunk_index: int = 0,
    user: dict = Depends(require_auth),
):
    """Upload a single chunk of a PPT file"""
    meta_key = f"upload_{upload_id}"
    meta = jobs.get(meta_key)

    # If not in memory, try to recover from MongoDB (after deploy/restart)
    if not meta:
        try:
            mongo_meta = await db.ppt_uploads.find_one({"uploadId": upload_id}, {"_id": 0})
            if mongo_meta:
                upload_path = Path(mongo_meta.get('path', str(UPLOADS_DIR / f"chunk_{upload_id}")))
                upload_path.mkdir(parents=True, exist_ok=True)
                meta = {
                    'filename': mongo_meta.get('filename', 'upload.pptx'),
                    'totalSize': mongo_meta.get('totalSize', 0),
                    'receivedSize': mongo_meta.get('receivedSize', 0),
                    'chunkCount': mongo_meta.get('chunkCount', 0),
                    'path': str(upload_path),
                    'userId': mongo_meta.get('userId'),
                    'companyId': mongo_meta.get('companyId'),
                }
                jobs[meta_key] = meta
                logger.info(f"Recovered upload state from MongoDB: {upload_id}")
        except Exception as e:
            logger.warning(f"Failed to recover upload state from MongoDB: {e}")

    if not meta:
        raise HTTPException(status_code=410, detail="Upload expirado ou servidor reiniciou. Por favor, tente importar o arquivo novamente.")

    if not has_role(user, "super_admin"):
        if (
            not meta.get("companyId")
            or meta.get("companyId") != user.get("companyId")
            or not meta.get("userId")
            or meta.get("userId") != user.get("user_id")
        ):
            raise HTTPException(status_code=404, detail="Upload não encontrado")

    content = await chunk.read()
    chunk_path = Path(meta['path']) / f"chunk_{chunk_index:04d}"
    async with aiofiles.open(chunk_path, 'wb') as f:
        await f.write(content)

    meta['receivedSize'] += len(content)
    meta['chunkCount'] += 1

    return {"received": len(content), "totalReceived": meta['receivedSize']}


@router.post("/ppt/upload/complete/{upload_id}")
async def complete_chunked_upload(
    upload_id: str,
    background_tasks: BackgroundTasks,
    project_name: Optional[str] = None,
    user: dict = Depends(require_auth),
):
    """Complete a chunked upload and start processing"""
    meta_key = f"upload_{upload_id}"
    meta = jobs.get(meta_key)

    # Try to recover from MongoDB if not in memory
    if not meta:
        try:
            mongo_meta = await db.ppt_uploads.find_one({"uploadId": upload_id}, {"_id": 0})
            if mongo_meta:
                meta = {
                    'filename': mongo_meta.get('filename', 'upload.pptx'),
                    'totalSize': mongo_meta.get('totalSize', 0),
                    'receivedSize': mongo_meta.get('receivedSize', 0),
                    'chunkCount': mongo_meta.get('chunkCount', 0),
                    'path': mongo_meta.get('path', str(UPLOADS_DIR / f"chunk_{upload_id}")),
                    'userId': mongo_meta.get('userId'),
                    'companyId': mongo_meta.get('companyId'),
                }
                jobs[meta_key] = meta
        except Exception:
            pass

    if not meta:
        raise HTTPException(status_code=410, detail="Upload expirado. Por favor, tente importar novamente.")

    if not has_role(user, "super_admin"):
        if (
            not meta.get("companyId")
            or meta.get("companyId") != user.get("companyId")
            or not meta.get("userId")
            or meta.get("userId") != user.get("user_id")
        ):
            raise HTTPException(status_code=404, detail="Upload não encontrado")

    filename = meta['filename']
    chunk_dir = Path(meta['path'])

    project_name = project_name or Path(filename).stem
    final_path = UPLOADS_DIR / f"{upload_id}_{filename}"

    chunk_files = sorted(chunk_dir.glob("chunk_*"))
    if not chunk_files:
        raise HTTPException(status_code=400, detail="Nenhum chunk recebido.")

    async with aiofiles.open(final_path, 'wb') as out:
        for cf in chunk_files:
            async with aiofiles.open(cf, 'rb') as inp:
                data = await inp.read()
                await out.write(data)

    shutil.rmtree(str(chunk_dir), ignore_errors=True)
    del jobs[meta_key]
    try:
        await db.ppt_uploads.delete_one({"uploadId": upload_id})
    except Exception:
        pass

    # Persist assembled PPT file to MongoDB so it survives deploy/restart
    try:
        import base64 as _b64
        async with aiofiles.open(final_path, 'rb') as pf:
            ppt_bytes = await pf.read()
        await db.ppt_uploads.update_one(
            {"path": str(final_path)},
            {"$set": {
                "filename": filename,
                "path": str(final_path),
                "data": _b64.b64encode(ppt_bytes).decode('ascii'),
                "createdAt": now_utc().isoformat(),
            }},
            upsert=True,
        )
    except Exception as e:
        logger.warning(f"Failed to persist chunked PPT to MongoDB (non-fatal): {e}")

    project = Project(name=project_name)
    project_dict = project.model_dump()
    project_dict['createdAt'] = project.createdAt.isoformat()
    project_dict['updatedAt'] = project.updatedAt.isoformat()
    project_dict['course']['createdAt'] = project.course.createdAt.isoformat()
    project_dict['course']['updatedAt'] = project.course.updatedAt.isoformat()
    project_dict['status'] = 'processing'
    project_dict['source'] = 'ppt'
    project_dict['userId'] = meta.get('userId')
    project_dict['companyId'] = meta.get('companyId')

    await db.projects.insert_one(project_dict)

    project_dir = PROJECTS_DIR / project.id
    (project_dir / "assets").mkdir(parents=True, exist_ok=True)

    job_id = str(uuid.uuid4())
    job_data = {
        'id': job_id,
        'type': 'ppt_import',
        'status': 'pending',
        'progress': 0,
        'message': 'Upload completo, iniciando processamento...',
        'result': None,
        'projectId': project.id,
        'companyId': project_dict.get('companyId'),
        'userId': project_dict.get('userId'),
    }
    jobs[job_id] = job_data
    await create_job(job_id, job_data)

    background_tasks.add_task(process_ppt_upload, job_id, str(final_path), project.id)

    logger.info(f"Chunked upload complete: {upload_id}, file={filename}, project={project.id}")
    return {
        "jobId": job_id,
        "projectId": project.id,
        "message": "File uploaded, processing started"
    }


@router.post("/ppt/upload")
async def upload_ppt(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    project_name: Optional[str] = None,
    company_id: Optional[str] = None,
    user: dict = Depends(require_auth),
):
    """Upload and process a PPT/PPTX file (legacy non-chunked flow).
    `company_id` (super_admin only) attributes the project to a specific
    client company; ignored for regular users."""
    logger.info(f"PPT upload received: filename={file.filename}, content_type={file.content_type}, size_hint={file.size}")

    if not file.filename.lower().endswith(('.ppt', '.pptx')):
        logger.warning(f"PPT upload rejected: invalid file type: {file.filename}")
        raise HTTPException(status_code=400, detail="Invalid file type. Only PPT/PPTX files are allowed.")

    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 50MB.")

    project_name = project_name or Path(file.filename).stem
    project = Project(name=project_name)

    project_dict = project.model_dump()
    project_dict['createdAt'] = project.createdAt.isoformat()
    project_dict['updatedAt'] = project.updatedAt.isoformat()
    project_dict['course']['createdAt'] = project.course.createdAt.isoformat()
    project_dict['course']['updatedAt'] = project.course.updatedAt.isoformat()
    project_dict['status'] = 'processing'
    project_dict['source'] = 'ppt'
    project_dict['userId'] = user.get('user_id')
    project_dict['companyId'] = await resolve_company_id_for_creation(user, company_id)

    await db.projects.insert_one(project_dict)

    project_dir = PROJECTS_DIR / project.id
    (project_dir / "assets").mkdir(parents=True, exist_ok=True)

    import re as _re_fn
    safe_filename = _re_fn.sub(r'[^\w\-_. ]', '_', file.filename)
    upload_path = UPLOADS_DIR / f"{project.id}_{safe_filename}"
    async with aiofiles.open(upload_path, 'wb') as f:
        await f.write(content)

    # Create job ID early (needed for MongoDB persist)
    job_id = str(uuid.uuid4())

    # Persist PPT file to MongoDB so it survives deploy/restart
    ppt_persisted = False
    for _persist_attempt in range(3):
        try:
            import base64 as _b64
            await db.ppt_uploads.update_one(
                {"projectId": project.id},
                {"$set": {
                    "projectId": project.id,
                    "jobId": job_id,
                    "filename": safe_filename,
                    "path": str(upload_path),
                    "fileSize": len(content),
                    "data": _b64.b64encode(content).decode('ascii'),
                    "createdAt": now_utc().isoformat(),
                }},
                upsert=True,
            )
            ppt_persisted = True
            logger.info(f"PPT file persisted to MongoDB: {project.id}/{safe_filename} ({len(content)} bytes)")
            break
        except Exception as e:
            logger.warning(f"Failed to persist PPT to MongoDB (attempt {_persist_attempt+1}): {e}")
            if _persist_attempt < 2:
                import asyncio as _aio
                await _aio.sleep(2)

    if not ppt_persisted:
        logger.error(f"CRITICAL: PPT file NOT persisted to MongoDB after 3 attempts: {project.id}")
        if len(content) > 12 * 1024 * 1024:
            logger.warning(f"PPT file is {len(content)} bytes - too large for MongoDB BSON limit (16MB). Skipping persist.")

    jobs[job_id] = {
        'id': job_id,
        'status': 'pending',
        'progress': 0,
        'message': 'Upload received, starting processing...',
        'result': None
    }

    background_tasks.add_task(process_ppt_upload, job_id, str(upload_path), project.id)

    return {
        "jobId": job_id,
        "projectId": project.id,
        "message": "File uploaded, processing started"
    }


# ---------------------------------------------------------------------------
# Design template application
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/apply-watermark-all")
async def apply_watermark_to_all_slides(project_id: str, user: dict = Depends(require_auth)):
    """Apply the brand-kit logo as a watermark to EVERY slide of the project.

    User-facing trigger: button "Aplicar marca d'agua em TODOS os slides"
    in the Brand Library section of the slide properties panel. Lets the
    author refresh the watermark on an already-generated course without
    regenerating from scratch (which would lose any manual tweaks).

    The actual logic is shared with the generation pipeline via
    `services.ai_agent.apply_brand_logo_to_slides()`, so the result is
    pixel-identical to what `generate_course_from_storyboard()` would
    produce. Idempotent: re-running cleans stale logos first.

    Returns: { appliedCount: int, totalSlides: int }
    """
    from datetime import datetime, timezone
    from services.ai_agent import apply_brand_logo_to_slides

    project = await load_authorized_project(project_id, user)

    # Resolve the brand kit. Priority: project's overriding brandKit (if
    # any) → company.brandKit. If neither has logoUrl, fail fast with a
    # friendly message so the UI can guide the user to the admin settings.
    brand_kit = project.get("brandKit") or {}
    if not brand_kit.get("logoUrl"):
        company_id = project.get("companyId")
        if company_id:
            from routes.deps import db
            company = await db.companies.find_one({"id": company_id}, {"_id": 0, "brandKit": 1})
            if company and company.get("brandKit"):
                brand_kit = company["brandKit"]
    if not brand_kit or not brand_kit.get("logoUrl"):
        raise HTTPException(
            status_code=400,
            detail="Nenhum logo configurado na Brand Kit da empresa. Acesse Admin → Biblioteca de Marca para fazer upload do logo.",
        )

    slides = (project.get("course") or {}).get("slides") or []
    if not slides:
        raise HTTPException(status_code=400, detail="O projeto nao tem slides para aplicar marca d'agua.")

    applied = apply_brand_logo_to_slides(slides, brand_kit)

    # Persist the mutation. We rewrite course.slides + updatedAt so the
    # frontend's autosync picks up the change immediately on reload.
    from routes.deps import db
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {
            "course.slides": slides,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }},
    )
    return {"appliedCount": applied, "totalSlides": len(slides)}


class ApplyBackgroundAllRequest(BaseModel):
    backgroundImage: str  # absolute path like "/api/companies/.../file"
    backgroundImageSource: Optional[str] = "brand_library"


@router.post("/projects/{project_id}/apply-background-all")
async def apply_background_to_all_slides(
    project_id: str,
    req: ApplyBackgroundAllRequest,
    user: dict = Depends(require_auth),
):
    """Apply ONE background image to EVERY slide of the project.

    User-facing trigger: the "Aplicar em TODOS os slides do curso" toggle
    inside the Brand Library picker (Editor → Properties panel → Trocar
    imagem da biblioteca). Lets the author broadcast a brand-library
    image as the global background in a single click — equivalent to
    the "Fundo Global → Todos" shortcut the Agent IA pipeline already
    has for the generation phase, but exposed AFTER the course is
    generated.

    Each slide's `backgroundImage` is overwritten and tagged with
    `backgroundImageSource` so the UI can show the proper indicator
    (and the "Remover imagem deste slide" button) on individual slides.

    Returns: { appliedCount: int, totalSlides: int }
    """
    from datetime import datetime, timezone

    if not (req.backgroundImage or "").strip():
        raise HTTPException(status_code=400, detail="backgroundImage is required")

    project = await load_authorized_project(project_id, user)
    slides = (project.get("course") or {}).get("slides") or []
    if not slides:
        raise HTTPException(status_code=400, detail="O projeto nao tem slides para receber o fundo.")

    bg_url = req.backgroundImage.strip()
    bg_source = (req.backgroundImageSource or "brand_library").strip()
    for s in slides:
        s["backgroundImage"] = bg_url
        s["backgroundImageSource"] = bg_source

    from routes.deps import db
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {
            "course.slides": slides,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }},
    )
    return {"appliedCount": len(slides), "totalSlides": len(slides)}





@router.post("/projects/{project_id}/apply-design-template")
async def apply_design_template_to_project(project_id: str, data: dict, user: dict = Depends(require_auth)):
    """Apply a design template to all slides of an existing project (for manual editor)."""
    from datetime import datetime, timezone
    design_template_id = data.get("designTemplateId", "")
    if not design_template_id:
        raise HTTPException(400, "designTemplateId is required")

    project = await load_authorized_project(project_id, user)

    from services.ai_agent import get_design_template_by_id
    design_token = get_design_template_by_id(design_template_id)
    if not design_token:
        raise HTTPException(404, "Design template not found")
    if design_token.get('creationOnly'):
        raise HTTPException(422, 'Astryx está disponível na criação de novos cursos pelo Agente; não converte cursos existentes.')

    slides = project.get("course", {}).get("slides", [])
    updated = 0

    previous_design_template_id = project.get("designTemplateId") or ""
    previous_design_token = (
        get_design_template_by_id(previous_design_template_id)
        if previous_design_template_id else None
    )

    from routes.agent import _apply_design_token_to_slide
    for slide in slides:
        _apply_design_token_to_slide(
            slide,
            design_token,
            previous_design_token=previous_design_token,
        )
        updated += 1

    await db.projects.update_one(
        {"id": project_id},
        {"$set": {
            "course.slides": slides,
            "designTemplateId": design_template_id,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )

    return {"status": "ok", "updatedSlides": updated, "templateId": design_template_id, "templateName": design_token["name"]}
