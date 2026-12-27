"""Export routes (SCORM, HTML, Video) and asset serving"""
from fastapi import APIRouter, HTTPException, Request, BackgroundTasks, Depends
from fastapi.responses import FileResponse, Response
from typing import Optional
from pathlib import Path
from datetime import datetime, timezone, timedelta
import uuid
import os
import re
import io
import asyncio
import logging

from routes.deps import (
    db, now_utc, get_project_by_id, update_project,
    PROJECTS_DIR, STORAGE_DIR, EXPORTS_DIR, exports_bucket, jobs,
    create_job, update_job, get_job
)
from routes.auth import require_auth, has_any_role
from routes.projects_common import load_authorized_project
from models import Project

logger = logging.getLogger("server")

router = APIRouter(tags=["Export"])

@router.get('/editor-fonts.css')
async def editor_fonts_css():
    # Public, bundled OFL font assets only; no customer content or credentials.
    from services.timeline_effects import font_css
    return Response(font_css(),media_type='text/css',headers={'Cache-Control':'public, max-age=86400'})


def _start_export_task(coroutine):
    """Retain document jobs just like preview/video jobs, until completion."""
    task = asyncio.create_task(coroutine)
    _active_export_tasks.add(task)
    task.add_done_callback(_active_export_tasks.discard)
    return task


async def _export_snapshot(request, project_doc):
    """Per-file options must never require saving or mutating the course."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    if body is None:
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(422, 'As opções da exportação devem ser um objeto JSON.')
    snapshot = dict(project_doc)
    for name, field in (('singlePage','singlePageMode'),('enableVlibras','enableVlibras')):
        if name in body:
            if not isinstance(body[name], bool):
                raise HTTPException(422, f'{name} deve ser verdadeiro ou falso.')
            snapshot[field] = body[name]
    single_page = bool(snapshot.get('singlePageMode',False))
    if (snapshot.get('course',{}).get('metadata') or {}).get('guidedPath'):
        single_page = False
    return snapshot, single_page


async def _merge_company_brand_kit(project_doc: dict, export_kind: str = "export") -> dict:
    """Enrich an export snapshot with the company's current Brand Kit."""
    enriched = dict(project_doc or {})
    try:
        company_id = enriched.get("companyId")
        if not company_id:
            return enriched
        company = await db.companies.find_one(
            {"id": company_id},
            {"_id": 0, "brandKit": 1},
        )
        company_kit = (company or {}).get("brandKit") or {}
        project_kit = enriched.get("brandKit") or {}
        if not company_kit:
            return enriched
        merged = dict(company_kit)
        for key, value in project_kit.items():
            if value not in (None, ""):
                merged[key] = value
        enriched["brandKit"] = merged
        logger.info(
            "%s: loaded company player theme (canvas=%s, header=%s, navigation=%s)",
            export_kind,
            merged.get("playerCanvasColor"),
            merged.get("playerHeaderColor"),
            merged.get("playerNavigationColor"),
        )
    except Exception as exc:
        logger.warning("%s: could not load company brand kit (non-fatal): %s", export_kind, exc)
    return enriched


def _get_external_url(request: Request = None) -> str:
    """Return the public backend URL that exported courses must call.

    The browser ``Referer`` is deliberately ignored here: exports are started
    by the React static site, so using it would stamp the frontend hostname
    into ``tutorConfig.apiUrl``.  The Tutor then tries to POST to a static
    service and fails with ``TypeError: Failed to fetch``.
    """
    if request:
        # Proxies may return comma-separated forwarding chains.  The first
        # value is the original public host/protocol.
        fwd_host = (request.headers.get('x-forwarded-host') or '').split(',', 1)[0].strip()
        fwd_proto = (request.headers.get('x-forwarded-proto') or '').split(',', 1)[0].strip()
        if fwd_host:
            return f"{fwd_proto or 'https'}://{fwd_host}".rstrip('/')

        # Render preserves the backend Host header even when no
        # X-Forwarded-Host is present.  request.url therefore identifies the
        # API service, unlike Referer/Origin which identify the React site.
        request_host = (request.headers.get('host') or request.url.netloc or '').strip()
        if request_host:
            request_proto = fwd_proto or request.url.scheme or 'https'
            return f"{request_proto}://{request_host}".rstrip('/')

    # Explicit runtime values are the safest fallback for background jobs and
    # direct function calls without an HTTP request.
    for env_name in ('PUBLIC_BACKEND_URL', 'RENDER_EXTERNAL_URL', 'BASE_URL', 'REACT_APP_BACKEND_URL'):
        value = (os.environ.get(env_name) or '').strip().rstrip('/')
        if value:
            return value

    # Local development fallback: backend .env BASE_URL.
    try:
        backend_env = Path(__file__).parent.parent / '.env'
        for line in backend_env.read_text().splitlines():
            if line.startswith('BASE_URL='):
                val = line.split('=', 1)[1].strip().strip('"').strip("'").rstrip('/')
                if val:
                    return val
    except Exception:
        pass

    # Legacy local-development fallback.
    try:
        frontend_env = Path(__file__).parent.parent.parent / 'frontend' / '.env'
        for line in frontend_env.read_text().splitlines():
            if line.startswith('REACT_APP_BACKEND_URL='):
                val = line.split('=', 1)[1].strip().strip('"').strip("'").rstrip('/')
                if val:
                    return val
    except Exception:
        pass

    return ''


def _cleanup_old_exports(exports_dir: str, max_age_hours: int = 24, max_total_bytes: int = 5 * 1024 * 1024 * 1024):
    """Cleanup exports by BOTH age (default 24h) and total size cap (default 5GB).
    Files restored on demand from GridFS so deletion is safe."""
    import time
    exports_path = Path(exports_dir)
    if not exports_path.exists():
        return
    cutoff = time.time() - max_age_hours * 3600

    # Collect all regular files (skip subdirs like scorm_test_pkg/)
    files = []
    for f in exports_path.iterdir():
        if f.is_file():
            try:
                files.append((f, f.stat()))
            except FileNotFoundError:
                continue

    # Pass 1: age-based cleanup
    removed = 0
    for f, st in files[:]:
        if st.st_mtime < cutoff:
            try:
                f.unlink()
                removed += 1
                files.remove((f, st))
            except Exception:
                pass

    # Pass 2: size-cap cleanup (oldest first)
    files.sort(key=lambda x: x[1].st_mtime)
    total = sum(st.st_size for _, st in files)
    while total > max_total_bytes and files:
        f, st = files.pop(0)
        try:
            f.unlink()
            removed += 1
            total -= st.st_size
        except Exception:
            pass

    if removed:
        logger.info(f"Cleaned up {removed} old export files from {exports_dir}")


async def save_export_to_gridfs(file_path: str, filename: str):
    from services.export_integrity import validate_export
    receipt=await asyncio.to_thread(validate_export,file_path)
    with open(file_path,"rb") as source:
        ident=await exports_bucket.upload_from_stream(filename,source,metadata={'integrity':receipt})
    # Never delete the previous complete version before the new upload succeeds.
    cursor=exports_bucket.find({'filename':filename,'_id':{'$ne':ident}})
    async for grid_file in cursor:await exports_bucket.delete(grid_file._id)
    logger.info('Saved validated export to GridFS: %s (%s bytes)',filename,receipt['bytes'])
    return receipt


async def cleanup_old_gridfs_exports(max_age_hours: int = 24):
    """Periodic cleanup of GridFS export entries older than max_age_hours.
    Without this, exports accumulate indefinitely and fill the data volume
    (we hit a No-space-left-on-device with 4.6 GB of stale exports).
    """
    from datetime import timedelta
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        old_files = await db['exports.files'].find(
            {'uploadDate': {'$lt': cutoff}},
            {'_id': 1}
        ).to_list(10000)
        if not old_files:
            return
        ids = [f['_id'] for f in old_files]
        chunk_res = await db['exports.chunks'].delete_many({'files_id': {'$in': ids}})
        file_res = await db['exports.files'].delete_many({'_id': {'$in': ids}})
        logger.info(
            f"GridFS cleanup: removed {file_res.deleted_count} export files "
            f"+ {chunk_res.deleted_count} chunks older than {max_age_hours}h"
        )
    except Exception as e:
        logger.warning(f"GridFS cleanup failed (non-fatal): {e}")


async def get_export_from_gridfs(filename: str, dest_path: str) -> bool:
    temporary=None;stream=None
    try:
        from services.export_integrity import validate_export,InvalidExport
        cursor = exports_bucket.find({"filename": filename}, limit=1).sort("uploadDate", -1)
        grid_file = await cursor.next()
        stream = await exports_bucket.open_download_stream(grid_file._id)
        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        temporary=Path(dest_path).with_name(Path(dest_path).name+'.restore-'+uuid.uuid4().hex+'.part')
        total=0
        with temporary.open('xb') as f:
            while chunk := await stream.read(64 * 1024):
                f.write(chunk)
                total += len(chunk)
        if total!=grid_file.length:raise InvalidExport('Recuperação do arquivo interrompida; tamanho divergente.')
        receipt=await asyncio.to_thread(validate_export,temporary,kind=Path(dest_path).suffix.lower())
        expected=(getattr(grid_file,'metadata',None) or {}).get('integrity') or {}
        if expected and (expected.get('bytes')!=receipt['bytes'] or expected.get('sha256')!=receipt['sha256']):raise InvalidExport('Checksum da exportação recuperada diverge do original.')
        os.replace(temporary,dest_path)
        logger.info(f"Restored validated export from GridFS: {filename} ({total} bytes)")
        return True
    except StopAsyncIteration:
        return False
    except Exception as e:
        logger.warning(f"GridFS retrieve failed: {e}")
        return False
    finally:
        if stream is not None:
            import inspect
            closed=stream.close()
            if inspect.isawaitable(closed):await closed
        if temporary is not None:temporary.unlink(missing_ok=True)


# SCORM Export


