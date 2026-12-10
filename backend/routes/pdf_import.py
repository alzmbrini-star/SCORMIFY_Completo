"""PDF import routes — chunked upload, extraction preview, repair, Modo Fiel.

Extracted from routes/agent.py to keep the agent module focused on AI
orchestration. These endpoints share the same URL prefixes (/agent/sessions
and /projects) but are all related to importing or rendering PDFs.
"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Request, Depends
from typing import Optional
import os
import asyncio
import logging
import re
import threading
from pathlib import Path
from datetime import datetime, timezone

from routes.deps import db, PROJECTS_DIR
from routes.auth import require_agent_access, require_auth

logger = logging.getLogger("server")

router = APIRouter(tags=["PDF Import"])

# Track background PDF extraction tasks per session so Modo Fiel can cancel
# them and free the thread pool when the user decides to skip the slow path.
_PDF_EXTRACTION_TASKS: dict = {}
# One native PDF renderer per process: simultaneous large PDFs multiply peak RAM.
_FAITHFUL_RENDER_SLOT = threading.Semaphore(1)

# In-memory cache for `faithfulStatus` keyed by project_id. The worker thread
# updates this on EVERY progress callback so the polling endpoint can answer
# in microseconds without touching Mongo. This is the critical mitigation for
# the production HTTP 520 errors: even when the uvicorn event loop is starved
# by PyMuPDF / Tesseract holding the GIL in the worker thread, the polling
# endpoint can still respond synchronously from this dict before the loop
# tries to await anything. Capped via FIFO eviction at 256 entries to bound
# memory. Lock-free reads/writes are safe in CPython because dict ops are
# atomic for single key set/get; we use a small list to enforce FIFO order.
_FAITHFUL_STATUS_CACHE: dict[str, dict] = {}
_FAITHFUL_STATUS_ORDER: list[str] = []
_FAITHFUL_STATUS_MAX = 256


def _faithful_set_cache(project_id: str, status: dict) -> None:
    """Update the in-memory faithful status cache. Safe to call from any
    thread (worker or main loop)."""
    if not project_id or not isinstance(status, dict):
        return
    if project_id not in _FAITHFUL_STATUS_CACHE:
        _FAITHFUL_STATUS_ORDER.append(project_id)
        # Evict the oldest entry if we exceeded the cap.
        if len(_FAITHFUL_STATUS_ORDER) > _FAITHFUL_STATUS_MAX:
            try:
                oldest = _FAITHFUL_STATUS_ORDER.pop(0)
                _FAITHFUL_STATUS_CACHE.pop(oldest, None)
            except Exception:
                pass
    _FAITHFUL_STATUS_CACHE[project_id] = status


# =============================================================================
# CHUNKED PDF UPLOAD (streams directly to GridFS to avoid OOM on large files)
# =============================================================================

@router.post("/agent/sessions/{session_id}/upload-chunk")
async def agent_upload_chunk(
    session_id: str,
    chunk: UploadFile = File(...),
    uploadId: str = Form(...),
    chunkIndex: int = Form(...),
    totalChunks: int = Form(...),
    fileName: str = Form(...),
    user: dict = Depends(require_agent_access),
):
    """Chunked upload for large files (>5MB) that exceed Cloudflare / nginx
    request-body limits when sent in a single POST.

    The client splits the file into ~5MB chunks and sends them sequentially
    with a shared `uploadId`. Once all chunks arrive, the last request
    reassembles the file and forwards it through the normal upload pipeline
    (same behavior as /upload, including async PDF extraction).

    Returns: {"status": "chunk_received", "received": N, "total": M} until the
    last chunk, then the full upload response.
    """
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0, "id": 1})
    if not s:
        raise HTTPException(404, "Session not found")

    # Sanitize uploadId (must be safe for a filename)
    safe_upload_id = re.sub(r"[^A-Za-z0-9_\-]", "", uploadId)[:64]
    if not safe_upload_id:
        raise HTTPException(400, "Invalid uploadId")

    # Validate chunk indexes
    if chunkIndex < 0 or totalChunks <= 0 or chunkIndex >= totalChunks:
        raise HTTPException(400, "Invalid chunk index")

    # Per-session tmp dir (rooted under /tmp so the container's ephemeral disk
    # is enough). Chunks are small (~5MB) so we don't exceed disk budget.
    tmp_dir = Path("/tmp") / f"upload_{session_id}_{safe_upload_id}"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    chunk_path = tmp_dir / f"chunk_{chunkIndex:04d}"
    try:
        bytes_ = await chunk.read()
        chunk_path.write_bytes(bytes_)
    except Exception as e:
        raise HTTPException(500, f"Erro ao salvar chunk: {e}")

    # How many chunks have we received so far?
    received = sum(1 for p in tmp_dir.iterdir() if p.name.startswith("chunk_"))

    if received < totalChunks:
        return {"status": "chunk_received", "received": received, "total": totalChunks}

    # All chunks received — stream them directly into GridFS one by one,
    # WITHOUT ever holding the full file in memory. This is critical on low-
    # memory production pods where assembling a 30-100MB file in RAM
    # (plus PyPDF2 parsing it) causes OOM → 520 errors.
    import gc as _gc
    parts = sorted(p for p in tmp_dir.iterdir() if p.name.startswith("chunk_"))
    if not parts:
        raise HTTPException(500, "Nenhum chunk encontrado para montar")

    from motor.motor_asyncio import AsyncIOMotorGridFSBucket
    pdf_bucket = AsyncIOMotorGridFSBucket(db, bucket_name="pdf_imports")

    # Stream chunks straight into GridFS
    try:
        upload_stream = pdf_bucket.open_upload_stream(
            filename=f"session_{session_id}.pdf",
            metadata={"session_id": session_id, "file_name": fileName},
        )
        first_part_bytes = b""  # keep only the first ~256KB for PyPDF2 text preview
        PREVIEW_BYTES = 256 * 1024

        for idx, chunk_path in enumerate(parts):
            data = chunk_path.read_bytes()
            await upload_stream.write(data)
            # Keep a small preview for quick text extraction
            if len(first_part_bytes) < PREVIEW_BYTES:
                first_part_bytes += data[:PREVIEW_BYTES - len(first_part_bytes)]
            # Delete the chunk file immediately after writing to free disk
            try:
                chunk_path.unlink()
            except Exception:
                pass
            # Yield and collect every few chunks to keep memory low
            if (idx + 1) % 3 == 0:
                _gc.collect()
                await asyncio.sleep(0)

        await upload_stream.close()
        pdf_gridfs_id = upload_stream._id
    except Exception as e:
        import traceback as _tb
        logger.error(f"[upload-chunk] GridFS streaming failed: {e}\n{_tb.format_exc()}")
        try:
            import shutil as _sh
            _sh.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass
        raise HTTPException(500, f"Erro ao salvar PDF: {str(e)[:180]}")

    # Cleanup
    try:
        import shutil as _sh
        _sh.rmtree(tmp_dir, ignore_errors=True)
    except Exception:
        pass

    # Try a quick text preview from the first chunk (doesn't require the full
    # PDF). If it fails, we leave content_text empty — Modo Fiel will render
    # the pages regardless.
    content_text = ""
    if fileName.lower().endswith(".pdf") and first_part_bytes:
        try:
            from PyPDF2 import PdfReader
            import io as _io
            reader = PdfReader(_io.BytesIO(first_part_bytes), strict=False)
            pages = []
            # Only parse up to 10 pages for the preview (stays cheap)
            for i, page in enumerate(reader.pages):
                if i >= 10:
                    break
                try:
                    t = page.extract_text()
                    if t:
                        pages.append(t)
                except Exception:
                    continue
            content_text = "\n\n".join(pages)[:10000]
        except Exception as e:
            logger.info(f"[upload-chunk] PyPDF2 preview skipped (not critical): {e}")
            content_text = ""

    # Release the preview bytes so they don't linger in memory
    first_part_bytes = None
    _gc.collect()

    # Update the session — mirrors the logic in _agent_upload_content_impl
    set_doc = {
        "contentText": content_text,
        "fileName": fileName,
        "rawFileGridFS": str(pdf_gridfs_id),
        "pdfExtractionStatus": {
            "status": "pdf_ready",
            "message": "PDF recebido. Use Modo Fiel para gerar o curso.",
            "progress": 0,
            "startedAt": datetime.now(timezone.utc).isoformat(),
        },
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": set_doc},
    )
    return {
        "status": "ok",
        "contentLength": len(content_text),
        "fileName": fileName,
        "pdfReady": True,
    }


# =============================================================================
# BACKGROUND PDF EXTRACTION (legacy — kept for backwards compatibility)
# =============================================================================

async def _background_pdf_extraction(session_id: str, file_bytes: bytes):
    """Run rich PDF extraction (images + OCR) in the background and update
    the session document when done. Runs after the upload HTTP response has
    already been returned to the client, so heavy OCR never triggers a 504/520.
    """
    try:
        from services.pdf_extractor import extract_pdf, payload_to_markdown
        from services.asset_store import store_asset_async

        tmp_project_id = f"pdfimport_{session_id}"
        tmp_assets_dir = PROJECTS_DIR / tmp_project_id / "assets"

        # Progress throttle: update MongoDB at most every ~1.5s to avoid
        # hammering the database while still giving smooth UI progress.
        # We also SERIALIZE updates via an asyncio.Lock so slow Atlas writes
        # don't accumulate orphan tasks and block the event loop.
        import time as _time
        last_update = {"t": 0.0, "pending_msg": None, "pending_pct": None}
        progress_lock = asyncio.Lock()

        async def _flush_progress():
            async with progress_lock:
                if last_update["pending_pct"] is None:
                    return
                pct = last_update["pending_pct"]
                msg = last_update["pending_msg"]
                last_update["pending_pct"] = None
                last_update["pending_msg"] = None
                try:
                    await asyncio.wait_for(
                        db.agent_sessions.update_one(
                            {"id": session_id},
                            {"$set": {
                                "pdfExtractionStatus.progress": pct,
                                "pdfExtractionStatus.message": msg,
                                "updatedAt": datetime.now(timezone.utc).isoformat(),
                            }}
                        ),
                        timeout=5.0,
                    )
                except Exception as e:
                    logger.warning(f"[bg-pdf] progress flush failed: {e}")

        def _progress(pct, msg):
            now = _time.monotonic()
            overall = min(int(pct * 80), 80)
            # Always remember the latest state
            last_update["pending_pct"] = overall
            last_update["pending_msg"] = f"Extraindo {msg}..."
            # Throttle: only flush if 1s passed since last flush, OR we're at 100%
            if now - last_update["t"] < 1.0 and pct < 0.999:
                return
            last_update["t"] = now
            # Schedule a non-blocking flush (create_task OK here because
            # _flush_progress itself has a timeout, so tasks can't pile up).
            try:
                asyncio.create_task(_flush_progress())
            except Exception:
                pass

        extraction = await extract_pdf(file_bytes, tmp_assets_dir, progress_cb=_progress)

        # 80-95%: persist images to MongoDB
        total_assets = len(extraction.get("asset_filenames", []))
        for idx, fname in enumerate(extraction.get("asset_filenames", [])):
            fpath = tmp_assets_dir / fname
            if fpath.exists():
                try:
                    await store_asset_async(db, tmp_project_id, fname, str(fpath))
                except Exception as pe:
                    logger.warning(f"[bg-pdf] asset persist failed {fname}: {pe}")
            if total_assets > 0 and (idx + 1) % 10 == 0:
                pct = 80 + int(15 * (idx + 1) / total_assets)
                try:
                    await db.agent_sessions.update_one(
                        {"id": session_id},
                        {"$set": {
                            "pdfExtractionStatus.progress": pct,
                            "pdfExtractionStatus.message": f"Salvando imagens ({idx+1}/{total_assets})...",
                            "updatedAt": datetime.now(timezone.utc).isoformat(),
                        }}
                    )
                except Exception:
                    pass

        # Update session with rich extraction. Replace the fast PyPDF2 preview
        # with the markdown payload (which includes [IMG:] markers).
        md = payload_to_markdown(extraction)
        await db.agent_sessions.update_one(
            {"id": session_id},
            {"$set": {
                "contentText": md,
                "pdfExtraction": {
                    "tmpProjectId": tmp_project_id,
                    "totalPages": extraction.get("total_pages", 0),
                    "scannedPages": extraction.get("scanned_pages", 0),
                    "imagesExtracted": extraction.get("images_extracted", 0),
                    "assetFilenames": extraction.get("asset_filenames", []),
                },
                "pdfExtractionStatus": {
                    "status": "done",
                    "message": (
                        f"Extracao concluida: {extraction.get('total_pages', 0)} paginas, "
                        f"{extraction.get('images_extracted', 0)} imagens"
                    ),
                    "progress": 100,
                    "finishedAt": datetime.now(timezone.utc).isoformat(),
                },
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }}
        )
        logger.info(
            f"[bg-pdf] session={session_id} done: "
            f"{extraction.get('total_pages', 0)} pages, "
            f"{extraction.get('images_extracted', 0)} images"
        )
    except Exception as e:
        import traceback as _tb
        logger.error(f"[bg-pdf] session={session_id} failed: {e}\n{_tb.format_exc()}")
        try:
            await db.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {
                    "pdfExtractionStatus": {
                        "status": "error",
                        "message": f"Falha na extracao: {str(e)[:180]}",
                        "progress": 0,
                        "finishedAt": datetime.now(timezone.utc).isoformat(),
                    },
                    "updatedAt": datetime.now(timezone.utc).isoformat(),
                }}
            )
        except Exception:
            pass


# =============================================================================
# PDF PREVIEW (editorial editing of extracted images)
# =============================================================================

def _page_hint_from_filename(fname: str) -> str:
    """Extract 'Pagina N' hint from pdf_pN_imgM.png / pdf_pN_full.png."""
    m = re.match(r"pdf_p(\d+)_", fname)
    return f"Pagina {m.group(1)}" if m else ""


@router.get("/agent/sessions/{session_id}/pdf-preview")
async def agent_pdf_preview(session_id: str, user: dict = Depends(require_agent_access)):
    """Return the PDF extraction preview (chapters + pages + images + user edits)."""
    s = await db.agent_sessions.find_one(
        {"id": session_id},
        {"_id": 0, "pdfExtraction": 1, "pdfPreview": 1, "contentText": 1,
         "fileName": 1, "pdfExtractionStatus": 1, "rawFileGridFS": 1}
    )
    if not s:
        raise HTTPException(404, "Session not found")
    pdf_meta = s.get("pdfExtraction") or {}
    status_info = s.get("pdfExtractionStatus") or {}
    has_pdf_file = bool(s.get("rawFileGridFS"))

    # Still processing in background — let the client poll
    if not pdf_meta.get("tmpProjectId") and status_info.get("status") == "processing":
        return {
            "hasPdf": True,
            "processing": True,
            "fileName": s.get("fileName", ""),
            "statusMessage": status_info.get("message", "Processando..."),
            "progress": status_info.get("progress", 0),
        }

    # PDF was uploaded but extraction produced no images (failed, empty, or
    # fully scanned and OCR gave little/nothing). Keep the panel visible so
    # the user can fall back to Modo Fiel.
    if has_pdf_file and not pdf_meta.get("tmpProjectId"):
        return {
            "hasPdf": True,
            "processing": False,
            "extractionFailed": True,
            "fileName": s.get("fileName", ""),
            "statusMessage": (
                status_info.get("message")
                or "A extracao automatica nao produziu imagens utilizaveis. "
                "Use Modo Fiel para gerar o curso com as paginas do PDF como slides."
            ),
            "images": [],
            "totalPages": status_info.get("totalPages", 0),
        }

    if not pdf_meta.get("tmpProjectId"):
        return {"hasPdf": False}

    tmp_pid = pdf_meta["tmpProjectId"]
    filenames = pdf_meta.get("assetFilenames", [])

    # Load or initialize per-image user preferences
    saved = s.get("pdfPreview") or {}
    image_prefs = saved.get("images", {})
    images = []
    for fname in filenames:
        pref = image_prefs.get(fname, {})
        images.append({
            "filename": fname,
            "url": f"/api/projects/{tmp_pid}/assets/{fname}",
            "included": pref.get("included", True),
            "caption": pref.get("caption", ""),
            "pageHint": _page_hint_from_filename(fname),
        })
    return {
        "hasPdf": True,
        "fileName": s.get("fileName", ""),
        "totalPages": pdf_meta.get("totalPages", 0),
        "scannedPages": pdf_meta.get("scannedPages", 0),
        "imagesExtracted": pdf_meta.get("imagesExtracted", 0),
        "images": images,
    }


@router.post("/agent/sessions/{session_id}/pdf-preview")
async def agent_save_pdf_preview(
    session_id: str, request: Request,
    user: dict = Depends(require_agent_access),
):
    """Save user edits on extracted PDF images before course generation.
    Body: {"images": [{"filename": "...", "included": true, "caption": "..."}, ...]}
    """
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0, "pdfExtraction": 1})
    if not s:
        raise HTTPException(404, "Session not found")
    if not (s.get("pdfExtraction") or {}).get("tmpProjectId"):
        raise HTTPException(400, "No PDF extraction found for this session")

    body = await request.json()
    items = body.get("images", [])
    if not isinstance(items, list):
        raise HTTPException(400, "images must be a list")

    prefs: dict = {}
    excluded = 0
    for it in items:
        fname = it.get("filename")
        if not fname:
            continue
        included = bool(it.get("included", True))
        caption = (it.get("caption") or "").strip()[:200]
        prefs[fname] = {"included": included, "caption": caption}
        if not included:
            excluded += 1

    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "pdfPreview": {"images": prefs, "savedAt": datetime.now(timezone.utc).isoformat()},
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )
    return {"status": "ok", "total": len(prefs), "excluded": excluded}


# =============================================================================
# REPAIR PDF IMAGES (retroactive fix for older courses)
# =============================================================================

@router.post("/projects/{project_id}/repair-pdf-images")
async def repair_pdf_images(project_id: str, user: dict = Depends(require_auth)):
    """Retroactively add PDF-extracted images to a project (re-runs the
    page-aware image placement + creates gallery slides if needed)."""
    project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not project:
        raise HTTPException(404, "Project not found")
    session_id = project.get("agentSessionId")
    if not session_id:
        raise HTTPException(400, "This project was not generated by the AI agent")

    session = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not session:
        raise HTTPException(404, "Original agent session not found")
    pdf_meta = session.get("pdfExtraction") or {}
    if not pdf_meta.get("assetFilenames"):
        return {"status": "noop", "message": "Este projeto nao foi criado a partir de PDF com imagens."}

    # Ensure assets migrated to the real project (idempotent)
    from services.pdf_extractor import (
        migrate_pdf_assets, replace_img_markers_in_slides,
    )
    try:
        await migrate_pdf_assets(db, pdf_meta["tmpProjectId"], project_id, PROJECTS_DIR)
    except Exception as e:
        logger.warning(f"[repair] migrate assets failed (non-fatal): {e}")

    image_prefs = (session.get("pdfPreview") or {}).get("images", {})
    available = set(pdf_meta["assetFilenames"])
    slides = project.get("course", {}).get("slides", [])

    # Remove any previous image elements pointing to pdf_p*_img*/pdf_p*_full.png
    # and any previous auto-generated gallery slides (flag _pdfGallery OR
    # legacy slides titled "Ilustracoes da pagina ..." from older runs),
    # so the operation is idempotent.
    def _is_prev_gallery(s):
        if s.get("_pdfGallery"):
            return True
        title = (s.get("title") or "").strip().lower()
        return title.startswith("ilustracoes da pagina") or title.startswith("ilustrações da página")

    slides = [s for s in slides if not _is_prev_gallery(s)]
    for slide in slides:
        slide["elements"] = [
            el for el in slide.get("elements", [])
            if not (el.get("type") == "image"
                    and isinstance(el.get("src", ""), str)
                    and ("/pdf_p" in el["src"] or el["src"].endswith("_full.png")))
        ]

    inserted = replace_img_markers_in_slides(
        slides, project_id, available,
        image_prefs=image_prefs,
        total_pdf_pages=pdf_meta.get("totalPages"),
    )

    await db.projects.update_one(
        {"id": project_id},
        {"$set": {
            "course.slides": slides,
            "course.updatedAt": datetime.now(timezone.utc).isoformat(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )
    return {
        "status": "ok",
        "imagesInserted": inserted,
        "totalExtracted": len(available),
        "excluded": sum(1 for p in image_prefs.values() if not p.get("included", True)),
    }


# =============================================================================
# MODO FIEL (Faithful Mode: 1 PDF page = 1 slide background)
# =============================================================================

@router.post("/agent/sessions/{session_id}/generate-faithful-course")
async def agent_generate_faithful_course(
    session_id: str,
    request: Request,
    user: dict = Depends(require_agent_access),
):
    """Faithful mode: 1 PDF page -> 1 slide (page rendered as background).
    Preserves the original PDF's layout, colors, images, fonts and logos
    verbatim. Skips the LLM entirely so there is no rewriting.

    Expects the session to have had a PDF uploaded (via /upload). Optionally
    the body may contain {"title": "..."} to override the course name.
    """
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass

    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")

    if user.get('role') != 'super_admin' and (s.get('userId') != user.get('user_id') or s.get('companyId') != user.get('companyId')):
        raise HTTPException(404, 'Sessão não encontrada para este usuário.')

    # Cancel the normal extraction task (if running) to free up the thread
    # pool. The user chose Modo Fiel — the slow extraction is no longer needed.
    _prev_task = _PDF_EXTRACTION_TASKS.pop(session_id, None)
    if _prev_task and not _prev_task.done():
        try:
            _prev_task.cancel()
            logger.info(f"[faithful] cancelled background extraction for {session_id}")
        except Exception:
            pass
    # Mark the normal extraction as cancelled so the preview panel doesn't
    # keep polling forever.
    try:
        await db.agent_sessions.update_one(
            {"id": session_id},
            {"$set": {
                "pdfExtractionStatus": {
                    "status": "cancelled",
                    "message": "Extracao cancelada pelo usuario (usando Modo Fiel).",
                    "progress": 0,
                    "finishedAt": datetime.now(timezone.utc).isoformat(),
                },
            }}
        )
    except Exception:
        pass

    gridfs_id = s.get("rawFileGridFS")
    if not gridfs_id:
        raise HTTPException(400, "PDF original nao disponivel nesta sessao. Reenvie o arquivo.")

    try:
        from motor.motor_asyncio import AsyncIOMotorGridFSBucket
        from bson import ObjectId
        pdf_bucket = AsyncIOMotorGridFSBucket(db, bucket_name="pdf_imports")
        stream = await pdf_bucket.open_download_stream(ObjectId(gridfs_id))
        from services.faithful_source import validate_source_size, close_source
        try:
            validate_source_size(stream.length)
        finally:
            await close_source(stream)
    except ValueError as e:
        raise HTTPException(413, str(e)) from None
    except Exception as e:
        logger.error(f"[faithful] Failed to read PDF from GridFS: {e}")
        raise HTTPException(500, f"Nao foi possivel ler o PDF salvo: {e}")

    title = (body.get("title") or s.get("fileName", "Curso").rsplit(".", 1)[0]).strip()[:160]

    from services.faithful_jobs import prepare, ACTIVE
    try:
        job = await prepare(db, s, title)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    project_id = job['projectId']
    if not job['launch']:
        return {'status':job['status'],'projectId':project_id,'message':'A conversão já está em andamento.'}
    _faithful_set_cache(project_id, job['initialStatus'])

    # Kick off background rendering in a SEPARATE THREAD with its own event
    # loop so it doesn't compete with incoming HTTP requests on the main
    # uvicorn event loop. This is critical for production where Tesseract /
    # PyMuPDF can monopolize the main loop and cause Cloudflare 520s on
    # polling endpoints.
    import threading as _threading

    def _thread_runner():
        # Lower CPU scheduling priority so the uvicorn event loop (which
        # serves /faithful-status polling) is favored by the OS on low-CPU
        # production pods.
        try:
            os.nice(10)
        except Exception:
            pass
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            with _FAITHFUL_RENDER_SLOT:
                loop.run_until_complete(
                    _background_faithful_render(session_id, project_id, gridfs_id, job['runId'])
                )
        except Exception as e:
            logger.error(f"[bg-faithful-thread] {e}", exc_info=True)
        finally:
            ACTIVE.discard(project_id)
            loop.close()

    _threading.Thread(target=_thread_runner, daemon=True, name=f"faithful-{project_id[:8]}").start()

    return {
        "status": "processing",
        "projectId": project_id,
        "message": "O curso fiel esta sendo gerado em segundo plano.",
    }


async def _background_faithful_render(session_id: str, project_id: str, gridfs_id: str, run_id: str):
    """Render the PDF into faithful slides in the background.

    IMPORTANT: this function is expected to run in its OWN asyncio event loop
    (not the main uvicorn loop) via a daemon thread. Because Motor clients
    are bound to a specific event loop, we create a dedicated Motor client
    here and close it at the end.
    """
    from motor.motor_asyncio import AsyncIOMotorClient
    local_client = AsyncIOMotorClient(os.environ['MONGO_URL'])
    local_db = local_client[os.environ['DB_NAME']]
    source_path = None
    heartbeat_task = None
    current = {'progress':0,'completedPages':0,'reusedPages':0}
    try:
        from services.pdf_extractor import (
            extract_pdf_faithful, build_faithful_slides,
        )
        from services.asset_store import store_asset_async
        from services.faithful_source import download_source
        from services.faithful_jobs import completed_pages, save_page, BOOT_ID, stamp
        from motor.motor_asyncio import AsyncIOMotorGridFSBucket
        from bson import ObjectId

        project_dir = PROJECTS_DIR / project_id
        (project_dir / "assets").mkdir(parents=True, exist_ok=True)
        source_stream = await AsyncIOMotorGridFSBucket(local_db, bucket_name='pdf_imports').open_download_stream(ObjectId(gridfs_id))
        source_path = await download_source(source_stream)

        recovered = await completed_pages(local_db, project_id, gridfs_id)
        current = {'status':'processing','progress':0,'message':f'Recuperadas {len(recovered)} páginas salvas. Preparando PDF...',
                   'bootId':BOOT_ID,'runId':run_id,'reusedPages':len(recovered),'completedPages':len(recovered)}

        async def heartbeat():
            while True:
                current['heartbeatAt'] = stamp()
                _faithful_set_cache(project_id, dict(current))
                await local_db.projects.update_one({'id':project_id,'faithfulRunId':run_id,'course.slides':{'$size':0}},
                    {'$set':{'faithfulStatus':dict(current),'updatedAt':stamp()}})
                await asyncio.sleep(10)
        heartbeat_task = asyncio.create_task(heartbeat())

        def _progress(pct, msg):
            progress_int = int(pct * 90)
            current.update(progress=progress_int, message=f'{msg}.', heartbeatAt=stamp(),
                           phase='waiting_memory' if msg.startswith('Aguardando memória') else 'rendering')
            _faithful_set_cache(project_id, dict(current))

        async def _persist_page(p):
            owner = await local_db.projects.find_one({'id':project_id,'faithfulRunId':run_id,'course.slides':{'$size':0}}, {'id':1})
            if not owner:
                raise ValueError('A execução mudou ou o curso recebeu edições; o conteúdo existente foi preservado.')
            fpath = project_dir / "assets" / p["filename"]
            if not fpath.exists() or not await store_asset_async(local_db, project_id, p["filename"], str(fpath)):
                raise ValueError(f'Não foi possível salvar a imagem da página {p["page_num"]}. A conversão não foi marcada como concluída.')
            await save_page(local_db, project_id, gridfs_id, p)
            from services.faithful_memory import release_file_cache, release_unused_memory
            release_file_cache(fpath)
            release_unused_memory()
            current['completedPages'] += 1
            # One page is durable before rendering the next; no pending writes.
            current['heartbeatAt'] = stamp()
            await local_db.projects.update_one({'id':project_id,'faithfulRunId':run_id,'course.slides':{'$size':0}},
                {'$set':{'faithfulStatus':dict(current),'updatedAt':stamp()}})

        extraction = await extract_pdf_faithful(
            source_path, project_dir / "assets", progress_cb=_progress, page_cb=_persist_page, completed_pages=recovered
        )

        slides = build_faithful_slides(extraction["pages"], project_id)
        heartbeat_task.cancel()
        await asyncio.gather(heartbeat_task, return_exceptions=True)
        heartbeat_task = None

        done_status = {
            "status": "done",
            "message": f"Curso fiel criado: {len(slides)} slides.",
            "progress": 100,
            "finishedAt": datetime.now(timezone.utc).isoformat(),
            "reusedPages": len(recovered),
            "totalPages": len(slides),
        }
        saved = await local_db.projects.update_one(
            {"id": project_id, "faithfulRunId":run_id, "course.slides":{"$size":0}},
            {"$set": {
                "course.slides": slides,
                "status": "generated",
                "faithfulStatus": done_status,
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }}
        )
        if not saved.matched_count:
            raise ValueError('O curso recebeu edições durante o processamento; nenhum slide existente foi substituído.')
        _faithful_set_cache(project_id, done_status)

        try:
            await local_db.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {
                    "step": "generated",
                    "courseProgress": {"message": "Curso fiel criado com sucesso!", "progress": 100},
                    "updatedAt": datetime.now(timezone.utc).isoformat(),
                }}
            )
        except Exception:
            logger.warning('[bg-faithful] course saved; session notification unavailable')
        logger.info(f"[bg-faithful] project {project_id} done: {len(slides)} slides")
    except Exception as e:
        if heartbeat_task:
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)
            heartbeat_task = None
        import traceback as _tb
        logger.error(f"[bg-faithful] project={project_id} failed: {e}\n{_tb.format_exc()}")
        error_status = {
            "status": "error",
            "message": f"Falha: {str(e)[:360]}",
            "progress": current.get('progress',0),
            "completedPages": current.get('completedPages',0),
            "reusedPages": current.get('reusedPages',0),
            "finishedAt": datetime.now(timezone.utc).isoformat(),
            "resumable": True,
        }
        _faithful_set_cache(project_id, error_status)
        try:
            await local_db.projects.update_one(
                    {"id": project_id, "faithfulRunId":run_id, "course.slides":{"$size":0}},
                {"$set": {
                    "status": "error",
                    "faithfulStatus": error_status,
                }}
            )
        except Exception:
            pass
    finally:
        if heartbeat_task:
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)
        if source_path is not None:
            source_path.unlink(missing_ok=True)
        try:
            local_client.close()
        except Exception:
            pass


@router.get("/projects/{project_id}/faithful-status")
async def get_faithful_status(project_id: str, user: dict = Depends(require_auth)):
    """Poll endpoint for Modo Fiel background rendering progress.

    Production-hardened against HTTP 520s: reads from an in-memory cache
    FIRST (O(1), no I/O, no await) so this endpoint responds in microseconds
    even when the main uvicorn event loop is starved by GIL-holding PyMuPDF
    or Tesseract calls in the worker thread. Falls back to Mongo only when
    the project has no cache entry (e.g., after a pod restart).
    """
    # Cache hit → respond immediately. No Mongo round-trip, no await, no
    # chance of getting blocked behind GIL-holding rendering work.
    cached = _FAITHFUL_STATUS_CACHE.get(project_id)
    if cached:
        return cached

    # Cache miss → fall back to Mongo with a hard 2.5s timeout so we never
    # hang past Cloudflare's edge-timeout threshold.
    try:
        p = await asyncio.wait_for(
            db.projects.find_one(
                {"id": project_id},
                {"_id": 0, "id": 1, "faithfulStatus": 1, "updatedAt": 1}
            ),
            timeout=2.5,
        )
    except asyncio.TimeoutError:
        # Don't fail the polling — return a "still processing" placeholder so
        # the client keeps polling instead of erroring out.
        return {"status": "processing", "progress": -1, "message": "Aguarde..."}
    except Exception as exc:
        # Any other DB error: log and treat as still processing rather than
        # bubble up a 500 that would turn into a Cloudflare 520.
        logger.warning(f"faithful-status mongo error for {project_id}: {exc}")
        return {"status": "processing", "progress": -1, "message": "Aguarde..."}
    if p is None:
        raise HTTPException(404, "Project not found")
    status = p.get("faithfulStatus") or {"status": "done", "progress": 100, "message": ""}
    if status.get('status')=='processing':
        from services.faithful_jobs import BOOT_ID
        if status.get('bootId') and status['bootId'] != BOOT_ID:
            return {'status':'error','progress':status.get('progress',0),'resumable':True,
                    'message':'A conversão foi interrompida por reinício do servidor. Use Retomar Modo Fiel para reaproveitar as páginas salvas; o PDF original permanece preservado.'}
        # A cache miss after restart must not become an eternal cached spinner.
        stamp=p.get('updatedAt') or status.get('startedAt')
        try:
            touched=datetime.fromisoformat(str(stamp).replace('Z','+00:00'))
            if touched.tzinfo is None: touched=touched.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc)-touched).total_seconds()>300:
                return {'status':'error','progress':status.get('progress',0),
                        'resumable':True,
                        'message':'A conversão foi interrompida após reinício ou falta de recursos do servidor. O PDF original foi preservado; use Retomar Modo Fiel. Páginas com ponto de recuperação serão reaproveitadas.'}
        except (TypeError,ValueError):
            pass
        return status
    # Warm the cache so subsequent polls are instant.
    _faithful_set_cache(project_id, status)
    return status
