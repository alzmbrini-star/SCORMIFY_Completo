"""AI text/image generation routes"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Depends
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from typing import Literal, Optional
import uuid
import os
import io
import logging
import base64
import json
from uuid import UUID

from routes.deps import db, now_utc, serialize_doc, STORAGE_DIR, PROJECTS_DIR, UPLOADS_DIR
from routes.auth import has_role, require_auth
from routes.projects_common import load_authorized_project
from services.editor_gemini_image import EditorImageError, generate_editor_image
from services.global_image_assets import (
    cache_global_asset, decode_global_asset, is_jpeg_name, read_global_asset_cache, valid_asset_filename,
)

logger = logging.getLogger("server")

router = APIRouter(tags=["AI Generation"])


@router.get("/assets/{filename}")
async def serve_global_asset(filename: str):
    """Serve AI-generated images and other global assets from storage/assets/"""
    if not valid_asset_filename(filename):
        raise HTTPException(404, "Asset not found")
    asset_path = STORAGE_DIR / "assets" / filename
    if asset_path.is_file() and not is_jpeg_name(filename):
        return FileResponse(str(asset_path))
    cached = read_global_asset_cache(asset_path)
    if cached:
        return Response(cached, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    # An earlier decoder could leave corrupt bytes in the disk cache. Treat
    # them as a cache miss and recover from the unchanged MongoDB record.
    try:
        doc = await db.project_assets.find_one(
            {"project_id": "global", "filename": filename},
            {"_id": 0, "data": 1, "content_type": 1}
        )
        decoded_data = decode_global_asset(filename, doc.get("data")) if doc else None
        if decoded_data:
            content_type = doc.get("content_type", "application/octet-stream")
            try:
                cache_global_asset(asset_path, decoded_data)
            except OSError:
                pass
            return Response(decoded_data, media_type=content_type, headers={"Cache-Control": "no-cache"})
    except Exception as e:
        logger.warning(f"MongoDB fallback failed for global asset {filename}: {e}")
    
    raise HTTPException(status_code=404, detail="Asset not found")


class AITextGenerateRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    context: Optional[str] = Field(default=None, max_length=8000)
    format: str = "html"  # html, plain, markdown


class EditorTextPreviewRequest(AITextGenerateRequest):
    requestId: UUID
    format: Literal['html'] = 'html'


def _editor_text_jobs():
    if db is None:
        raise HTTPException(503, 'O servidor de prévias está indisponível. Seu rascunho foi mantido.')
    return db.editor_text_preview_jobs


@router.post('/ai/text-preview-jobs', status_code=202)
async def start_editor_text_preview(request: EditorTextPreviewRequest, response: Response, user: dict = Depends(require_auth)):
    from services.editor_text_preview_jobs import start
    response.headers['Cache-Control'] = 'no-store'
    if len(request.prompt.strip()) < 3:
        raise HTTPException(400, 'Descreva o texto em pelo menos 3 caracteres.')
    return await start(_editor_text_jobs(), request, user, generate_text_with_ai)


@router.get('/ai/text-preview-jobs/{request_id}')
async def read_editor_text_preview(request_id: UUID, response: Response, user: dict = Depends(require_auth)):
    from services.editor_text_preview_jobs import lookup
    response.headers['Cache-Control'] = 'no-store'
    return await lookup(_editor_text_jobs(), request_id, user)


def _text_generation_credentials() -> tuple[str, str]:
    """Use the same OpenAI secret already configured for the Tutor IA."""
    api_key = (
        os.environ.get("OPENAI_API_KEY", "").strip()
        or os.environ.get("EMERGENT_LLM_KEY", "").strip()
    )
    model = (
        os.environ.get("OPENAI_TEXT_MODEL", "").strip()
        or os.environ.get("OPENAI_TUTOR_MODEL", "").strip()
        or "gpt-4o"
    )
    return api_key, model


def _clean_generated_html(value: object) -> str:
    """Remove common Markdown wrappers while preserving the generated HTML."""
    text = str(value or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().lower() in ("```", "```html"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _friendly_text_generation_error(exc: Exception) -> tuple[int, str]:
    error = str(exc).lower()
    if (
        "insufficient_quota" in error
        or "budget has been exceeded" in error
        or ("billing" in error and "quota" in error)
    ):
        return 503, (
            "O saldo ou limite de uso da conta OpenAI foi atingido. "
            "Verifique Billing e Usage na plataforma OpenAI."
        )
    if "rate limit" in error or "429" in error:
        return 429, (
            "A OpenAI está recebendo muitas solicitações. "
            "Aguarde alguns segundos e tente novamente."
        )
    if "invalid api key" in error or "unauthorized" in error or "401" in error:
        return 503, (
            "A chave OpenAI configurada parece inválida. "
            "Verifique OPENAI_API_KEY no ambiente seguro do Render."
        )
    if isinstance(exc, TimeoutError) or any(fragment in error for fragment in ("timeout", "timed out", "deadline exceeded")):
        return 504, "O provedor demorou a responder. Não foi possível confirmar a geração; seu rascunho foi mantido."
    if "model_not_found" in error or ("model" in error and "does not exist" in error):
        return 503, "O modelo de texto configurado não está disponível para esta conta. Confira a configuração no servidor."
    return 502, (
        "Não foi possível gerar o texto com IA agora. "
        "Tente novamente em alguns instantes."
    )


@router.post("/ai/generate-text")
async def generate_text_with_ai(
    request: AITextGenerateRequest,
    _user: dict = Depends(require_auth),
):
    """Return an HTML text proposal for the Editor without saving the course or retrying the provider."""

    api_key, model = _text_generation_credentials()
    prompt_text = request.prompt.strip()
    if len(prompt_text) < 3:
        raise HTTPException(
            status_code=400,
            detail="Descreva o texto que deseja gerar com pelo menos 3 caracteres.",
        )
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail=(
                "A geração de texto ainda não possui uma chave OpenAI "
                "configurada. Cadastre OPENAI_API_KEY no backend do Render."
            ),
        )
    
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
        
        # System message for text generation
        system_message = """Você é um assistente especializado em criar conteúdo educacional formatado em HTML.