@router.post("/course/{project_id}/export-scorm")
async def export_scorm(
    project_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_auth),
):
    """Export project as SCORM 1.2 package — ASYNC JOB pattern.

    Returns `{jobId}` IMMEDIATELY (~100ms). The heavy ZIP/base64 work is
    scheduled as a background task and updates the job document in MongoDB.
    Frontend polls `GET /api/job/{jobId}` until `status='completed'`, then
    uses `result.downloadUrl`.

    This async pattern prevents K8s gateway timeouts (~100s) and frees the
    single-worker uvicorn process to keep serving health checks while the
    export runs in another asyncio task.

    Body (optional JSON):
      {"singlePage": true|false}  # overrides project.singlePageMode
    """
    project_doc = await load_authorized_project(project_id, user)

    project_doc, use_single_page = await _export_snapshot(request, project_doc)

    # Capture URL from the request synchronously — it cannot be derived from a
    # background task because `request` is not valid outside the request scope.
    external_url = _get_external_url(request)

    # Create job in DB so the frontend can start polling immediately.
    job_id = str(uuid.uuid4())
    job_data = {
        'id': job_id,
        'type': 'scorm_export',
        'status': 'processing',
        'progress': 0,
        'message': 'Iniciando geracao do pacote SCORM...',
        'result': None,
        'projectId': project_id,
        'companyId': project_doc.get('companyId'),
        'userId': user.get('user_id'),
    }
    jobs[job_id] = job_data
    await create_job(job_id, job_data)

    # Schedule the heavy work to run in the background. We use create_task so
    # the response returns immediately (BackgroundTasks runs AFTER the
    # response in FastAPI but its execution still ties up the worker; using
    # create_task is asyncio-native and runs concurrently with the response
    # being sent).
    _start_export_task(
        _run_scorm_export_job(
            job_id=job_id,
            project_id=project_id,
            project_doc=project_doc,
            use_single_page=use_single_page,
            external_url=external_url,
        )
    )

    return {
        "jobId": job_id,
        "statusUrl": f"/api/job/{job_id}",
        "mode": "single_page" if use_single_page else "traditional",
    }


async def _run_scorm_export_job(
    job_id: str,
    project_id: str,
    project_doc: dict,
    use_single_page: bool,
    external_url: str,
):
    """Heavy SCORM export work — runs as an asyncio task so the original
    POST returns in ~100ms. Updates the job document throughout."""
    try:
        from services.heygem import prepare_for_export
        await prepare_for_export(project_doc,db,str(PROJECTS_DIR / project_id / 'assets'))
        export_warnings: list[dict] = []
        # Collect all question IDs from quiz elements
        question_ids = set()
        for slide in (project_doc.get("course") or {}).get("slides", []) or []:
            for element in slide.get("elements", []) or []:
                if element.get("type") == "quiz":
                    qc = element.get("quizConfig") or {}
                    if isinstance(qc, dict):
                        question_ids.update(qc.get("questionIds", []) or [])

        # Load questions from database if there are quiz elements
        questions = []
        if question_ids:
            question_docs = await db.questions.find(
                {"id": {"$in": list(question_ids)}},
                {"_id": 0}
            ).to_list(500)
            questions = question_docs
            logger.info(f"Loaded {len(questions)} questions for SCORM export")

        await update_job(job_id, {"progress": 10, "message": "Carregando configuracoes..."})

        # ── Merge company brand kit onto project_doc so the loader/branding
        # resolvers can read `project_doc.brandKit` directly. Project-level
        # `brandKit` fields take precedence FIELD-BY-FIELD over the company
        # defaults — so a project that has its own `primaryColor` but no
        # `loaderTitle` still inherits the company's loader settings.
        project_doc = await _merge_company_brand_kit(project_doc, "SCORM export")


        # Load tutor settings
        tutor_settings = None
        try:
            settings_doc = await db.settings.find_one({"key": "tutor"}, {"_id": 0})
            if settings_doc and settings_doc.get("enabled"):
                tutor_settings = {
                    'enabled': True,
                    'apiUrl': external_url or settings_doc.get('apiUrl', '').strip(),
                    'tutorName': settings_doc.get('tutorName', 'Tutor IA'),
                    'avatarUrl': settings_doc.get('avatarUrl', '') or '',
                    'messageLimit': settings_doc.get('messageLimit', 50),
                    'suggestedQuestions': settings_doc.get('suggestedQuestions', []),
                    'courseTopic': (project_doc.get("course") or {}).get("metadata", {}).get("title")
                                    or project_doc.get("name", ""),
                    # CRITICAL: stamp projectId + companyId into the widget
                    # config so feedback POSTs from the exported course are
                    # attributable. Without these, /api/admin/tutor-dashboard
                    # cannot join the feedback rows back to a specific course
                    # and the admin dashboard appears empty even though
                    # students are clicking 👍/👎. (Bug 2026-06-29.)
                    'projectId': project_id,
                    'companyId': project_doc.get('companyId', '') or '',
                }
        except Exception as e:
            logger.warning(f"Tutor settings load failed (non-fatal): {e}")
        if tutor_settings:
            from services.player_theme import resolve_tutor_theme
            tutor_settings['theme'] = resolve_tutor_theme(project_doc)

        # Load gamification config
        gamification_settings = None
        try:
            gamification_doc = await db.projects.find_one({"id": project_id}, {"_id": 0, "gamification": 1})
            if gamification_doc and gamification_doc.get("gamification"):
                gamification_settings = gamification_doc["gamification"]
            else:
                from models import DEFAULT_BADGES, DEFAULT_QUIZ_FEEDBACK, DEFAULT_SCENARIO_FEEDBACK
                gamification_settings = {
                    "enabled": True,
                    "showBadgesAfterQuiz": True,
                    "showBadgesAfterScenario": True,
                    "showFinalSummary": True,
                    "badges": [b.model_dump() for b in DEFAULT_BADGES],
                    "quizFeedbackRanges": [f.model_dump() for f in DEFAULT_QUIZ_FEEDBACK],
                    "scenarioFeedbackRanges": [f.model_dump() for f in DEFAULT_SCENARIO_FEEDBACK],
                    "completionFeedback": {
                        "id": "completion_default",
                        "minScore": 0,
                        "maxScore": 100,
                        "title": "Curso Concluído!",
                        "message": "Parabéns por completar o curso!",
                        "emoji": "🎓"
                    }
                }
        except Exception as e:
            logger.warning(f"Gamification settings load failed (non-fatal): {e}")

        await update_job(job_id, {"progress": 25, "message": "Gerando pacote SCORM..."})

        # Generate package — runs in a thread pool to avoid blocking the event loop
        # Render disks are ephemeral and Whiteboards can exceed MongoDB's
        # single-document limit. Restore every referenced file from GridFS
        # before entering either exporter.
        from services.whiteboard_store import prepare_whiteboards_for_export

        whiteboard_status = await prepare_whiteboards_for_export(
            project_doc, db, STORAGE_DIR
        )
        restored_whiteboards = whiteboard_status["restored"]
        if restored_whiteboards:
            logger.info(
                "Restored %d Whiteboard asset(s) for SCORM export",
                len(restored_whiteboards),
            )
        if whiteboard_status["missing"]:
            export_warnings.append({
                "code": "missing_whiteboards_omitted",
                "message": (
                    "O SCORM foi exportado, mas Whiteboards antigos e "
                    "irrecuperáveis foram omitidos. Gere-os novamente no Editor."
                ),
                "files": whiteboard_status["missing"],
            })
            logger.warning(
                "SCORM export omitted %d unavailable Whiteboard(s): %s",
                len(whiteboard_status["missing"]),
                ", ".join(whiteboard_status["missing"]),
            )

        if use_single_page:
            from services.scorm_single_page_exporter import export_single_page_scorm_package
            from services.company_asset_export import prepare_company_assets_for_export
            # Pre-extract brand-kit images so the offline SCORM zip carries them.
            try:
                _proj_assets_dir = str(PROJECTS_DIR / project_id / "assets")
                Path(_proj_assets_dir).mkdir(parents=True, exist_ok=True)
                await prepare_company_assets_for_export(project_doc, db, _proj_assets_dir)
            except Exception as exc:
                logger.warning(f"company assets pre-extract for SCORM failed (non-fatal): {exc}")
            zip_path = await asyncio.to_thread(
                export_single_page_scorm_package,
                project_doc,
                str(PROJECTS_DIR),
                str(EXPORTS_DIR),
                questions=questions,
                tutor_config=tutor_settings,
                backend_url=external_url,
                gamification_config=gamification_settings,
            )
        else:
            project = Project(**project_doc)
            from services.scorm_exporter import export_scorm_package
            from services.company_asset_export import prepare_company_assets_for_export
            # Pre-extract brand-kit images so the traditional SCORM exporter
            # can copy them into the package's assets/_companies/ folder.
            try:
                _proj_assets_dir = str(PROJECTS_DIR / project_id / "assets")
                Path(_proj_assets_dir).mkdir(parents=True, exist_ok=True)
                await prepare_company_assets_for_export(project_doc, db, _proj_assets_dir)
            except Exception as exc:
                logger.warning(f"company assets pre-extract for traditional SCORM failed (non-fatal): {exc}")
            loop = asyncio.get_running_loop()

            def report_scorm_stage(progress, message):
                # Only a few stage changes, not one database write per image.
                # Keep those writes ordered before the final result is stored.
                future = asyncio.run_coroutine_threadsafe(
                    update_job(job_id, {"progress": progress, "message": message}), loop)
                try:
                    future.result(timeout=3)
                except Exception:
                    future.cancel()
                    raise

            zip_path = await asyncio.to_thread(
                export_scorm_package,
                project,
                str(PROJECTS_DIR),
                str(EXPORTS_DIR),
                questions=questions,
                tutor_config=tutor_settings,
                backend_url=external_url,
                gamification_config=gamification_settings,
                on_progress=report_scorm_stage,
            )

        await update_job(job_id, {"progress": 80, "message": "Limpando exports antigos..."})

        # Clean up old exports
        try:
            await asyncio.to_thread(_cleanup_old_exports, str(EXPORTS_DIR))
        except Exception as cleanup_err:
            logger.warning(f"Export cleanup failed (non-fatal): {cleanup_err}")

        export_filename = Path(zip_path).name

        await update_job(job_id, {"progress": 90, "message": "Persistindo no GridFS..."})

        from services.export_integrity import validate_export
        validation=await asyncio.to_thread(validate_export,zip_path,expected_slides=len(project_doc['course']['slides']))
        # Persist to GridFS — must complete BEFORE the user clicks the download
        # link or they'd hit a 404 since the file might have been swept by the
        # cleanup. With the async-job pattern, we have time to do this here.
        await save_export_to_gridfs(zip_path,export_filename)

        # Schedule old GridFS cleanup as fire-and-forget
        asyncio.create_task(cleanup_old_gridfs_exports(24))

        # Mark job complete
        result = {
            'downloadUrl': f"/api/exports/{export_filename}",
            'filename': export_filename,
            'mode': 'single_page' if use_single_page else 'traditional',
            'warnings': export_warnings,
            'validation': validation,
        }
        jobs[job_id]['status'] = 'completed'
        jobs[job_id]['progress'] = 100
        completion_message = (
            'Pacote SCORM pronto com avisos'
            if export_warnings else
            'Pacote SCORM pronto'
        )
        jobs[job_id]['message'] = completion_message
        jobs[job_id]['result'] = result
        await update_job(job_id, {
            'status': 'completed',
            'progress': 100,
            'message': completion_message,
            'result': result,
        })

        # Log export for metrics
        try:
            await db.export_logs.insert_one({
                "projectId": project_id,
                "type": "scorm_singlepage" if use_single_page else "scorm",
                "filename": export_filename,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            })
        except Exception:
            pass

    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        logger.error(f"SCORM export job {job_id} failed: {e}")
        logger.error(f"SCORM export traceback: {error_details}")
        try:
            jobs[job_id]['status'] = 'failed'
            jobs[job_id]['message'] = str(e)[:500]
        except Exception:
            pass
        await update_job(job_id, {
            'status': 'failed',
            'message': str(e)[:500],
        })


# =============================================================================
# BATCH SCORM EXPORT (Admin only)
# =============================================================================

@router.post("/admin/batch-export-scorm")
async def batch_export_scorm(request: Request, user: dict = Depends(require_auth)):
    """Kick off a batch SCORM export across multiple projects.

    RBAC:
      • super_admin  → may export ANY projectIds in the payload.
      • company_admin → only projectIds where project.companyId matches the
        caller's company; foreign IDs are silently dropped so a malicious
        admin can't discover projects from other companies.
      • other roles → 403.

    Payload:  {"projectIds": ["id1", "id2", ...]}

    Response:
        {
          "batchId": "<uuid>",
          "total": <n>,
          "denied": [<projectId>, ...],  # ids the caller can't export
          "jobs":  [ {"projectId": "...", "jobId": "...", "name": "..."}, ... ]
        }

    Design decisions:
      • Each project becomes an independent SCORM job that reuses the SAME
        `_run_scorm_export_job` code path used by the single-project endpoint.
        Frontend polls each `/api/job/{jobId}` — no new polling infrastructure.
      • Jobs run SEQUENTIALLY inside a single supervisor task (not in
        parallel) to avoid Out-Of-Memory crashes in production. The whiteboard
        renderer + base64 asset embedding can each spike >500MB per project.
        Running 10 in parallel would OOM the pod (recurring P1 bug from the
        handoff).
      • Failure isolation: if one project fails, the rest continue.
    """
    role = user.get("role")
    if role not in ("super_admin", "company_admin"):
        raise HTTPException(status_code=403, detail="Somente admins podem exportar em lote")

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Corpo JSON inválido")

    project_ids = body.get("projectIds") or []
    if not isinstance(project_ids, list) or not project_ids:
        raise HTTPException(status_code=400, detail="projectIds deve ser uma lista não-vazia")
    # Cap batch size to avoid a super_admin accidentally triggering 500+
    # exports at once.
    if len(project_ids) > 100:
        raise HTTPException(status_code=400, detail="Máximo 100 cursos por lote")

    external_url = _get_external_url(request)

    # Fetch project docs in one shot; drop ones the caller isn't allowed to
    # export. Silent denial (vs 403) prevents ID enumeration attacks.
    project_docs = await db.projects.find(
        {"id": {"$in": project_ids}}, {"_id": 0}
    ).to_list(length=len(project_ids))
    project_map = {p["id"]: p for p in project_docs if p.get("id")}

    caller_company = user.get("companyId")
    is_super = role == "super_admin"
    allowed_docs: list[dict] = []
    denied: list[str] = []
    for pid in project_ids:
        doc = project_map.get(pid)
        if not doc:
            denied.append(pid)
            continue
        if not is_super:
            # company_admin — must match company. Legacy projects without
            # companyId are only visible to super_admin per existing rules.
            if not caller_company or doc.get("companyId") != caller_company:
                denied.append(pid)
                continue
        allowed_docs.append(doc)

    if not allowed_docs:
        raise HTTPException(status_code=403, detail="Nenhum curso autorizado para exportação")

    # Create one child SCORM job per allowed project, upfront, so the client
    # can start rendering the progress table immediately.
    batch_id = str(uuid.uuid4())
    child_jobs: list[dict] = []
    for doc in allowed_docs:
        job_id = str(uuid.uuid4())
        job_data = {
            "id": job_id,
            "type": "scorm_export",
            "status": "queued",
            "progress": 0,
            "message": "Aguardando na fila do lote...",
            "result": None,
            "batchId": batch_id,
            "projectId": doc["id"],
            "companyId": doc.get("companyId"),
            "userId": user.get("user_id"),
        }
        jobs[job_id] = job_data
        await create_job(job_id, job_data)
        child_jobs.append({
            "projectId": doc["id"],
            "jobId": job_id,
            "name": doc.get("name", "Curso"),
        })

    # Kick off the supervisor task that runs the jobs sequentially.
    asyncio.create_task(_run_batch_scorm(batch_id, child_jobs, allowed_docs, external_url))

    return {
        "batchId": batch_id,
        "total": len(child_jobs),
        "denied": denied,
        "jobs": child_jobs,
    }


async def _run_batch_scorm(
    batch_id: str,
    child_jobs: list[dict],
    project_docs: list[dict],
    external_url: str,
) -> None:
    """Sequentially execute each SCORM export job in the batch.

    Runs `_run_scorm_export_job` one at a time to keep memory pressure low.
    Any exception in a single project's export is contained so the rest of
    the batch still runs.
    """
    logger.info(f"[batch-scorm {batch_id}] starting {len(child_jobs)} exports")
    doc_by_id = {p["id"]: p for p in project_docs}
    for idx, entry in enumerate(child_jobs):
        job_id = entry["jobId"]
        pid = entry["projectId"]
        doc = doc_by_id.get(pid)
        if not doc:
            await update_job(job_id, {"status": "failed", "message": "Projeto não encontrado"})
            continue
        try:
            await update_job(job_id, {
                "status": "processing",
                "message": f"Exportando ({idx + 1}/{len(child_jobs)})...",
            })
            use_single_page = bool(doc.get("singlePageMode", False)) and not bool((doc.get('course',{}).get('metadata') or {}).get('guidedPath'))
            await _run_scorm_export_job(
                job_id=job_id,
                project_id=pid,
                project_doc=doc,
                use_single_page=use_single_page,
                external_url=external_url,
            )
        except Exception as exc:  # noqa: BLE001
            logger.error(f"[batch-scorm {batch_id}] job {job_id} raised: {exc}")
            try:
                await update_job(job_id, {"status": "failed", "message": str(exc)[:500]})
            except Exception:
                pass
    logger.info(f"[batch-scorm {batch_id}] finished")



# HTML Standalone Export

@router.post("/course/{project_id}/export-html")
async def export_html(
    project_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_auth),
):
    """Export project as standalone HTML — ASYNC JOB pattern.

    Returns `{jobId}` IMMEDIATELY. Heavy HTML/asset embedding work runs in a
    background task. Frontend polls `GET /api/job/{jobId}` until completed.

    Body (optional JSON):
      {"singlePage": true|false}
    """
    project_doc = await load_authorized_project(project_id, user)

    project_doc, use_single_page = await _export_snapshot(request, project_doc)

    external_url = _get_external_url(request)
    from services.html_export_recovery import source_revision, attempt_fields
    raw = await db.projects.find_one({'id':project_id},{'_id':0,'course':1,'updatedAt':1})
    if not raw or raw.get('updatedAt') != project_doc.get('updatedAt'):
        raise HTTPException(409, 'O curso mudou ao iniciar a exportação. Abra novamente para exportar a versão salva.')

    job_id = str(uuid.uuid4())
    job_data = {
        'id': job_id,
        'type': 'html_export',
        'status': 'processing',
        'progress': 0,
        'message': 'Iniciando geracao do HTML...',
        'result': None,
        'projectId': project_id,
        'companyId': project_doc.get('companyId'),
        'userId': user.get('user_id'),
        'createdAt': now_utc().isoformat(),
        'sourceRevision': source_revision(raw),
        'exportOptions': {'singlePage':use_single_page,'enableVlibras':project_doc.get('enableVlibras',True)},
        **attempt_fields(),
    }
    jobs[job_id] = job_data
    await create_job(job_id, job_data)

    _launch_html_export(job_id, project_id, project_doc, use_single_page, external_url, job_data['htmlAttempt'])

    return {
        "jobId": job_id,
        "statusUrl": f"/api/job/{job_id}",
        "mode": "single_page" if use_single_page else "traditional",
    }


async def _html_notify(job_id, attempt, updates):
    from services.html_export_recovery import now, LEASE_SECONDS
    updates={**updates,'heartbeatAt':now(),
             'leaseUntil':(datetime.now(timezone.utc)+timedelta(seconds=LEASE_SECONDS)).isoformat()}
    result=await db.jobs.update_one({'id':job_id,'htmlAttempt':attempt},{'$set':updates})
    if not result.matched_count: raise RuntimeError('A tarefa HTML foi substituída por uma recuperação mais recente.')
    if job_id in jobs:jobs[job_id].update(updates)


def _launch_html_export(job_id, project_id, project_doc, single_page, external_url, attempt):
    from services.html_export_recovery import ACTIVE
    async def runner():
        async def heartbeat():
            while True:
                await asyncio.sleep(10)
                await _html_notify(job_id,attempt,{})
        pulse=asyncio.create_task(heartbeat())
        try:
            await asyncio.wait_for(_run_html_export_job(job_id,project_id,project_doc,single_page,external_url,attempt=attempt),timeout=900)
        except asyncio.TimeoutError:
            await _html_notify(job_id,attempt,{'status':'failed','message':'A exportação excedeu 15 minutos. As mídias e o curso estão preservados; use Recuperar HTML.'})
        except asyncio.CancelledError:
            await _html_notify(job_id,attempt,{'status':'interrupted','message':'O servidor interrompeu a exportação. Use Recuperar HTML para reutilizar as mídias salvas.'})
            raise
        finally:
            pulse.cancel()
            try: await pulse
            except (asyncio.CancelledError,RuntimeError):pass
            ACTIVE.pop(job_id,None)
    task=_start_export_task(runner());ACTIVE[job_id]=task