Regras:
1. SEMPRE responda em português brasileiro
2. Use tags HTML para formatação: <h1>, <h2>, <h3>, <p>, <strong>, <em>, <ul>, <ol>, <li>, <table>, <tr>, <td>, <th>
3. Crie conteúdo bem estruturado com títulos, parágrafos e listas quando apropriado
4. Use tabelas para dados comparativos ou estruturados
5. Seja conciso mas informativo
6. NÃO inclua tags <html>, <head> ou <body> - apenas o conteúdo interno
7. NÃO use markdown, apenas HTML puro

Exemplo de resposta formatada:
<h2>Título do Tópico</h2>
<p>Parágrafo introdutório explicando o conceito.</p>
<h3>Subtópico</h3>
<ul>
  <li><strong>Item 1:</strong> Descrição do item</li>
  <li><strong>Item 2:</strong> Descrição do item</li>
</ul>"""

        # Initialize chat with GPT-4o
        chat = LlmChat(
            api_key=api_key,
            session_id=f"text-gen-{uuid.uuid4()}",
            system_message=system_message
        ).with_model("openai", model).with_params(timeout=45, num_retries=0, max_retries=0)
        
        # Build the prompt
        full_prompt = f"Gere conteúdo formatado sobre: {prompt_text}"
        if request.context:
            full_prompt += f"\n\nContexto adicional: {request.context}"
        
        # Send message and get response
        user_message = UserMessage(text=full_prompt)
        response = _clean_generated_html(await chat.send_message(user_message))
        if not response:
            raise RuntimeError("empty response from OpenAI")
        
        logger.info("Editor AI text generation completed")
        
        return {
            "success": True,
            "content": response,
            "format": request.format
        }
        
    except HTTPException:
        raise
    except ImportError:
        logger.error("emergentintegrations library not installed")
        raise HTTPException(
            status_code=500,
            detail="A integração de IA não está disponível no servidor.",
        )
    except Exception as e:
        status_code, detail = _friendly_text_generation_error(e)
        logger.warning("Editor AI text generation failed: %s (status %s)", type(e).__name__, status_code)
        raise HTTPException(status_code=status_code, detail=detail)


# AI Image Generation Endpoint
class AIImageGenerateRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    size: Literal["1024x1024", "1792x1024", "1024x1792"] = "1024x1024"
    projectId: Optional[str] = Field(default=None, max_length=100)

@router.post("/ai/generate-image")
async def generate_image_with_ai(request: AIImageGenerateRequest, user: dict = Depends(require_auth)):
    """Prepare one 1K Editor image preview with gemini-3-pro-image, without automatic retries or course writes."""
    from PIL import Image

    if request.projectId:
        await load_authorized_project(request.projectId, user)

    aspect_ratio = {"1024x1024": "1:1", "1792x1024": "16:9", "1024x1792": "9:16"}[request.size]
    try:
        raw_image_data = await generate_editor_image(request.prompt, aspect_ratio=aspect_ratio)
    except EditorImageError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None

    try:
        # Optimize the image - convert to JPEG with compression
        original_image = Image.open(io.BytesIO(raw_image_data))
        
        # Convert RGBA to RGB if necessary (JPEG doesn't support transparency)
        if original_image.mode in ('RGBA', 'LA', 'P'):
            # Create white background
            background = Image.new('RGB', original_image.size, (255, 255, 255))
            if original_image.mode == 'P':
                original_image = original_image.convert('RGBA')
            background.paste(original_image, mask=original_image.split()[-1] if original_image.mode == 'RGBA' else None)
            original_image = background
        elif original_image.mode != 'RGB':
            original_image = original_image.convert('RGB')
        
        # Resize if image is too large (max 1200px on longest side for web)
        max_size = 1200
        if max(original_image.size) > max_size:
            ratio = max_size / max(original_image.size)
            new_size = (int(original_image.width * ratio), int(original_image.height * ratio))
            original_image = original_image.resize(new_size, Image.Resampling.LANCZOS)
            logger.info(f"Resized image from original to {new_size}")
        
        # Save as optimized JPEG
        optimized_buffer = io.BytesIO()
        original_image.save(optimized_buffer, format='JPEG', quality=80, optimize=True)
        optimized_data = optimized_buffer.getvalue()
        
        # Log size comparison
        original_size = len(raw_image_data)
        optimized_size = len(optimized_data)
        compression_ratio = (1 - optimized_size / original_size) * 100
        logger.info(f"Image optimized: {original_size/1024:.1f}KB -> {optimized_size/1024:.1f}KB ({compression_ratio:.1f}% reduction)")
        
        # Convert to base64
        image_base64 = base64.b64encode(optimized_data).decode('utf-8')
        
        image_filename = f"{uuid.uuid4()}.jpg"
        persisted = False
        try:
            await db.project_assets.update_one(
                {"project_id": "global", "filename": image_filename},
                {"$set": {
                    "project_id": "global",
                    "filename": image_filename,
                    "content_type": "image/jpeg",
                    "data": optimized_data,
                    "editor_user_id": user.get("user_id"),
                    "editor_company_id": user.get("companyId") or "",
                    "editor_project_id": request.projectId,
                }},
                upsert=True
            )
            persisted = True
            logger.info(f"AI image persisted to MongoDB: {image_filename}")
        except Exception as error:
            logger.warning("Could not persist Editor image (%s); returned embedded copy only", type(error).__name__)
        if persisted:
            try:
                cache_global_asset(STORAGE_DIR / "assets" / image_filename, optimized_data)
            except OSError:
                pass
        
        return {
            "success": True,
            "imageUrl": f"/api/assets/{image_filename}" if persisted else None,
            "assetId": image_filename if persisted else None,
            "imageBase64": f"data:image/jpeg;base64,{image_base64}",
        }
        
    except Exception as error:
        logger.error("Could not prepare Editor image preview (%s)", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="Não foi possível preparar a prévia. O pedido não foi repetido.",
        ) from None


class SavedEditorImageSource(BaseModel):
    projectId: str = Field(min_length=1, max_length=100)
    slideId: str = Field(min_length=1, max_length=100)
    elementId: str = Field(min_length=1, max_length=100)


class EditorImageGalleryRequest(BaseModel):
    prompt: str = Field(default="", max_length=4000)
    savedSource: Optional[SavedEditorImageSource] = None


async def _authorized_saved_image(filename: str, source: SavedEditorImageSource, user: dict):
    """Prove the asset is already in the specified stored HTML block."""
    from urllib.parse import urlsplit
    from bs4 import BeautifulSoup

    project = await load_authorized_project(source.projectId, user)
    if not has_role(user, "super_admin") and project.get("userId") != user.get("user_id"):
        raise HTTPException(404, "Imagem indisponível para a Galeria.")
    slide = next((s for s in (project.get("course") or {}).get("slides", [])
                  if s.get("id") == source.slideId), {})
    element = next((e for e in slide.get("elements", []) if e.get("id") == source.elementId), {})
    html = element.get("htmlContent")
    if element.get("type") != "html" or not isinstance(html, str):
        raise HTTPException(404, "Imagem indisponível para a Galeria.")
    for image in BeautifulSoup(html, "html.parser").find_all("img", src=True):
        try:
            src = urlsplit(image["src"])
        except ValueError:
            continue
        trusted_origin = (not src.scheme and not src.netloc) or (
            src.scheme == "https" and src.netloc in {
                "scormify-app.onrender.com", "scormify-completo.onrender.com",
            }
        )
        if trusted_origin and src.path == f"/api/assets/{filename}":
            return project, (image.get("alt") or "")[:4000]
    raise HTTPException(404, "Imagem indisponível para a Galeria.")


@router.post("/ai/images/{filename}/gallery")
async def add_editor_image_to_gallery(
    filename: str, data: EditorImageGalleryRequest, user: dict = Depends(require_auth)
):
    """Reuse a durable Editor image, including from a verified saved block; no provider calls."""
    import re
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\.jpg", filename):
        raise HTTPException(404, "Imagem indisponível para a Galeria.")
    owner = user.get("user_id")
    if not owner:
        raise HTTPException(401, "Sessão inválida.")
    query = {"project_id": "global", "filename": filename}
    asset = await db.project_assets.find_one(
        {**query, "editor_user_id": owner},
        {"_id": 0, "data": 1, "editor_company_id": 1, "editor_project_id": 1},
    )
    saved_project = None
    prompt = data.prompt.strip()
    if not asset and data.savedSource:
        saved_project, prompt = await _authorized_saved_image(filename, data.savedSource, user)
        asset = await db.project_assets.find_one(
            {**query, "editor_user_id": {"$exists": False}}, {"_id": 0, "data": 1}
        )
    if not asset or not decode_global_asset(filename, asset.get("data")):
        raise HTTPException(404, "Imagem indisponível para a Galeria.")
    project_id = data.savedSource.projectId if saved_project is not None else asset.get("editor_project_id")
    if project_id:
        project = saved_project if saved_project is not None else await load_authorized_project(project_id, user)
        company = project.get("companyId") or ""
        project_name = project.get("name") or ""
    else:
        company = user.get("companyId") or ""
        if company != (asset.get("editor_company_id") or ""):
            raise HTTPException(404, "Imagem indisponível para a Galeria.")
        project_name = ""
    gallery_id = f"editor-image:{project_id}:{filename}" if saved_project is not None else f"editor-image:{filename}"
    await db.image_gallery.update_one({"_id": gallery_id}, {"$setOnInsert": {
        "id": gallery_id,
        "imageUrl": f"/api/assets/{filename}",
        "prompt": prompt,
        "keywords": prompt[:180],
        "projectId": project_id or "",
        "projectName": project_name,
        "userId": owner,
        "companyId": company,
        "createdAt": now_utc().isoformat(),
    }}, upsert=True)
    return {"saved": True, "id": gallery_id}


@router.post("/migrate-asset-urls")
async def migrate_asset_urls():
    """
    Migrate all absolute asset URLs to relative URLs in the database.
    This fixes issues when the domain changes between sessions (e.g., after a fork).
    Handles both global (/api/assets/) and project-specific (/api/projects/{id}/assets/) URLs.
    Also normalizes image element src attributes.
    """
    import re
    
    migrated_count = 0
    projects = await db.projects.find({}).to_list(1000)
    
    for project in projects:
        updated = False
        course = project.get('course', {})
        slides = course.get('slides', [])
        
        for slide in slides:
            elements = slide.get('elements', [])
            for element in elements:
                # Fix HTML elements with embedded image URLs
                if element.get('type') == 'html' and element.get('htmlContent'):
                    html_content = element['htmlContent']
                    
                    # Strip domain from /api/assets/ URLs
                    new_content = re.sub(
                        r'https?://[^/\s"\']+/api/assets/',
                        '/api/assets/',
                        html_content
                    )
                    # Strip domain from /api/projects/ URLs
                    new_content = re.sub(
                        r'https?://[^/\s"\']+/api/projects/',
                        '/api/projects/',
                        new_content
                    )
                    
                    if new_content != html_content:
                        element['htmlContent'] = new_content
                        updated = True
                        migrated_count += 1
                
                # Fix image element src attributes
                src = element.get('src', '')
                if src and src.startswith('http') and '/api/' in src:
                    new_src = re.sub(r'https?://[^/\s"\']+(/api/.*)', r'\1', src)
                    if new_src != src:
                        element['src'] = new_src
                        updated = True
                        migrated_count += 1
            
            # Fix slide background images
            bg = slide.get('backgroundImage', '')
            if bg and bg.startswith('http') and '/api/' in bg:
                new_bg = re.sub(r'https?://[^/\s"\']+(/api/.*)', r'\1', bg)
                if new_bg != bg:
                    slide['backgroundImage'] = new_bg
                    updated = True
                    migrated_count += 1
        
        if updated:
            await db.projects.update_one(
                {'id': project['id']},
                {'$set': {'course': course}}
            )
            logger.info(f"Migrated {migrated_count} URLs in project {project.get('name', project['id'])}")
    
    return {
        "success": True,
        "message": f"Migrated {migrated_count} elements with asset URLs",
        "migrated_count": migrated_count
    }


# ============================================
# Quiz Generator Endpoints