async def _html_project_access(project_id,user):
    from routes.projects_common import can_access_project
    project=await db.projects.find_one({'id':project_id},{'_id':0,'id':1,'companyId':1})
    if not project or not can_access_project(user,project):raise HTTPException(404,'Projeto não encontrado.')
    return project


async def _owned_html_job(project_id, job_id, user, full=True):
    project=await load_authorized_project(project_id,user) if full else await _html_project_access(project_id,user)
    job=await db.jobs.find_one({'id':job_id,'projectId':project_id,'type':'html_export'},{'_id':0})
    if not job or (job.get('userId') != (user.get('user_id') or user.get('id')) and not has_any_role(user,'super_admin','company_admin')):
        raise HTTPException(404,'Exportação HTML não encontrada.')
    return project,job


@router.get('/course/{project_id}/export-html/jobs/latest')
async def latest_html_export(project_id: str, user=Depends(require_auth)):
    await _html_project_access(project_id,user)
    query={'projectId':project_id,'type':'html_export'}
    if not has_any_role(user,'super_admin','company_admin'):query['userId']=user.get('user_id') or user.get('id')
    job=await db.jobs.find_one(query,{'_id':0},sort=[('_id',-1)])
    from services.html_export_recovery import public_status
    return public_status(job) if job else None


@router.get('/course/{project_id}/export-html/jobs/{job_id}')
async def html_export_status(project_id: str, job_id: str, user=Depends(require_auth)):
    _,job=await _owned_html_job(project_id,job_id,user,full=False)
    from services.html_export_recovery import public_status
    return public_status(job)


@router.post('/course/{project_id}/export-html/jobs/{job_id}/recover')
async def recover_html_export(project_id: str, job_id: str, request: Request, user=Depends(require_auth)):
    project,job=await _owned_html_job(project_id,job_id,user)
    body=await request.json()
    if not isinstance(body,dict) or body.get('confirm') is not True:
        raise HTTPException(422,'Confirme a recuperação do HTML; nenhuma mídia será gerada.')
    from services.html_export_recovery import public_status, source_revision, attempt_fields
    state=public_status(job)
    if job.get('status')=='completed':return state
    if not state['recoverable']:return state
    raw=await db.projects.find_one({'id':project_id},{'_id':0,'course':1,'updatedAt':1})
    if not raw or raw.get('updatedAt') != project.get('updatedAt'):
        raise HTTPException(409,'O curso mudou durante a recuperação. Consulte novamente; nada foi alterado.')
    if job.get('sourceRevision') and source_revision(raw)!=job['sourceRevision']:
        raise HTTPException(409,'O curso foi editado após esta tarefa. Inicie uma nova exportação da versão salva; nada foi alterado.')
    if not job.get('sourceRevision') and body.get('useCurrentSavedVersion') is not True:
        raise HTTPException(422,'Esta tarefa antiga exige confirmar o uso da versão salva atual.')
    options=job.get('exportOptions') or {'singlePage':False,'enableVlibras':False}
    project={**project,'enableVlibras':options['enableVlibras'],'singlePageMode':options['singlePage']}
    fields={**attempt_fields(),'status':'processing','progress':0,'message':'Recuperando HTML com as mídias salvas...',
            'sourceRevision':source_revision(raw),'exportOptions':options,'result':None}
    guard={'id':job_id,'status':job['status'],'htmlAttempt':job.get('htmlAttempt',{'$exists':False}),
           'leaseUntil':job.get('leaseUntil',{'$exists':False})}
    result=await db.jobs.update_one(guard,{'$set':fields})
    if not result.matched_count:
        return public_status(await db.jobs.find_one({'id':job_id},{'_id':0}))
    jobs[job_id]={**job,**fields}
    _launch_html_export(job_id,project_id,project,options['singlePage'],_get_external_url(request),fields['htmlAttempt'])
    return public_status(jobs[job_id])


async def _run_html_export_job(
    job_id: str,
    project_id: str,
    project_doc: dict,
    use_single_page: bool,
    external_url: str,
    preview_mode: bool = False,
    attempt: str = None,
):
    """Heavy HTML standalone export work — runs as an asyncio task."""
    from services.html_export_recovery import REPORT
    async def notify(updates):
        if attempt:await _html_notify(job_id,attempt,updates)
        else:await update_job(job_id,updates)
    report_token=REPORT.set(notify)
    try:
        logger.info('HTML export job %s started: single_page=%s, vlibras=%s',job_id,use_single_page,project_doc.get('enableVlibras',True))
        if preview_mode:
            from services.singlepage_preview_assets import prepare_preview_assets
            project_doc=await asyncio.to_thread(prepare_preview_assets,project_doc,str(PROJECTS_DIR/project_id/'assets'),external_url)
        from services.heygem import prepare_for_export
        await prepare_for_export(project_doc,db,str(PROJECTS_DIR / project_id / 'assets'))
        export_warnings: list[dict] = []
        # Resolve the same current company identity used by SCORM before the
        # Tutor theme and standalone player CSS are generated.
        project_doc = await _merge_company_brand_kit(project_doc, "HTML export")
        from services.html_exporter import generate_standalone_html
        assets_dir = str(PROJECTS_DIR / project_id / "assets")
        base_url = external_url

        question_ids = set()
        course_data = project_doc.get('course', {})
        for slide in course_data.get('slides', []):
            for element in slide.get('elements', []):
                if element.get('type') == 'quiz' and element.get('quizConfig'):
                    quiz_config = element.get('quizConfig')
                    if quiz_config and isinstance(quiz_config, dict):
                        question_ids.update(quiz_config.get('questionIds', []))

        questions = []
        if question_ids:
            question_docs = await db.questions.find(
                {"id": {"$in": list(question_ids)}},
                {"_id": 0}
            ).to_list(500)
            questions = question_docs
            logger.info(f"Loaded {len(questions)} questions for HTML export")

        await notify({"progress": 15, "message": "Carregando configuracoes..."})

        # Load tutor settings (same logic as before, but extracted)
        tutor_settings = None
        try:
            settings_doc = await db.settings.find_one({"key": "tutor"}, {"_id": 0})
            if settings_doc and settings_doc.get("enabled"):
                course_context_parts = []
                for slide in course_data.get('slides', []):
                    slide_title = slide.get('title', '')
                    elements_text = []
                    for el in slide.get('elements', []):
                        if el.get('type') == 'text' and el.get('content'):
                            elements_text.append(el['content'])
                        elif el.get('type') == 'html' and el.get('htmlContent'):
                            import re as re_mod
                            clean = re_mod.sub(r'<[^>]+>', '', el['htmlContent'])
                            if clean.strip():
                                elements_text.append(clean.strip())
                    notes = slide.get('notes', '')
                    libras = slide.get('librasScript', '')
                    parts = [f"Slide: {slide_title}"] if slide_title else []
                    if elements_text:
                        parts.append("Conteudo: " + " | ".join(elements_text))
                    if notes:
                        parts.append(f"Notas: {notes}")
                    if libras:
                        parts.append(f"Narracao: {libras}")
                    if parts:
                        course_context_parts.append("\n".join(parts))

                tutor_settings = {
                    'enabled': True,
                    'apiUrl': base_url,
                    'tutorName': settings_doc.get('tutorName', 'Tutor IA'),
                    'avatarUrl': settings_doc.get('avatarUrl', '') or '',
                    'messageLimit': settings_doc.get('messageLimit', 50),
                    'suggestedQuestions': settings_doc.get('suggestedQuestions', []),
                    'courseTopic': course_data.get('metadata', {}).get('title', '') or project_doc.get('name', ''),
                    'courseContext': "\n---\n".join(course_context_parts)[:8000],
                    # Attribution fields — see comment in the other tutor_settings
                    # block above. Without these, feedback POSTs end up
                    # orphaned (projectId="") in tutor_feedback and the admin
                    # dashboard can't surface them.
                    'projectId': project_id,
                    'companyId': project_doc.get('companyId', '') or '',
                }
                from services.player_theme import resolve_tutor_theme
                tutor_settings['theme'] = resolve_tutor_theme(project_doc)

                # Per-slide contexts
                per_slide_contexts = []
                for slide in course_data.get('slides', []):
                    elements_text = []
                    for el in slide.get('elements', []):
                        raw = el.get('content') or el.get('htmlContent') or el.get('text') or ''
                        if raw:
                            clean = re.sub(r'<[^>]+>', ' ', raw).strip()
                            clean = re.sub(r'\s+', ' ', clean)
                            if clean:
                                elements_text.append(clean[:500])
                        btn_text = el.get('buttonText')
                        if btn_text:
                            elements_text.append(btn_text)
                    notes = slide.get('notes', '')
                    libras = slide.get('librasScript', '')
                    if notes:
                        elements_text.append(f"Notas: {notes}")
                    if libras:
                        elements_text.append(f"Narracao: {libras}")
                    per_slide_contexts.append(" | ".join(elements_text) if elements_text else '')
                tutor_settings['slideContexts'] = per_slide_contexts
        except Exception as e:
            logger.warning(f"Tutor settings load for HTML export failed (non-fatal): {e}")

        if not use_single_page:
            from services.html_export_recovery import hydrate_assets
            project_doc=await hydrate_assets(project_doc,db,assets_dir)
        await notify({"progress": 35, "message": "Preparando slides e mídias..."})

        project_name = project_doc.get('name', 'course')
        safe_name = re.sub(r'[^\w\s-]', '', project_name).replace(' ', '_')
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        suffix = "_singlepage" if use_single_page else ""
        filename = f"{safe_name}{suffix}_{timestamp}_{job_id[:8]}{('_'+attempt[:8]) if attempt else ''}.html"
        html_path = EXPORTS_DIR / filename

        # Standalone HTML must also remain self-contained after a Render
        # restart, so materialize its Whiteboards before generating markup.
        from services.whiteboard_store import prepare_whiteboards_for_export

        whiteboard_status = await prepare_whiteboards_for_export(
            project_doc, db, STORAGE_DIR
        )
        restored_whiteboards = whiteboard_status["restored"]
        if restored_whiteboards:
            logger.info(
                "Restored %d Whiteboard asset(s) for HTML export",
                len(restored_whiteboards),
            )
        if whiteboard_status["missing"]:
            export_warnings.append({
                "code": "missing_whiteboards_omitted",
                "message": (
                    "O HTML foi exportado, mas Whiteboards antigos e "
                    "irrecuperáveis foram omitidos. Gere-os novamente no Editor."
                ),
                "files": whiteboard_status["missing"],
            })

        # Generate HTML — heavy work in thread pool
        if use_single_page:
            gamification_settings_html = None
            try:
                gam_doc = await db.projects.find_one({"id": project_id}, {"_id": 0, "gamification": 1})
                if gam_doc and gam_doc.get("gamification"):
                    gamification_settings_html = gam_doc["gamification"]
                else:
                    from models import DEFAULT_BADGES, DEFAULT_QUIZ_FEEDBACK, DEFAULT_SCENARIO_FEEDBACK
                    gamification_settings_html = {
                        "enabled": True,
                        "showBadgesAfterQuiz": True,
                        "showBadgesAfterScenario": True,
                        "showFinalSummary": True,
                        "badges": [b.model_dump() for b in DEFAULT_BADGES],
                        "quizFeedbackRanges": [f.model_dump() for f in DEFAULT_QUIZ_FEEDBACK],
                        "scenarioFeedbackRanges": [f.model_dump() for f in DEFAULT_SCENARIO_FEEDBACK],
                        "completionFeedback": {
                            "id": "completion_default",
                            "minScore": 0,
                            "maxScore": 100,
                            "title": "Curso Concluído!",
                            "message": "Parabéns por completar o curso!",
                            "emoji": "🎓",
                        },
                    }
            except Exception as e:
                logger.warning(f"Gamification load for HTML single-page failed (non-fatal): {e}")

            from services.single_page_exporter import generate_single_page_html
            from services.company_asset_export import prepare_company_assets_for_export

            # Materialize brand-kit images (logos, watermarks, backgrounds)
            # to disk under assets_dir/_companies/ so the exporter can inline
            # them as data URIs. Without this, /api/companies/.../assets/.../file
            # URLs stay live and break offline rendering.
            try:
                _written = await prepare_company_assets_for_export(project_doc, db, assets_dir)
                if _written:
                    logger.info(f"Pre-extracted {_written} company assets for HTML export")
            except Exception as exc:
                logger.warning(f"prepare_company_assets_for_export failed (non-fatal): {exc}")

            await asyncio.to_thread(
                generate_single_page_html,
                project_doc,
                assets_dir,
                base_url,
                questions=questions,
                tutor_config=tutor_settings,
                gamification_config=gamification_settings_html,
                preview_mode=preview_mode,
                output_path=str(html_path),
            )
        else:
            await generate_standalone_html(
                project_doc,
                assets_dir,
                base_url,
                questions=questions,
                backend_url=base_url,
                tutor_config=tutor_settings,
                output_path=str(html_path),
            )

        await notify({"progress": 80, "message": "Salvando arquivo..."})


        from services.export_integrity import validate_export
        await notify({'progress':85,'message':'Validando integridade do HTML e dos dados do curso...'})
        validation=await asyncio.to_thread(validate_export,html_path,expected_slides=len(project_doc['course']['slides']))
        await notify({"progress": 90, "message": "Persistindo arquivo validado..."})
        await save_export_to_gridfs(str(html_path),filename)

        asyncio.create_task(cleanup_old_gridfs_exports(24))

        result = {
            'downloadUrl': f"/api/exports/{filename}",
            'filename': filename,
            'mode': 'single_page' if use_single_page else 'traditional',
            'warnings': export_warnings,
            'validation': validation,
        }
        completion_message = (
            'HTML pronto com avisos' if export_warnings else 'HTML pronto'
        )
        await notify({
            'status': 'completed',
            'progress': 100,
            'message': completion_message,
            'result': result,
        })

        try:
            await db.export_logs.insert_one({
                "projectId": project_id,
                "type": "html_singlepage" if use_single_page else "html",
                "filename": filename,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            })
        except Exception:
            pass

    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        logger.error(f"HTML export job {job_id} failed: {e}")
        logger.error(f"HTML export traceback: {error_details}")
        await notify({
            'status': 'failed',
            'message': str(e)[:500],
        })
    finally:
        REPORT.reset(report_token)


def _write_html_file(path: str, content: str):
    """Sync file write helper, runs inside asyncio.to_thread."""
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)


@router.get("/projects/{project_id}/preview-singlepage")
async def preview_singlepage(project_id: str, user: dict = Depends(require_auth)):
    """Live Preview of the Single Page export — returns the generated HTML
    inline (text/html) so the Editor can render it in an iframe via Blob URL.

    Why a dedicated endpoint instead of /export-html?
    - No file write to disk (preview is ephemeral, fast).
    - Forces singlePage=true (preview is always single-page mode).
    - Consistent auth via require_auth + load_authorized_project (the same
      helper used by the rest of the project routes — handles super_admin /
      cross-company / legacy companyId edge cases consistently).
    """
    from routes.projects_common import load_authorized_project
    project_doc = await load_authorized_project(project_id, user)
    proj_id = project_doc.get("id", project_id)
    assets_dir = str(PROJECTS_DIR / proj_id / "assets")
    from services.heygem import prepare_for_export
    await prepare_for_export(project_doc,db,assets_dir)
    base_url = os.environ.get("BASE_URL", "").rstrip("/")

    # Load questions, tutor config, gamification — same as export-html path
    course = project_doc.get("course", {})
    questions = []
    try:
        course_id_for_questions = course.get("id") or proj_id
        questions_cursor = db.questions.find({"courseId": course_id_for_questions}, {"_id": 0})
        questions = await questions_cursor.to_list(length=None)
    except Exception:
        pass

    tutor_settings = None
    try:
        tutor_doc = await db.tutor_settings.find_one({"projectId": proj_id}, {"_id": 0})
        if tutor_doc and tutor_doc.get("enabled"):
            tutor_settings = tutor_doc
            from services.player_theme import resolve_tutor_theme
            tutor_settings['theme'] = resolve_tutor_theme(project_doc)
    except Exception:
        pass

    gamification_settings_html = None
    try:
        gam = await db.gamification_settings.find_one({"projectId": proj_id}, {"_id": 0})
        if gam and gam.get("enabled"):
            gamification_settings_html = {
                "enabled": True,
                "modules": gam.get("modules", {}),
                "points": gam.get("points", {}),
                "badges": gam.get("badges", []),
                "streaks": gam.get("streaks", {}),
                "course": {
                    "id": proj_id,
                    "title": course.get("metadata", {}).get("title", "Curso"),
                    "emoji": "🎓",
                },
            }
    except Exception:
        pass

    try:
        from services.single_page_exporter import generate_single_page_html
        from services.company_asset_export import prepare_company_assets_for_export
        try:
            await prepare_company_assets_for_export(project_doc, db, assets_dir)
        except Exception as exc:
            logger.warning(f"company assets pre-extract for preview failed (non-fatal): {exc}")
        html_content = await asyncio.to_thread(generate_single_page_html,
            project_doc,
            assets_dir,
            base_url,
            questions=questions,
            tutor_config=tutor_settings,
            gamification_config=gamification_settings_html,
        )
    except Exception as e:
        logger.error(f"Single Page preview generation failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Preview generation failed: {e}")

    # Return raw HTML — frontend wraps it in a Blob URL for iframe srcdoc.
    return Response(
        content=html_content,
        media_type="text/html; charset=utf-8",
        headers={
            "Cache-Control": "no-store, max-age=0",
            "X-Frame-Options": "SAMEORIGIN",
        },
    )


@router.post('/projects/{project_id}/preview-singlepage')
async def start_singlepage_preview(project_id:str,request:Request,user:dict=Depends(require_auth)):
    """Same fully embedded HTML pipeline as export, without a long HTTP request.

    Only creates an expiring artifact/job. No course or question writes, and
    no generation of AI media. Normal job tenant checks protect status polling.
    """
    import copy
    project=copy.deepcopy(await load_authorized_project(project_id,user))
    if (project.get('course',{}).get('metadata') or {}).get('guidedPath'):
        raise HTTPException(400,'Percurso guiado usa o player de slides para preservar as etapas e regras de conclusão.')
    job_id=str(uuid.uuid4())
    job={'id':job_id,'type':'singlepage_preview','status':'processing','progress':0,
         'message':'Preparando prévia em página única...','result':None,'projectId':project_id,
         'companyId':project.get('companyId'),'userId':user.get('user_id')}
    jobs[job_id]=job
    await create_job(job_id,job)
    task=asyncio.create_task(_run_html_export_job(job_id,project_id,project,True,_get_external_url(request),preview_mode=True))
    _active_export_tasks.add(task);task.add_done_callback(_active_export_tasks.discard)
    return {'jobId':job_id,'statusUrl':f'/api/job/{job_id}','mode':'single_page'}


# Video Export - Client-Side Approach (generates slide images, frontend creates video)


@router.get("/course/{project_id}/slides-data")
async def get_slides_data(
    project_id: str,
    default_duration: float = 5.0,
    user: dict = Depends(require_auth),
):
    """Return raw slide data for client-side rendering with html2canvas.
    Much lighter than export-video-frames (no PIL image generation).
    The browser renders the slides itself, producing WYSIWYG output."""

    project_doc = await load_authorized_project(project_id, user)

    course = project_doc.get('course', {})
    slides = course.get('slides', [])
    if not slides:
        raise HTTPException(status_code=400, detail="No slides")

    proj_id = project_doc.get('id', '')
    result_slides = []

    for idx, slide in enumerate(slides):
        duration = slide.get('duration', default_duration) or default_duration

        # Resolve asset URLs for background image
        bg_image = slide.get('backgroundImage', '')
        if bg_image and not bg_image.startswith('http'):
            if bg_image.startswith('/api/'):
                pass  # Frontend will prepend apiUrl
            elif bg_image.startswith('assets/'):
                bg_image = f"/api/projects/{proj_id}/assets/{bg_image.replace('assets/', '')}"

        # Resolve element asset URLs
        elements = []
        for el in slide.get('elements', []):
            el_copy = dict(el)
            src = el_copy.get('src', '')
            if src and not src.startswith('http'):
                if src.startswith('/api/'):
                    pass
                elif src.startswith('assets/'):
                    el_copy['src'] = f"/api/projects/{proj_id}/assets/{src.replace('assets/', '')}"
            elements.append(el_copy)

        # Collect video elements for overlay. Keep both modern `src` and
        # provider/embed fields used by older HeyGen/Kling records.
        video_elements = []
        from services.video_export_geometry import video_slide_dimensions
        slide_w, slide_h = video_slide_dimensions(slide, course)
        for el in elements:
            if el.get('type') == 'video' and (el.get('src') or el.get('url') or el.get('videoUrl') or el.get('embedUrl')):
                video_src = el.get('src') or el.get('url') or el.get('videoUrl') or el.get('embedUrl')
                if video_src and not video_src.startswith('http') and not video_src.startswith('/api/'):
                    if video_src.startswith('assets/'):
                        video_src = f"/api/projects/{proj_id}/assets/{video_src.replace('assets/', '')}"
                video_elements.append({
                    'src': video_src,
                    'x': el.get('x', 0),
                    'y': el.get('y', 0),
                    'width': el.get('width', 200),
                    'height': el.get('height', 200),
                    **({'element': dict(el)} if (el.get('timelineMotion') or {}).get('version') == 1 else {}),
                })

        # Older whiteboard/Kling generations can attach the finished media to
        # the slide itself instead of creating an element. Preserve it in the
        # video export as a full-canvas layer.
        slide_video_src = slide.get('videoUrl')
        if slide_video_src and not any(item.get('src') == slide_video_src for item in video_elements):
            video_elements.append({
                'src': slide_video_src,
                'x': 0,
                'y': 0,
                'width': slide_w,
                'height': slide_h,
            })

        # Collect audio elements
        audio_items = []
        raw_audio_items = list(slide.get('audio', []) or [])
        # Narrations recorded/inserted by the editor may be stored as regular
        # audio elements rather than in slide.audio.
        raw_audio_items.extend(
            el for el in elements
            if el.get('type') == 'audio' and (el.get('src') or el.get('url'))
        )
        for aud in raw_audio_items:
            # Audio source can be in 'src' or 'url' field (legacy format)
            src = aud.get('src', '') or aud.get('url', '')
            if not src:
                continue
            if not src.startswith('http') and not src.startswith('/api/'):
                if src.startswith('assets/'):
                    src = f"/api/projects/{proj_id}/assets/{src.replace('assets/', '')}"
            audio_items.append({
                'src': src,
                'startTime': float(aud.get('startTime', 0)),
                'volume': float(aud.get('volume', 1.0)),
            })

        result_slides.append({
            'index': idx,
            'width': slide_w,
            'height': slide_h,
            'duration': max(2.0, float(duration)),
            'background': slide.get('background', '#FFFFFF'),
            'backgroundImage': bg_image,
            'backgroundImageOpacity': slide.get('backgroundImageOpacity', 1),
            'backgroundImageFit': slide.get('backgroundImageFit') or 'contain',
            'elements': elements,
            'videoElements': video_elements,
            'annotations': slide.get('annotations') or [],
            'audioElements': audio_items,
        })

    # Global audio
    global_audio = None
    ga = course.get('globalAudio', {})
    if ga and ga.get('src'):
        ga_src = ga['src']
        if not ga_src.startswith('http') and not ga_src.startswith('/api/'):
            if ga_src.startswith('assets/'):
                ga_src = f"/api/projects/{proj_id}/assets/{ga_src.replace('assets/', '')}"
        global_audio = {
            'src': ga_src,
            'volume': float(ga.get('volume', 0.5)),
            'loop': ga.get('loop', True),
        }

    return {
        'projectName': project_doc.get('name', 'course'),
        'slides': result_slides,
        'globalAudio': global_audio,
        'totalSlides': len(slides),
    }


@router.post("/course/{project_id}/export-video-frames")
async def export_video_frames(
    project_id: str,
    request: Request,
    user: dict = Depends(require_auth),
):
    """Return all slide images as base64 for client-side video generation.
    Also includes video element metadata (HeyGen, YouTube) for overlay.
    This avoids FFmpeg on the server — the browser creates the video using Canvas + MediaRecorder."""
    import base64

    project_doc = await load_authorized_project(project_id, user)

    body = await request.json()
    default_duration = float(body.get('default_duration', 5.0))

    course = project_doc.get('course', {})
    slides = course.get('slides', [])
    if not slides:
        raise HTTPException(status_code=400, detail="No slides to export")

    try:
        from services.video_exporter import create_slide_base_image
        from PIL import Image
        import tempfile

        canvas_w, canvas_h = 1280, 720
        frames = []

        for idx, slide in enumerate(slides):
            slide_w = slide.get('width', 1920)
            slide_h = slide.get('height', 1080)
            ratio = min(canvas_w / slide_w, canvas_h / slide_h)
            target_w = int(slide_w * ratio)
            target_h = int(slide_h * ratio)
            target_w = target_w if target_w % 2 == 0 else target_w + 1
            target_h = target_h if target_h % 2 == 0 else target_h + 1

            with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
                tmp_path = tmp.name

            await asyncio.to_thread(
                create_slide_base_image,
                slide, project_doc.get('id', ''), str(PROJECTS_DIR), str(STORAGE_DIR),
                tmp_path, target_w, target_h
            )

            # Pad if needed
            if target_w < canvas_w or target_h < canvas_h:
                img = Image.open(tmp_path)
                canvas = Image.new('RGB', (canvas_w, canvas_h), (0, 0, 0))
                canvas.paste(img, ((canvas_w - target_w) // 2, (canvas_h - target_h) // 2))
                canvas.save(tmp_path)
                img.close()
                canvas.close()

            # Read and encode as base64
            with open(tmp_path, 'rb') as f:
                img_data = base64.b64encode(f.read()).decode('utf-8')

            duration = slide.get('duration', default_duration) or default_duration

            # Collect video elements (HeyGen, YouTube, etc.) for overlay
            video_elements = []
            for el in slide.get('elements', []):
                if el.get('type') == 'video' and el.get('src'):
                    # Scale element coordinates to canvas size
                    ex = el.get('x', 0) * ratio
                    ey = el.get('y', 0) * ratio
                    ew = el.get('width', 200) * ratio
                    eh = el.get('height', 200) * ratio
                    # Center offset (same as image padding)
                    offset_x = (canvas_w - target_w) / 2
                    offset_y = (canvas_h - target_h) / 2
                    video_elements.append({
                        'src': el.get('src', ''),
                        'x': round(ex + offset_x),
                        'y': round(ey + offset_y),
                        'width': round(ew),
                        'height': round(eh),
                        'autoplay': el.get('autoplay', True),
                    })

            frame_data = {
                'index': idx,
                'dataUrl': f"data:image/png;base64,{img_data}",
                'duration': max(2.0, float(duration)),
            }
            if video_elements:
                frame_data['videoElements'] = video_elements

            # Include slide audio (ElevenLabs TTS, recordings, etc.)
            slide_audio = slide.get('audio', [])
            if slide_audio:
                audio_items = []
                for aud in slide_audio:
                    src = aud.get('src', '')
                    if not src:
                        continue
                    # Build full URL for the audio
                    if src.startswith('/api/'):
                        audio_url = src  # Frontend will prepend apiUrl
                    elif src.startswith('assets/'):
                        audio_url = f"/api/projects/{project_doc.get('id', '')}/assets/{src.replace('assets/', '')}"
                    elif src.startswith('http'):
                        audio_url = src
                    else:
                        audio_url = src
                    audio_items.append({
                        'src': audio_url,
                        'startTime': float(aud.get('startTime', 0)),
                        'volume': float(aud.get('volume', 1.0)),
                    })
                if audio_items:
                    frame_data['audioElements'] = audio_items

            # Include global audio if exists (background music)
            if idx == 0:
                global_audio = course.get('globalAudio', {})
                if global_audio and global_audio.get('src'):
                    ga_src = global_audio['src']
                    if ga_src.startswith('/api/'):
                        ga_url = ga_src
                    elif ga_src.startswith('assets/'):
                        ga_url = f"/api/projects/{project_doc.get('id', '')}/assets/{ga_src.replace('assets/', '')}"
                    else:
                        ga_url = ga_src
                    frame_data['globalAudio'] = {
                        'src': ga_url,
                        'volume': float(global_audio.get('volume', 0.5)),
                        'loop': global_audio.get('loop', True),
                    }

            frames.append(frame_data)

            # Cleanup temp file
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

        return {
            'projectName': project_doc.get('name', 'course'),
            'width': canvas_w,
            'height': canvas_h,
            'frames': frames,
            'totalSlides': len(slides),
        }
    except Exception as e:
        logger.error(f"Error generating video frames: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/proxy-video")
async def proxy_video(url: str):
    """Stream-proxy external video URLs (HeyGen, etc.) to bypass CORS restrictions.
    Uses true streaming — no buffering of full video in memory."""
    import httpx
    from starlette.responses import StreamingResponse
    from urllib.parse import urlparse

    if not url or not url.startswith('http'):
        raise HTTPException(status_code=400, detail="Invalid URL")

    # Only allow known video hosts
    allowed_hosts = {'heygen.ai', 'resource2.heygen.ai', 'files2.heygen.ai', 'youtube.com', 'vimeo.com'}
    parsed = urlparse(url)
    host = parsed.hostname or ''
    if not any(host == h or host.endswith('.' + h) for h in allowed_hosts):
        raise HTTPException(status_code=403, detail="Host not allowed")

    try:
        # Use a streaming request — data flows directly to client without buffering
        client = httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=120, write=10, pool=10), follow_redirects=True)
        req = client.build_request("GET", url)
        resp = await client.send(req, stream=True)

        if resp.status_code != 200:
            await resp.aclose()
            await client.aclose()
            raise HTTPException(status_code=resp.status_code, detail="Upstream error")

        content_type = resp.headers.get('content-type', 'video/mp4')
        content_length = resp.headers.get('content-length')

        response_headers = {
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "public, max-age=3600",
        }
        if content_length:
            response_headers["Content-Length"] = content_length

        async def stream_and_close():
            try:
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    yield chunk
            finally:
                await resp.aclose()
                await client.aclose()

        return StreamingResponse(
            stream_and_close(),
            media_type=content_type,
            headers=response_headers,
        )
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Video download timeout")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Video proxy error: {e}")
        raise HTTPException(status_code=500, detail=str(e))



# Legacy Video Export (FFmpeg-based, kept for environments where FFmpeg works)

@router.post("/course/{project_id}/export-video")
async def export_video_endpoint(
    project_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_auth),
):
    """Export project as video (MP4 or WebM).
    Returns jobId INSTANTLY (<100ms) — all heavy work runs in background.
    This prevents Cloudflare/Nginx proxy timeouts (502/504) in production."""

    body = await request.json()
    video_format = body.get('format', 'mp4')
    if video_format not in ('mp4', 'webm'):
        video_format = 'mp4'
    default_duration = float(body.get('default_duration', 5.0))
    project_doc = await load_authorized_project(project_id, user)

    # Create job IMMEDIATELY and return — no DB fetch, no FFmpeg check, no imports
    job_id = str(uuid.uuid4())
    job_data = {
        'id': job_id,
        'status': 'processing',
        'progress': 0,
        'message': 'Exportação em fila, preparando...',
        'result': None,
        'projectId': project_id,
        'companyId': project_doc.get('companyId'),
        'userId': user.get('user_id'),
    }
    jobs[job_id] = job_data
    # Await MongoDB persistence to ensure job exists before polling starts
    await create_job(job_id, job_data)

    async def run_export():
        """All heavy work happens here — after the HTTP response is already sent.
        Includes global timeout and heartbeat for production resilience."""
        try:
            # Step 1: Import video exporter (may trigger static-ffmpeg download)
            await update_job(job_id, {'message': 'Carregando módulo de vídeo...'})
            try:
                from services.video_exporter import export_video as export_video_func, is_ffmpeg_available
            except Exception as e:
                logger.error(f"Failed to import video_exporter: {e}")
                jobs[job_id]['status'] = 'failed'
                jobs[job_id]['message'] = f"Módulo de vídeo indisponível: {str(e)}"
                await update_job(job_id, {'status': 'failed', 'message': jobs[job_id]['message']})
                return

            # Step 2: Check FFmpeg availability
            if not is_ffmpeg_available():
                jobs[job_id]['status'] = 'failed'
                jobs[job_id]['message'] = 'FFmpeg não disponível. Use exportação SCORM ou HTML.'
                await update_job(job_id, {'status': 'failed', 'message': jobs[job_id]['message']})
                return

            # Step 3: The project was loaded and tenant-authorized before
            # scheduling this background task.
            await update_job(job_id, {'message': 'Carregando projeto...', 'progress': 5})

            # Step 4: Run the actual export with global timeout
            def on_progress(progress, message):
                jobs[job_id]['progress'] = progress
                jobs[job_id]['message'] = message
                asyncio.ensure_future(update_job(job_id, {'progress': progress, 'message': message}))

            try:
                output_path = await asyncio.wait_for(
                    export_video_func(
                        project_doc,
                        str(PROJECTS_DIR),
                        str(STORAGE_DIR),
                        str(EXPORTS_DIR),
                        video_format=video_format,
                        default_duration=default_duration,
                        on_progress=on_progress
                    ),
                    timeout=600  # 10 minute max for entire export
                )
            except asyncio.TimeoutError:
                logger.error(f"Video export timed out after 10 minutes for job {job_id}")
                jobs[job_id]['status'] = 'failed'
                jobs[job_id]['message'] = 'Exportação excedeu o limite de 10 minutos. Tente com menos slides.'
                await update_job(job_id, {'status': 'failed', 'message': jobs[job_id]['message']})
                return

            filename = Path(output_path).name
            await save_export_to_gridfs(output_path, filename)
            jobs[job_id]['status'] = 'completed'
            jobs[job_id]['progress'] = 100
            jobs[job_id]['message'] = 'Vídeo exportado com sucesso!'
            jobs[job_id]['result'] = {
                'downloadUrl': f"/api/exports/{filename}",
                'filename': filename
            }
            await update_job(job_id, {
                'status': 'completed',
                'progress': 100,
                'message': 'Vídeo exportado com sucesso!',
                'result': {'downloadUrl': f"/api/exports/{filename}", 'filename': filename}
            })
            logger.info(f"Video job {job_id} completed successfully")
        except BaseException as e:
            # Catch EVERYTHING including CancelledError, SystemExit, KeyboardInterrupt
            logger.error(f"Video export error (BaseException): {type(e).__name__}: {e}")
            try:
                jobs[job_id]['status'] = 'failed'
                jobs[job_id]['message'] = f"Erro na exportação: {type(e).__name__}: {str(e)}"
                await update_job(job_id, {'status': 'failed', 'message': jobs[job_id]['message']})
            except Exception:
                pass  # Last resort - can't even update the job

    # Spawn background task and return IMMEDIATELY
    # Store reference in set to prevent garbage collection of the task
    task = asyncio.create_task(run_export())
    _active_export_tasks.add(task)
    task.add_done_callback(_active_export_tasks.discard)

    return {
        "jobId": job_id,
        "message": f"Exportação de vídeo {video_format.upper()} iniciada"
    }

# Prevent asyncio task garbage collection in production
_active_export_tasks = set()

# Static file serving

# Bound the complete cold-asset lifetime, not just the database lookup or codec.
# Otherwise dozens of restored PNG buffers wait in memory for serialized WebP
# encoding when all HQ thumbnails mount together on a 512 MB instance.
_generated_asset_gate = asyncio.Semaphore(2)

@router.get("/projects/{project_id}/assets/{filename}")
async def serve_asset(project_id: str, filename: str, request: Request, astryx_image: str = ''):
    from services.astryx_images import generated_filename
    if generated_filename(filename) and not (PROJECTS_DIR / project_id / 'assets' / filename).is_file():
        async with _generated_asset_gate:
            return await _serve_asset(project_id, filename, request, astryx_image)
    return await _serve_asset(project_id, filename, request, astryx_image)


async def _serve_asset(project_id, filename, request, astryx_image):
    """Serve project asset - falls back to MongoDB if local file is missing"""
    file_path = PROJECTS_DIR / project_id / "assets" / filename
    if file_path.exists():
        return await _astryx_display_response(file_path, astryx_image, request)
    
    # Fallback: try to restore from MongoDB (production ephemeral storage)
    if db is not None:
        try:
            from services.asset_store import archived_avatar_filename, restore_asset_to_path
            if filename.endswith('.sk.html') or archived_avatar_filename(filename):
                if await restore_asset_to_path(db, project_id, filename, file_path):
                    return await _astryx_display_response(file_path, astryx_image, request)
                raise HTTPException(404, 'Arquivo salvo não disponível.')
            from services.asset_store import retrieve_asset_async
            data, content_type = await retrieve_asset_async(db, project_id, filename)
            if data:
                # Cache to filesystem for future requests
                try:
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(file_path, 'wb') as f:
                        f.write(data)
                except Exception:
                    from fastapi.responses import Response
                    return Response(content=data, media_type=content_type)
                # The durable original is now on disk; don't retain its decoded
                # database payload while waiting for the image-processing lock.
                del data
                return await _astryx_display_response(file_path, astryx_image, request)
        except Exception as e:
            logger.warning(f"MongoDB asset fallback failed for {project_id}/{filename}: {e}")
    
    raise HTTPException(status_code=404, detail=f"Asset not found: {filename}")


async def _astryx_display_response(file_path, version, request=None):
    # Converted executable HTML must never run as the authenticated app origin,
    # even when somebody opens the asset directly instead of our sandboxed iframe.
    if file_path.name.endswith('.sk.html'):
        from services.slidekiln import runtime_document, streamed_document
        headers = {
            'Content-Security-Policy': "sandbox allow-scripts allow-popups; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'",
            'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, max-age=0, must-revalidate'}
        if await asyncio.to_thread(streamed_document, file_path):
            from services.slidekiln_typography import compatible_file
            compatible = await asyncio.to_thread(compatible_file, file_path)
            return FileResponse(compatible, media_type='text/html', headers=headers)
        document = await asyncio.to_thread(file_path.read_text, encoding='utf-8')
        return Response(runtime_document(document), media_type='text/html', headers=headers)
    from services.astryx_images import display_image, VERSION
    if version == VERSION:
        optimized = await asyncio.to_thread(display_image, file_path)
        if optimized != file_path:
            response = FileResponse(optimized, media_type='image/webp', stat_result=optimized.stat(),
                                    headers={'Cache-Control': 'private, max-age=0, must-revalidate'})
            if request and request.headers.get('if-none-match') == response.headers.get('etag'):
                return Response(status_code=304, headers={name: response.headers[name]
                                for name in ('etag', 'cache-control', 'last-modified')})
            return response
    return FileResponse(file_path)


@router.post("/admin/repair-assets")
async def repair_assets():
    """Scan all local project assets and persist any missing ones to MongoDB."""
    from services.asset_store import store_asset_async
    
    persisted = 0
    errors = 0
    already_in_db = 0
    
    if not PROJECTS_DIR.exists():
        return {"message": "No projects directory found", "persisted": 0}
    
    for project_dir in PROJECTS_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        assets_dir = project_dir / "assets"
        if not assets_dir.exists():
            continue
        project_id = project_dir.name
        for asset_file in assets_dir.iterdir():
            if not asset_file.is_file():
                continue
            existing = await db.project_assets.find_one(
                {"project_id": project_id, "filename": asset_file.name},
                {"_id": 1}
            )
            if existing:
                already_in_db += 1
                continue
            try:
                success = await store_asset_async(db, project_id, asset_file.name, str(asset_file))
                if success:
                    persisted += 1
                else:
                    errors += 1
            except Exception as e:
                errors += 1
                logger.warning(f"Repair: failed to persist {project_id}/{asset_file.name}: {e}")
    
    return {
        "message": f"Repair complete. Persisted {persisted} assets, {already_in_db} already in DB, {errors} errors.",
        "persisted": persisted,
        "already_in_db": already_in_db,
        "errors": errors,
    }


@router.post("/admin/restore-assets")
async def restore_assets_from_mongodb():
    """Force-restore all project assets from MongoDB to local filesystem.
    Useful after a fork or pod restart when local files are missing."""
    import base64 as b64mod
    
    restored = 0
    errors = 0
    already_local = 0
    
    # Get all assets from MongoDB
    cursor = db.project_assets.find({}, {"_id": 0, "project_id": 1, "filename": 1, "data": 1})
    async for doc in cursor:
        pid = doc.get("project_id", "")
        fname = doc.get("filename", "")
        if not pid or not fname or not doc.get("data"):
            continue
        
        if pid == "global":
            fp = STORAGE_DIR / "assets" / fname
        else:
            fp = PROJECTS_DIR / pid / "assets" / fname
        
        if fp.exists():
            already_local += 1
            continue
        
        try:
            fp.parent.mkdir(parents=True, exist_ok=True)
            with open(fp, 'wb') as f:
                f.write(b64mod.b64decode(doc["data"]))
            restored += 1
        except Exception as e:
            errors += 1
            logger.warning(f"Restore failed for {pid}/{fname}: {e}")
    
    return {
        "message": f"Restore complete. Restored {restored} assets, {already_local} already on disk, {errors} errors.",
        "restored": restored,
        "already_local": already_local,
        "errors": errors,
    }


@router.get("/admin/asset-diagnostic")
async def asset_diagnostic():
    """Comprehensive diagnostic for asset storage in production.
    Tests MongoDB connectivity, read/write, and reports asset status."""
    import base64
    from routes.deps import db as route_db, mongo_url as route_mongo_url, db_name as route_db_name
    
    results = {
        "db_status": "unknown",
        "db_name": route_db_name,
        "mongo_url_prefix": route_mongo_url[:30] + "..." if route_mongo_url else "EMPTY",
        "write_test": "not_run",
        "read_test": "not_run",
        "total_assets": 0,
        "sample_projects_with_assets": [],
        "projects_in_db": 0,
        "projects_with_background_images": 0,
        "missing_assets": [],
        "local_files_count": 0,
    }
    
    # 1. Check db connection
    if route_db is None:
        results["db_status"] = "ERROR: db is None"
        return results
    
    try:
        collections = await route_db.list_collection_names()
        results["db_status"] = f"connected ({len(collections)} collections)"
        results["has_project_assets_collection"] = "project_assets" in collections
    except Exception as e:
        results["db_status"] = f"ERROR: {str(e)}"
        return results
    
    # 2. Write test
    test_data = base64.b64encode(b"DIAGNOSTIC_TEST_IMAGE").decode('ascii')
    try:
        await route_db.project_assets.update_one(
            {"project_id": "__diagnostic__", "filename": "test.png"},
            {"$set": {"project_id": "__diagnostic__", "filename": "test.png", "data": test_data, "content_type": "image/png"}},
            upsert=True,
        )
        results["write_test"] = "OK"
    except Exception as e:
        results["write_test"] = f"FAILED: {str(e)}"
    
    # 3. Read test
    try:
        doc = await route_db.project_assets.find_one(
            {"project_id": "__diagnostic__", "filename": "test.png"},
            {"_id": 0, "data": 1}
        )
        if doc and doc.get("data") == test_data:
            results["read_test"] = "OK"
        else:
            results["read_test"] = f"FAILED: doc={doc is not None}, data_match={doc.get('data') == test_data if doc else 'N/A'}"
        # Cleanup
        await route_db.project_assets.delete_one({"project_id": "__diagnostic__", "filename": "test.png"})
    except Exception as e:
        results["read_test"] = f"FAILED: {str(e)}"
    
    # 4. Count total assets
    try:
        results["total_assets"] = await route_db.project_assets.count_documents({})
        # Get sample projects that HAVE assets
        pipeline = [
            {"$group": {"_id": "$project_id", "count": {"$sum": 1}}},
            {"$sort": {"count": -1}},
            {"$limit": 10}
        ]
        async for doc in route_db.project_assets.aggregate(pipeline):
            results["sample_projects_with_assets"].append({
                "project_id": doc["_id"],
                "asset_count": doc["count"]
            })
    except Exception as e:
        results["total_assets"] = f"ERROR: {str(e)}"
    
    # 5. Check projects with background images that might 404
    try:
        results["projects_in_db"] = await route_db.projects.count_documents({})
        bg_count = 0
        missing = []
        async for proj in route_db.projects.find(
            {"course.slides.0.backgroundImage": {"$exists": True, "$nin": ["", None]}},
            {"_id": 0, "id": 1, "name": 1, "course.slides.0.backgroundImage": 1}
        ).limit(30):
            bg = proj.get("course", {}).get("slides", [{}])[0].get("backgroundImage", "")
            if bg:
                bg_count += 1
                # Extract project_id and filename from the URL
                # e.g., /api/projects/abc123/assets/slide_001.png
                parts = bg.replace("/api/projects/", "").split("/assets/")
                if len(parts) == 2:
                    asset_pid, asset_fname = parts
                    # Check if this asset exists in MongoDB
                    exists = await route_db.project_assets.find_one(
                        {"project_id": asset_pid, "filename": asset_fname},
                        {"_id": 1}
                    )
                    if not exists:
                        missing.append({
                            "project_id": proj.get("id"),
                            "project_name": proj.get("name", "?")[:40],
                            "bg_url": bg,
                            "asset_project_id": asset_pid,
                            "asset_filename": asset_fname,
                        })
        results["projects_with_background_images"] = bg_count
        results["missing_assets"] = missing[:20]  # Limit to 20
    except Exception as e:
        results["projects_with_background_images"] = f"ERROR: {str(e)}"
    
    # 6. Count local files
    try:
        local_count = 0
        for project_dir in PROJECTS_DIR.iterdir():
            if not project_dir.is_dir():
                continue
            assets_dir = project_dir / "assets"
            if assets_dir.exists():
                local_count += sum(1 for f in assets_dir.iterdir() if f.is_file())
        results["local_files_count"] = local_count
    except Exception as e:
        results["local_files_count"] = f"ERROR: {str(e)}"
    
    return results


@router.get("/admin/asset-diagnostic/{project_id}")
async def asset_diagnostic_project(project_id: str):
    """Check a specific project's assets - what slides reference vs what exists in MongoDB."""
    from routes.deps import db as route_db
    
    results = {
        "project_id": project_id,
        "project_exists": False,
        "slide_count": 0,
        "referenced_assets": [],
        "stored_assets": [],
        "missing": [],
        "found": [],
    }
    
    proj = await route_db.projects.find_one({"id": project_id}, {"_id": 0, "name": 1, "course": 1})
    if not proj:
        return results
    
    results["project_exists"] = True
    results["project_name"] = proj.get("name", "?")
    
    slides = proj.get("course", {}).get("slides", [])
    results["slide_count"] = len(slides)
    
    referenced = set()
    for i, slide in enumerate(slides):
        bg = slide.get("backgroundImage", "")
        if bg and "/assets/" in bg:
            parts = bg.split("/assets/")
            if len(parts) == 2:
                ref_pid = parts[0].replace("/api/projects/", "")
                ref_fname = parts[1]
                referenced.add((ref_pid, ref_fname, f"slide[{i}].backgroundImage"))
        
        for j, el in enumerate(slide.get("elements", [])):
            src = el.get("src", "")
            if src and "/assets/" in src:
                parts = src.split("/assets/")
                if len(parts) == 2:
                    ref_pid = parts[0].replace("/api/projects/", "")
                    ref_fname = parts[1]
                    referenced.add((ref_pid, ref_fname, f"slide[{i}].elements[{j}].src"))
    
    results["referenced_assets"] = [{"project_id": r[0], "filename": r[1], "location": r[2]} for r in referenced]
    
    stored = []
    async for doc in route_db.project_assets.find(
        {"project_id": project_id},
        {"_id": 0, "filename": 1, "content_type": 1}
    ):
        stored.append(doc["filename"])
    results["stored_assets"] = stored
    
    for ref in referenced:
        ref_pid, ref_fname, ref_loc = ref
        exists = await route_db.project_assets.find_one(
            {"project_id": ref_pid, "filename": ref_fname},
            {"_id": 1}
        )
        local_exists = (PROJECTS_DIR / ref_pid / "assets" / ref_fname).exists()
        
        entry = {"project_id": ref_pid, "filename": ref_fname, "location": ref_loc, "in_mongodb": exists is not None, "on_disk": local_exists}
        if exists or local_exists:
            results["found"].append(entry)
        else:
            results["missing"].append(entry)
    
    return results



@router.get("/exports/{filename}")
async def serve_export(filename: str, preview: str = None):
    """Serve exported files (SCORM zip or HTML).
    By default forces download. Pass ?preview=1 to render inline (used for
    in-browser testing of HTML exports).
    Falls back to MongoDB GridFS if the file is not on local disk."""
    from services.export_integrity import validate_export,InvalidExport
    if Path(filename).name!=filename or filename in ('.','..'):raise HTTPException(400,'Nome de exportação inválido.')
    file_path = EXPORTS_DIR / filename

    # If not on local disk, try to restore from GridFS
    if not file_path.exists():
        restored = await get_export_from_gridfs(filename, str(file_path))
        if not restored:
            raise HTTPException(status_code=404, detail="File not found")

    try:receipt=await asyncio.to_thread(validate_export,file_path)
    except InvalidExport as exc:
        # A partial legacy recovery must never be offered as a completed file.
        # Keep the old file untouched until an atomic verified restore succeeds.
        restored=await get_export_from_gridfs(filename,str(file_path))
        if not restored:raise HTTPException(409,'Arquivo incompleto ou corrompido. Recupere a exportação usando as mídias salvas; o curso não foi alterado.') from exc
        receipt=await asyncio.to_thread(validate_export,file_path)
    headers={'ETag':'"'+receipt['sha256']+'"','X-Export-SHA256':receipt['sha256'],'X-Export-Bytes':str(receipt['bytes']),'Cache-Control':'private, no-store'}
    # Determine media type based on file extension
    if filename.endswith('.html'):
        media_type = 'text/html'
    elif filename.endswith('.zip'):
        media_type = 'application/zip'
    elif filename.endswith('.mp4'):
        media_type = 'video/mp4'
    elif filename.endswith('.webm'):
        media_type = 'video/webm'
    else:
        media_type = 'application/octet-stream'

    # preview=1 → inline (renders in-browser); otherwise → forced download
    if preview:
        return FileResponse(file_path, media_type=media_type,headers=headers)
    return FileResponse(file_path, filename=filename, media_type=media_type,headers=headers)
