"""HeyGen avatar video generation routes"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
import httpx
import asyncio
import os
import uuid
import json
import logging
from services.heygen_api import request as heygen_v3_request
from services.heygen_avatar_previews import AvatarPreviewLookup

from routes.deps import (
    db, now_utc, HEYGEN_API_KEY, HEYGEN_BASE_URL, HEYGEN_HEADERS,
    heygen_credits_cache, heygen_avatars_cache, heygen_sse_subscribers,
    PROJECTS_DIR, STORAGE_DIR, get_project_by_id
)
from routes.auth import require_agent_access, get_current_user, require_auth
import base64
import re

logger = logging.getLogger("server")

router = APIRouter(tags=["HeyGen"])
_avatar_preview_lookup = AvatarPreviewLookup()


@router.post('/heygen/video-quiz/build')
async def build_interactive_video(request: Request):
    if not await get_current_user(request):
        raise HTTPException(401, 'Autenticação necessária.')
    from services.video_quiz import build_video_quiz
    try:
        config, document = build_video_quiz(await request.json())
        return {'config': config, 'htmlContent': document}
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc))


@router.post('/heygen/video-quiz/plan')
async def plan_interactive_video(request: Request):
    await require_agent_access(request)
    from services.video_quiz import plan_video_questions
    body = await request.json()
    context = body.get('context', '')
    if not isinstance(context, str) or not 40 <= len(context.strip()) <= 16000:
        raise HTTPException(422, 'Informe o roteiro do vídeo (40 a 16000 caracteres).')
    try:
        return {'checkpoints': await plan_video_questions(context)}
    except ValueError as exc:
        raise HTTPException(422, str(exc))


# ── HeyGen request helpers ────────────────────────────────────────────
# HeyGen sits behind Cloudflare. WAF intermittently returns generic
# nginx-style 403 to our K8s egress IPs even when the API key is valid.
# Empirically, a single retry after a short delay (with the same headers,
# different connection) succeeds the vast majority of the time.
async def heygen_request(
    method: str, url: str, *,
    headers: dict = None, json_body: dict = None,
    timeout: float = 30.0, max_attempts: int = 3,
) -> httpx.Response:
    """HeyGen-specific HTTP client with backoff retries on transient
    Cloudflare 403 / 429 / 5xx. Returns the last response (caller still
    inspects status_code). Logs each retry for production diagnostics."""
    last_resp = None
    delay = 0.5
    final_headers = {**HEYGEN_HEADERS, **(headers or {})}
    for attempt in range(1, max_attempts + 1):
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                req_kwargs = {"headers": final_headers}
                if json_body is not None:
                    req_kwargs["json"] = json_body
                # A mutation is submitted once: a timeout must not create a
                # duplicate paid video. V3 also receives an idempotency key.
                last_resp = await heygen_v3_request(client, method, url, **req_kwargs)
            except httpx.RequestError as e:
                logger.warning(
                    "heygen_request network error attempt=%d url=%s err=%s",
                    attempt, url, repr(e),
                )
                if method != 'GET' or attempt == max_attempts:
                    raise
                await asyncio.sleep(delay)
                delay *= 2
                continue
        # Retry on transient WAF / rate-limit / server errors. 401 stays
        # final (means the api key is genuinely invalid). 4xx other than
        # 403/429 also stays final to surface validation errors fast.
        retryable = method == 'GET' and (last_resp.status_code in (403, 429) or last_resp.status_code >= 500)
        if not retryable or attempt == max_attempts:
            if last_resp.status_code != 200:
                logger.warning(
                    "heygen_request final status=%d attempts=%d url=%s body=%s",
                    last_resp.status_code, attempt, url,
                    (last_resp.text or "")[:300],
                )
            return last_resp
        logger.info(
            "heygen_request retrying status=%d attempt=%d/%d url=%s",
            last_resp.status_code, attempt, max_attempts, url,
        )
        await asyncio.sleep(delay)
        delay *= 2
    return last_resp


async def _refresh_heygen_avatars_cache(*, sync_timeout: float = 90.0) -> bool:
    """Fetch /v2/avatars from HeyGen with a long timeout, update the RAM
    cache and persist to MongoDB. Returns True on success.

    The HeyGen `/v2/avatars` endpoint can take ~60s+ to respond (large
    payload + Cloudflare on the way). Browsers/gateways won't wait that
    long, so this runs:
      - Once on server startup (background task)
      - Periodically (every 30 min) via background task
      - On-demand when cache is stale AND we serve stale to the user

    Persisting to Mongo lets us survive pod restarts without a 60s+ cold
    request on the user's first call.
    """
    if not HEYGEN_API_KEY:
        return False
    try:
        async with httpx.AsyncClient(timeout=sync_timeout) as client:
            response = await heygen_v3_request(client, 'GET',
                f"{HEYGEN_BASE_URL}/v2/avatars",
                headers=HEYGEN_HEADERS,
            )
            if response.status_code != 200:
                logger.warning(
                    "Background HeyGen avatars refresh got status=%d body=%s",
                    response.status_code, response.text[:200],
                )
                return False
            data = response.json()
            raw_avatars = data.get("data", {}).get("avatars", [])
            heygen_avatars_cache["data"] = raw_avatars
            heygen_avatars_cache["timestamp"] = datetime.now(timezone.utc)
            logger.info(
                "Background HeyGen avatars refresh OK: %d avatars cached",
                len(raw_avatars),
            )
            # Persist to MongoDB so the cache survives pod restarts.
            if db is not None:
                try:
                    await db.heygen_cache.update_one(
                        {"_id": "avatars"},
                        {"$set": {
                            "data": raw_avatars,
                            "timestamp": heygen_avatars_cache["timestamp"].isoformat(),
                            "count": len(raw_avatars),
                        }},
                        upsert=True,
                    )
                except Exception as db_exc:
                    logger.warning(f"Failed to persist HeyGen avatars cache to DB: {db_exc}")
            return True
    except Exception as e:
        logger.warning(f"Background HeyGen avatars refresh failed: {type(e).__name__}: {e!r}")
        return False


async def _load_heygen_avatars_cache_from_db() -> bool:
    """If RAM cache is empty, try to seed it from MongoDB. Returns True if
    we loaded something usable."""
    if heygen_avatars_cache["data"] is not None:
        return True
    if db is None:
        return False
    try:
        doc = await db.heygen_cache.find_one({"_id": "avatars"})
        if not doc or not doc.get("data"):
            return False
        heygen_avatars_cache["data"] = doc["data"]
        ts_str = doc.get("timestamp")
        if ts_str:
            try:
                heygen_avatars_cache["timestamp"] = datetime.fromisoformat(ts_str)
            except Exception:
                heygen_avatars_cache["timestamp"] = datetime.now(timezone.utc)
        else:
            heygen_avatars_cache["timestamp"] = datetime.now(timezone.utc)
        logger.info(
            "Loaded HeyGen avatars cache from DB: %d avatars (ts=%s)",
            len(doc["data"]), ts_str,
        )
        return True
    except Exception as e:
        logger.warning(f"Failed to load HeyGen avatars cache from DB: {e}")
        return False


@router.get("/heygen/avatars")
async def list_heygen_avatars(limit: int = 200, gender: Optional[str] = None, force_refresh: bool = False):
    """List available HeyGen avatars with optional gender filter.

    The HeyGen `/v2/avatars` endpoint is large (~500KB) and takes ~60s+ to
    respond — that exceeds the 60s gateway timeout, surfacing as 502/500 on
    the frontend ("Error loading HeyGen data").

    Mitigations:
      1. **In-memory + MongoDB cache** of the raw avatar list (TTL 30 min).
         Subsequent calls — including different gender filters — are served
         instantly from cache.
      2. **Background refresh on startup + periodic** keeps the cache warm
         even if HeyGen is slow, so end users never wait for the upstream.
      3. **Stale-while-revalidate**: if cache is older than TTL we still
         return it and trigger a background refresh; we only block on a
         live fetch when there is no cached data at all (cold pod after a
         long outage).
      4. **Tight on-demand budget** (1 attempt × 22s) if a live fetch is
         truly needed, well under the 60s gateway cap.
    """
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")

    # 1. Seed from DB if RAM cache is empty (handles pod restarts)
    if heygen_avatars_cache["data"] is None:
        await _load_heygen_avatars_cache_from_db()

    cached_avatars: Optional[List[Dict[str, Any]]] = None
    cache_is_fresh = False
    if heygen_avatars_cache["data"] is not None and heygen_avatars_cache["timestamp"] is not None:
        cache_age = (datetime.now(timezone.utc) - heygen_avatars_cache["timestamp"]).total_seconds()
        if cache_age < heygen_avatars_cache["ttl"]:
            cache_is_fresh = True
        cached_avatars = heygen_avatars_cache["data"]
        logger.info(
            "HeyGen avatars cache HIT (age: %.1fs, fresh=%s, count=%d, force_refresh=%s)",
            cache_age, cache_is_fresh, len(cached_avatars), force_refresh,
        )

    raw_avatars: Optional[List[Dict[str, Any]]] = cached_avatars

    # 2. If user explicitly forced refresh OR no cache at all, do a live fetch
    must_block_on_fetch = force_refresh or raw_avatars is None
    served_stale = False

    if not cache_is_fresh and not force_refresh and raw_avatars is not None:
        # Stale-while-revalidate: serve stale, refresh in background
        asyncio.create_task(_refresh_heygen_avatars_cache())

    if must_block_on_fetch:
        try:
            response = await heygen_request(
                "GET", f"{HEYGEN_BASE_URL}/v2/avatars",
                timeout=22.0, max_attempts=1,
            )
            if response.status_code == 200:
                data = response.json()
                raw_avatars = data.get("data", {}).get("avatars", [])
                heygen_avatars_cache["data"] = raw_avatars
                heygen_avatars_cache["timestamp"] = datetime.now(timezone.utc)
                logger.info(f"Refreshed HeyGen avatars cache ({len(raw_avatars)} avatars)")
                # Persist async (best effort)
                if db is not None:
                    try:
                        await db.heygen_cache.update_one(
                            {"_id": "avatars"},
                            {"$set": {
                                "data": raw_avatars,
                                "timestamp": heygen_avatars_cache["timestamp"].isoformat(),
                                "count": len(raw_avatars),
                            }},
                            upsert=True,
                        )
                    except Exception as db_exc:
                        logger.warning(f"Failed to persist HeyGen avatars cache to DB: {db_exc}")
            else:
                logger.error(f"HeyGen avatars error: {response.status_code} - {response.text[:200]}")
                if cached_avatars is not None:
                    raw_avatars = cached_avatars
                    served_stale = True
                    logger.warning("Serving STALE HeyGen avatars cache after upstream %d", response.status_code)
                else:
                    raise HTTPException(status_code=response.status_code, detail="Failed to fetch avatars from HeyGen")
        except HTTPException:
            raise
        except (httpx.RequestError, Exception) as e:
            if cached_avatars is not None:
                raw_avatars = cached_avatars
                served_stale = True
                logger.warning(f"Serving STALE HeyGen avatars cache after network error: {type(e).__name__}: {e!r}")
                # Kick off a background refresh so we eventually self-heal
                asyncio.create_task(_refresh_heygen_avatars_cache())
            else:
                logger.error(f"HeyGen request error: {type(e).__name__}: {e!r}")
                # No cache at all + upstream is slow → trigger a background
                # warm-up so subsequent requests will succeed. Return 503 with
                # a friendly message instead of letting the gateway 502.
                asyncio.create_task(_refresh_heygen_avatars_cache())
                raise HTTPException(
                    status_code=503,
                    detail="HeyGen avatar catalog is warming up. Please try again in ~1 minute.",
                )

    avatars = list(raw_avatars or [])

    # Filter by gender if specified
    if gender and gender.lower() != 'all':
        avatars = [a for a in avatars if a.get("gender", "").lower() == gender.lower()]

    # Format avatars for frontend
    formatted_avatars = []
    for avatar in avatars[:limit]:
        formatted_avatars.append({
            "avatar_id": avatar.get("avatar_id"),
            "avatar_name": avatar.get("avatar_name"),
            "preview_image_url": avatar.get("preview_image_url"),
            "preview_video_url": avatar.get("preview_video_url"),
            "gender": avatar.get("gender"),
        })

    # Get unique genders for filter options (from the FULL list, not filtered)
    all_genders = list(set(a.get("gender", "unknown") for a in (raw_avatars or []) if a.get("gender")))

    return {
        "avatars": formatted_avatars,
        "total": len(avatars),
        "available_genders": sorted(all_genders),
        "cached": cached_avatars is not None and not force_refresh,
        "stale": served_stale,
    }

@router.get("/heygen/avatars/{avatar_id}/thumbnail", dependencies=[Depends(require_auth)])
async def refresh_heygen_avatar_thumbnail(avatar_id: str, response: Response):
    """Refresh the selected catalog look's thumbnail URL without generating media."""
    response.headers["Cache-Control"] = "private, no-store"
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", avatar_id):
        raise HTTPException(status_code=404, detail="Avatar fora do catálogo.")
    avatar = next((
        item for item in (heygen_avatars_cache.get("data") or [])
        if item.get("avatar_id") == avatar_id
    ), None)
    if avatar is None:
        raise HTTPException(status_code=404, detail="Avatar fora do catálogo.")
    original = avatar.get("preview_image_url")
    preview = await _avatar_preview_lookup.refresh(
        HEYGEN_BASE_URL, HEYGEN_HEADERS, avatar_id, original if isinstance(original, str) else None
    ) if HEYGEN_API_KEY else None
    return {"preview_image_url": preview}


@router.get("/heygen/voices")
async def list_heygen_voices(language: Optional[str] = None, gender: Optional[str] = None):
    """List available HeyGen voices with optional language and gender filters"""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as http_client:
            response = await heygen_v3_request(http_client, 'GET',
                f"{HEYGEN_BASE_URL}/v2/voices",
                headers=HEYGEN_HEADERS, catalog_cache=True,
            )
            
            if response.status_code != 200:
                logger.error(f"HeyGen voices error: {response.status_code} - {response.text}")
                raise HTTPException(status_code=response.status_code, detail="Failed to fetch voices from HeyGen")
            
            data = response.json()
            all_voices = data.get("data", {}).get("voices", [])
            voices = all_voices.copy()
            
            # Filter by language if specified
            if language and language.lower() != 'all':
                # Support specific language codes like "pt-BR", "pt-PT", "en-US"
                if '-' in language:
                    # Exact match for language code
                    voices = [v for v in voices if v.get("language", "").lower() in (language.lower(), language.lower().split('-')[0])]
                else:
                    # Partial match (e.g., "portuguese" matches "Portuguese (Brazil)")
                    language_alias = {'portuguese':'pt','português':'pt','portugues':'pt'}.get(language.lower(), language.lower())
                    voices = [v for v in voices if language.lower() in v.get("language", "").lower() or v.get('language','').lower().split('-')[0] == language_alias]
            
            # Filter by gender if specified
            if gender and gender.lower() != 'all':
                voices = [v for v in voices if v.get("gender", "").lower() == gender.lower()]
            
            # Format voices for frontend
            formatted_voices = []
            for voice in voices:
                lang = voice.get("language", "")
                voice_name = voice.get("name", "")
                # Determine language code and country
                lang_code = voice.get('language_code') or (lang if re.fullmatch(r'[a-z]{2}(?:-[A-Za-z]{2})?', lang) else '')
                country_flag = ""
                
                # Check if Portuguese and determine variant
                if "portuguese" in lang.lower():
                    # Check voice name for Brazil indicators
                    if "brazil" in voice_name.lower() or "brasil" in voice_name.lower():
                        lang_code = "pt-BR"
                        country_flag = "🇧🇷"
                    elif "portugal" in voice_name.lower():
                        lang_code = "pt-PT"
                        country_flag = "🇵🇹"
                    else:
                        # Default Portuguese to Brazil (most common in LatAm)
                        lang_code = "pt"
                        country_flag = "🇧🇷"
                elif "brazil" in lang.lower() or "brasileiro" in lang.lower():
                    lang_code = "pt-BR"
                    country_flag = "🇧🇷"
                elif "portugal" in lang.lower() or "português" in lang.lower():
                    lang_code = "pt-PT"
                    country_flag = "🇵🇹"
                elif "english" in lang.lower():
                    if "us" in lang.lower() or "american" in lang.lower():
                        lang_code = "en-US"
                        country_flag = "🇺🇸"
                    elif "uk" in lang.lower() or "british" in lang.lower():
                        lang_code = "en-GB"
                        country_flag = "🇬🇧"
                    else:
                        lang_code = "en"
                        country_flag = "🇺🇸"
                elif "spanish" in lang.lower() or "español" in lang.lower():
                    lang_code = "es"
                    country_flag = "🇪🇸"
                elif "french" in lang.lower():
                    lang_code = "fr"
                    country_flag = "🇫🇷"
                elif "german" in lang.lower():
                    lang_code = "de"
                    country_flag = "🇩🇪"
                elif "italian" in lang.lower():
                    lang_code = "it"
                    country_flag = "🇮🇹"
                
                formatted_voices.append({
                    "voice_id": voice.get("voice_id"),
                    "name": voice_name,
                    "language": lang,
                    "language_code": lang_code,
                    "country_flag": country_flag,
                    "gender": voice.get("gender"),
                    "preview_audio": voice.get("preview_audio"),
                    "support_pause": voice.get("support_pause", False),
                })
            
            # Get unique languages for filter options
            language_options = []
            seen_languages = set()
            for v in all_voices:
                lang = v.get("language", "")
                if lang and lang not in seen_languages:
                    seen_languages.add(lang)
                    # Create a simplified label
                    if lang.lower() == 'pt':
                        language_options.append({"value": lang, "label": "Português — variante não informada", "code": "pt"})
                    elif lang.lower() == 'pt-br' or "brazil" in lang.lower():
                        language_options.append({"value": lang, "label": "🇧🇷 Português (Brasil)", "code": "pt-BR"})
                    elif lang.lower() == 'pt-pt' or "portugal" in lang.lower():
                        language_options.append({"value": lang, "label": "🇵🇹 Português (Portugal)", "code": "pt-PT"})
                    elif "english" in lang.lower():
                        if "us" in lang.lower() or "american" in lang.lower():
                            language_options.append({"value": lang, "label": "🇺🇸 English (US)", "code": "en-US"})
                        elif "uk" in lang.lower() or "british" in lang.lower():
                            language_options.append({"value": lang, "label": "🇬🇧 English (UK)", "code": "en-GB"})
                        else:
                            language_options.append({"value": lang, "label": "🇺🇸 English", "code": "en"})
                    elif "spanish" in lang.lower():
                        language_options.append({"value": lang, "label": "🇪🇸 Español", "code": "es"})
                    elif "french" in lang.lower():
                        language_options.append({"value": lang, "label": "🇫🇷 Français", "code": "fr"})
                    elif "german" in lang.lower():
                        language_options.append({"value": lang, "label": "🇩🇪 Deutsch", "code": "de"})
                    elif "italian" in lang.lower():
                        language_options.append({"value": lang, "label": "🇮🇹 Italiano", "code": "it"})
                    else:
                        language_options.append({"value": lang, "label": lang, "code": ""})
            
            # Sort by label
            language_options.sort(key=lambda x: x["label"])
            
            # Get unique genders
            available_genders = list(set(v.get("gender", "unknown") for v in all_voices if v.get("gender")))
            
            return {
                "voices": formatted_voices,
                "total": len(voices),
                "available_languages": language_options,
                "available_genders": sorted(available_genders)
            }
    except httpx.RequestError as e:
        logger.error(f"HeyGen request error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to HeyGen: {str(e)}")


class TestCombinationRequest(BaseModel):
    avatar_id: str
    voice_id: str

@router.post("/heygen/test-combination")
async def test_avatar_voice_combination(request: TestCombinationRequest):
    """Generate a short test video to preview avatar + voice combination"""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")

    test_script = "Olá! Esta é uma prévia da minha voz e aparência. Espero que goste da combinação!"

    try:
        payload = {
            "video_inputs": [
                {
                    "character": {
                        "type": "avatar",
                        "avatar_id": request.avatar_id,
                        "avatar_style": "normal"
                    },
                    "voice": {
                        "type": "text",
                        "input_text": test_script,
                        "voice_id": request.voice_id
                    }
                }
            ],
            "dimension": {"width": 1280, "height": 720},
            "title": "Test Combination Preview"
        }

        response = await heygen_request(
            "POST", f"{HEYGEN_BASE_URL}/v2/video/generate",
            json_body=payload, timeout=60.0,
        )

        if response.status_code != 200:
            error_data = response.json() if response.text else {}
            error_msg = error_data.get("error", {}).get("message", response.text[:200])
            raise HTTPException(status_code=response.status_code, detail=f"HeyGen error: {error_msg}")

        data = response.json()
        video_id = data.get("data", {}).get("video_id")
        if not video_id:
            raise HTTPException(status_code=500, detail="No video ID returned from HeyGen")

        await db.heygen_videos.insert_one({
            "video_id": video_id,
            "avatar_id": request.avatar_id,
            "voice_id": request.voice_id,
            "script": test_script,
            "title": "Test Combination Preview",
            "status": "processing",
            "is_test": True,
            "created_at": now_utc()
        })

        return {"video_id": video_id, "status": "processing"}
    except httpx.RequestError as e:
        logger.error(f"HeyGen test-combination error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to HeyGen: {str(e)}")



class HeyGenVideoRequest(BaseModel):
    avatar_id: str
    voice_id: str
    script: str
    title: Optional[str] = "Generated Video"
    aspect_ratio: Optional[str] = "16:9"
    transparent_background: Optional[bool] = True  # Default to transparent
    project_id: Optional[str] = None  # Associate video with a project

@router.post("/heygen/generate-video")
async def generate_heygen_video(request: HeyGenVideoRequest):
    """Generate a video using HeyGen API"""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")
    
    if len(request.script) > 5000:
        raise HTTPException(status_code=400, detail="Script exceeds 5000 character limit")
    
    try:
        async with httpx.AsyncClient(timeout=60.0) as http_client:
            
            # For transparent background, try the WebM endpoint first (v1/video.webm)
            if request.transparent_background:
                payload = {
                    "avatar_pose_id": request.avatar_id,
                    "avatar_style": "normal",
                    "input_text": request.script,
                    "voice_id": request.voice_id,
                    "dimension": {
                        "width": 1280 if request.aspect_ratio == "16:9" else 720,
                        "height": 720 if request.aspect_ratio == "16:9" else 1280
                    }
                }
                
                response = await heygen_v3_request(http_client, 'POST',
                    f"{HEYGEN_BASE_URL}/v1/video.webm",
                    headers=HEYGEN_HEADERS,
                    json=payload
                )
                
                # If WebM endpoint fails, fall back to standard endpoint
                if response.status_code in (400, 422):
                    error_data = {}
                    try:
                        error_data = response.json()
                    except Exception:
                        pass
                    error_msg_raw = error_data.get("message", "") or str(error_data)
                    
                    # Any WebM failure falls back to standard v2 (voice/avatar incompatible, etc.)
                    logger.warning(f"WebM failed ({response.status_code}): {error_msg_raw[:200]}. Falling back to standard video")
                    request.transparent_background = False
            
            # Standard video (either requested or fallback from WebM)
            if not request.transparent_background:
                payload = {
                    "video_inputs": [
                        {
                            "character": {
                                "type": "avatar",
                                "avatar_id": request.avatar_id,
                                "avatar_style": "normal"
                            },
                            "voice": {
                                "type": "text",
                                "input_text": request.script,
                                "voice_id": request.voice_id
                            }
                        }
                    ],
                    "dimension": {
                        "width": 1280 if request.aspect_ratio == "16:9" else 720,
                        "height": 720 if request.aspect_ratio == "16:9" else 1280
                    },
                    "title": request.title
                }
                
                response = await heygen_v3_request(http_client, 'POST',
                    f"{HEYGEN_BASE_URL}/v2/video/generate",
                    headers=HEYGEN_HEADERS,
                    json=payload
                )
            
            if response.status_code != 200:
                logger.error(f"HeyGen generate error: {response.status_code} - {response.text}")
                error_data = response.json()
                error_msg = error_data.get("error", {}).get("message", "")
                if not error_msg:
                    error_msg = error_data.get("data", {}).get("error", {}).get("message", response.text)
                raise HTTPException(status_code=response.status_code, detail=f"HeyGen error: {error_msg}")
            
            data = response.json()
            video_id = data.get("data", {}).get("video_id")
            
            if not video_id:
                raise HTTPException(status_code=500, detail="No video ID returned from HeyGen")
            
            # Store video generation request in database
            await db.heygen_videos.insert_one({
                "video_id": video_id,
                "avatar_id": request.avatar_id,
                "voice_id": request.voice_id,
                "script": request.script,
                "title": request.title,
                "status": "processing",
                "transparent": request.transparent_background,
                "project_id": request.project_id,
                "created_at": now_utc()
            })
            
            return {
                "video_id": video_id,
                "status": "processing",
                "message": "Video generation started. Poll status endpoint for updates."
            }
    except httpx.RequestError as e:
        logger.error(f"HeyGen request error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to HeyGen: {str(e)}")

# AI Script Generation (lazy imports for fast startup)

class GenerateScriptRequest(BaseModel):
    topic: str
    style: Optional[str] = "educational"  # educational, conversational, formal, friendly
    duration: Optional[str] = "medium"  # short (30s), medium (1-2min), long (3-5min)
    language: Optional[str] = "português brasileiro"

@router.post("/ai/generate-script")
async def generate_ai_script(request: GenerateScriptRequest):
    """Generate a video script using AI"""
    from emergentintegrations.llm.chat import LlmChat, UserMessage
    emergent_key = os.environ.get('OPENAI_API_KEY', '').strip() or os.environ.get('EMERGENT_LLM_KEY', '').strip()
    
    if not emergent_key:
        raise HTTPException(status_code=500, detail="AI key not configured")
    
    # Define duration guidelines
    duration_guide = {
        "short": "30 segundos a 1 minuto (aproximadamente 75-150 palavras)",
        "medium": "1 a 2 minutos (aproximadamente 150-300 palavras)",
        "long": "3 a 5 minutos (aproximadamente 450-750 palavras)"
    }
    
    style_guide = {
        "educational": "tom educativo e didático, explicando conceitos de forma clara",
        "conversational": "tom conversacional e descontraído, como se estivesse falando com um amigo",
        "formal": "tom formal e profissional, adequado para ambientes corporativos",
        "friendly": "tom amigável e acolhedor, criando conexão com o espectador"
    }
    
    try:
        chat = LlmChat(
            api_key=emergent_key,
            session_id=f"script-gen-{uuid.uuid4()}",
            system_message=f"""Você é um roteirista profissional especializado em criar scripts para vídeos com avatares de IA.

Suas diretrizes:
1. Escreva em {request.language}
2. Use {style_guide.get(request.style, style_guide['educational'])}
3. O script deve ter {duration_guide.get(request.duration, duration_guide['medium'])}
4. Escreva de forma natural e fluida, como se fosse uma pessoa real falando
5. Use pausas naturais (vírgulas, pontos) para dar ritmo ao texto
6. Evite jargões técnicos complexos, a menos que sejam explicados
7. Comece com uma saudação ou gancho que prenda a atenção
8. Termine com uma conclusão clara ou call-to-action

IMPORTANTE: Retorne APENAS o script, sem títulos, numeração de cenas ou instruções de direção."""
        ).with_model("openai", "gpt-4o")
        
        user_message = UserMessage(
            text=f"Crie um script de vídeo sobre o seguinte tema:\n\n{request.topic}"
        )
        
        response = await chat.send_message(user_message)
        
        return {
            "script": response,
            "topic": request.topic,
            "style": request.style,
            "duration": request.duration,
            "language": request.language
        }
    except Exception as e:
        logger.error(f"AI script generation error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate script: {str(e)}")

class GenerateNarrationRequest(BaseModel):
    slide_content: Optional[str] = ""
    style: Optional[str] = "educational"
    language: Optional[str] = "português brasileiro"

@router.post("/projects/{project_id}/slides/{slide_id}/generate-narration")
async def generate_slide_narration(project_id: str, slide_id: str, request: GenerateNarrationRequest):
    """Generate 3 narration text options for a slide using Gemini 3 with vision (OCR for images)"""
    from emergentintegrations.llm.chat import LlmChat, UserMessage, FileContent
    emergent_key = os.environ.get('OPENAI_API_KEY', '').strip() or os.environ.get('EMERGENT_LLM_KEY', '').strip()
    if not emergent_key:
        raise HTTPException(status_code=500, detail="AI key not configured")

    project = await get_project_by_id(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    course = project.get('course', {})
    slides = course.get('slides', [])
    slide = next((s for s in slides if s.get('id') == slide_id), None)
    if not slide:
        raise HTTPException(status_code=404, detail="Slide not found")

    # Collect text content and images from the slide
    text_parts = []
    image_files = []  # list of FileContent for Gemini vision

    async def _load_image_for_vision(asset_url: str) -> bool:
        """Load image from disk or MongoDB fallback. Returns True if loaded."""
        nonlocal image_files
        try:
            img_data = None
            fname = None
            pid = project_id

            if asset_url.startswith('/api/projects/'):
                parts = asset_url.split('/assets/')
                if len(parts) != 2:
                    return False
                fname = parts[1]
                # Extract project_id from URL if different
                url_pid = asset_url.split('/api/projects/')[1].split('/')[0]
                if url_pid:
                    pid = url_pid
                local_path = PROJECTS_DIR / pid / "assets" / fname
                if local_path.exists():
                    img_data = local_path.read_bytes()
            elif asset_url.startswith('/api/assets/'):
                fname = asset_url.split('/api/assets/')[-1]
                local_path = STORAGE_DIR / "assets" / fname
                if local_path.exists():
                    img_data = local_path.read_bytes()
                pid = "global"
            else:
                return False

            # Fallback: load from MongoDB if not on disk
            if img_data is None and fname and db is not None:
                try:
                    from services.asset_store import retrieve_asset_async
                    data, _ = await retrieve_asset_async(db, pid, fname)
                    if data:
                        img_data = data
                        logger.info(f"Loaded image from MongoDB fallback for vision: {pid}/{fname}")
                except Exception as e:
                    logger.warning(f"MongoDB fallback failed for {pid}/{fname}: {e}")

            if img_data and len(img_data) > 100:
                ext = (fname or '').rsplit('.', 1)[-1].lower() if fname else 'png'
                mime = 'image/png' if ext == 'png' else 'image/jpeg' if ext in ('jpg', 'jpeg') else 'image/webp'
                image_files.append(FileContent(
                    content_type=mime,
                    file_content_base64=base64.b64encode(img_data).decode('utf-8')
                ))
                logger.info(f"Loaded image for vision: {fname}")
                return True
        except Exception as e:
            logger.warning(f"Failed to load image for vision ({asset_url}): {e}")
        return False

    # Check for backgroundImage (PPT-imported slides store full slide as image)
    bg_image = slide.get('backgroundImage', '')
    if bg_image and bg_image.startswith('/api/'):
        await _load_image_for_vision(bg_image)

    # Extract content from elements
    for element in slide.get('elements', []):
        el_type = element.get('type', '')
        # Check both 'content' and 'htmlContent' fields (htmlContent is used by rich text editor)
        raw_content = element.get('content') or element.get('htmlContent') or ''
        if el_type in ('text', 'html') and raw_content:
            # Extract text from HTML
            clean = re.sub(r'<[^>]+>', '', raw_content)
            if clean.strip():
                text_parts.append(clean.strip())
            # Also check for inline images in htmlContent (RTF editor embeds images)
            img_matches = re.findall(r'src="(/api/[^"]+)"', raw_content)
            for img_src in img_matches:
                await _load_image_for_vision(img_src)
        elif el_type == 'image' and element.get('src'):
            await _load_image_for_vision(element['src'])
        elif el_type == 'quiz':
            text_parts.append("[Quiz/Atividade interativa presente no slide]")
        elif el_type == 'video':
            text_parts.append("[Video presente no slide]")

    slide_text = "\n".join(text_parts) if text_parts else ""
    slide_title = slide.get('title', '')
    has_images = len(image_files) > 0
    
    # For PPT-imported slides: use extractedText and notes as additional context
    extracted_text = slide.get('extractedText', '') or ''
    slide_notes = slide.get('notes', '') or ''
    
    # Combine all available text sources
    if extracted_text and extracted_text not in slide_text:
        slide_text = (slide_text + "\n" + extracted_text).strip() if slide_text else extracted_text
    
    # Log what we're sending to the AI for debugging
    logger.info(f"Narration gen for slide {slide_id}: title='{slide_title[:40]}', text_len={len(slide_text)}, images={len(image_files)}, has_notes={bool(slide_notes)}, has_extractedText={bool(extracted_text)}")

    # Build rich course context (critical when slide-specific content is unavailable)
    course_title = course.get('metadata', {}).get('title', '') or project.get('name', '')
    course_desc = course.get('metadata', {}).get('description', '') or ''
    slide_index = next((i for i, s in enumerate(slides) if s.get('id') == slide_id), 0)
    total_slides_count = len(slides)
    
    # Get titles of nearby slides for structural context
    slide_titles_context = []
    for i, s in enumerate(slides):
        t = s.get('title', f'Slide {i+1}')
        marker = " <<<< SLIDE ATUAL" if s.get('id') == slide_id else ""
        slide_titles_context.append(f"  {i+1}. {t}{marker}")
    slides_structure = "\n".join(slide_titles_context)

    style_guide = {
        "educational": "educativo e didático, explicando conceitos de forma clara e objetiva",
        "conversational": "conversacional e descontraído, como se estivesse falando com um amigo",
        "formal": "formal e profissional, adequado para ambientes corporativos",
        "friendly": "amigável e acolhedor, criando conexão com o espectador"
    }

    try:
        system_msg = f"""Você é um especialista em criar textos de narração para slides de cursos e apresentações.

Suas diretrizes:
1. Escreva em {request.language}
2. Use tom {style_guide.get(request.style, style_guide['educational'])}
3. O texto deve ser adequado para narração em voz alta (TTS)
4. Escreva de forma natural, fluida e envolvente
5. Use pausas naturais (vírgulas, pontos) para dar ritmo
6. O texto deve complementar e explicar o conteúdo visual do slide
7. Cada opção deve ter entre 2 e 5 frases (ideal para 20-60 segundos de narração)
8. Cada opção deve ter uma abordagem ligeiramente diferente"""

        if has_images:
            system_msg += """
9. IMPORTANTE: Analise atentamente as imagens do slide. Leia todo o texto visível nas imagens (OCR).
10. Use o conteúdo visual e textual das imagens como base principal para a narração."""

        system_msg += """

FORMATO DE RESPOSTA OBRIGATÓRIO:
Retorne exatamente 3 opções, separadas por "---". Cada opção deve conter APENAS o texto de narração, sem numeração, títulos ou marcadores. Exemplo:

Texto da primeira opção aqui...
---
Texto da segunda opção aqui...
---
Texto da terceira opção aqui..."""

        chat = LlmChat(
            api_key=emergent_key,
            session_id=f"narration-gen-{uuid.uuid4()}",
            system_message=system_msg
        ).with_model("openai", os.environ.get("OPENAI_VISION_MODEL", "gpt-4o"))

        prompt = f"Crie 3 opções de texto de narração para o slide {slide_index + 1} de {total_slides_count} do curso:"
        
        # Always include course context
        if course_title:
            prompt += f"\n\nCURSO: {course_title}"
        if course_desc:
            prompt += f"\nDESCRIÇÃO DO CURSO: {course_desc}"
        
        # Include structure of all slides so AI knows the flow
        prompt += f"\n\nESTRUTURA DO CURSO ({total_slides_count} slides):\n{slides_structure}"
        
        prompt += f"\n\n--- CONTEÚDO DO SLIDE ATUAL (Slide {slide_index + 1}: {slide_title}) ---"
        
        if has_images:
            prompt += "\n\nAs imagens do slide estão anexadas. Leia ATENTAMENTE todo o texto visível nas imagens (OCR) e use como base da narração."
        if slide_text:
            prompt += f"\n\nTexto extraído do slide:\n{slide_text}"
        if slide_notes:
            prompt += f"\n\nNotas do apresentador:\n{slide_notes}"
        if request.slide_content:
            prompt += f"\n\nContexto adicional do usuário: {request.slide_content}"
        
        # When we have very little content, explicitly ask for specific narration
        if not slide_text and not has_images and not slide_notes:
            prompt += f"""

IMPORTANTE: Não foi possível carregar a imagem nem extrair texto deste slide.
Use o TÍTULO do slide "{slide_title}" e a POSIÇÃO no curso (slide {slide_index + 1} de {total_slides_count}) para criar uma narração ESPECÍFICA e CONTEXTUALIZADA.
- Se o título tem um tema claro, APROFUNDE nesse tema
- Considere o que veio antes e o que vem depois na estrutura do curso
- NÃO use frases genéricas como "Bem-vindos à nossa jornada" ou "Neste módulo vamos explorar"
- SEJA ESPECÍFICO sobre o conteúdo baseado no título e contexto do curso"""

        user_message = UserMessage(
            text=prompt,
            file_contents=image_files if image_files else None
        )
        response = await chat.send_message(user_message)

        # Parse the 3 options
        options = [opt.strip() for opt in response.split("---") if opt.strip()]

        # Ensure we have exactly 3 options
        if len(options) < 3:
            while len(options) < 3:
                options.append(options[-1] if options else "Narração não disponível.")
        options = options[:3]

        return {
            "options": options,
            "slide_id": slide_id,
            "style": request.style
        }
    except Exception as e:
        logger.error(f"AI narration generation error: {e}")
        raise HTTPException(status_code=500, detail=f"Falha ao gerar narração: {str(e)}")



@router.get("/heygen/video-status/{video_id}")
async def get_heygen_video_status(video_id: str):
    """Check the status of a HeyGen video generation"""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as http_client:
            response = await heygen_v3_request(http_client, 'GET',
                f"{HEYGEN_BASE_URL}/v1/video_status.get",
                headers=HEYGEN_HEADERS,
                params={"video_id": video_id}
            )
            
            if response.status_code != 200:
                logger.error(f"HeyGen status error: {response.status_code} - {response.text}")
                raise HTTPException(status_code=response.status_code, detail="Failed to get video status")
            
            data = response.json()
            video_data = data.get("data", {})
            
            status = video_data.get("status", "unknown")
            video_url = video_data.get("video_url")
            thumbnail_url = video_data.get("thumbnail_url")
            duration = video_data.get("duration")
            
            # Update database
            await db.heygen_videos.update_one(
                {"video_id": video_id},
                {"$set": {
                    "status": status,
                    "video_url": video_url,
                    "thumbnail_url": thumbnail_url,
                    "duration": duration,
                    "updated_at": now_utc()
                }}
            )
            
            return {
                "video_id": video_id,
                "status": status,
                "video_url": video_url,
                "thumbnail_url": thumbnail_url,
                "duration": duration
            }
    except httpx.RequestError as e:
        logger.error(f"HeyGen request error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to HeyGen: {str(e)}")

@router.get("/heygen/videos")
async def list_heygen_videos(project_id: Optional[str] = None):
    """List all generated HeyGen videos, optionally filtered by project"""
    query = {}
    if project_id:
        query["project_id"] = project_id
    
    videos = await db.heygen_videos.find(query).sort("created_at", -1).to_list(100)
    
    formatted_videos = []
    for video in videos:
        formatted_videos.append({
            "video_id": video.get("video_id"),
            "title": video.get("title"),
            "status": video.get("status"),
            "video_url": video.get("video_url"),
            "thumbnail_url": video.get("thumbnail_url"),
            "duration": video.get("duration"),
            "script": video.get("script"),
            "avatar_id": video.get("avatar_id"),
            "voice_id": video.get("voice_id"),
            "project_id": video.get("project_id"),
            "transparent": video.get("transparent"),
            "created_at": video.get("created_at").isoformat() if video.get("created_at") else None
        })
    
    return {"videos": formatted_videos}


@router.get("/heygen/videos/{video_id}/refresh")
async def refresh_heygen_video_status(video_id: str):
    """Refresh video status from HeyGen API and update database"""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as http_client:
            response = await heygen_v3_request(http_client, 'GET',
                f"{HEYGEN_BASE_URL}/v1/video_status.get?video_id={video_id}",
                headers=HEYGEN_HEADERS
            )
            
            if response.status_code != 200:
                logger.error(f"HeyGen status error: {response.status_code} - {response.text}")
                raise HTTPException(status_code=response.status_code, detail="Failed to fetch video status")
            
            data = response.json()
            video_data = data.get("data", {})
            status = video_data.get("status", "unknown")
            video_url = video_data.get("video_url")
            thumbnail_url = video_data.get("thumbnail_url")
            duration = video_data.get("duration")
            
            # Update database with fresh status
            update_data = {"status": status}
            if video_url:
                update_data["video_url"] = video_url
            if thumbnail_url:
                update_data["thumbnail_url"] = thumbnail_url
            if duration:
                update_data["duration"] = duration
            
            await db.heygen_videos.update_one(
                {"video_id": video_id},
                {"$set": update_data}
            )
            
            # Get full video data from database
            video_doc = await db.heygen_videos.find_one({"video_id": video_id})
            
            return {
                "video_id": video_id,
                "status": status,
                "video_url": video_url,
                "thumbnail_url": thumbnail_url,
                "duration": duration,
                "title": video_doc.get("title") if video_doc else None,
                "script": video_doc.get("script") if video_doc else None,
                "project_id": video_doc.get("project_id") if video_doc else None,
                "created_at": video_doc.get("created_at").isoformat() if video_doc and video_doc.get("created_at") else None
            }
    except httpx.RequestError as e:
        logger.error(f"HeyGen request error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to HeyGen: {str(e)}")


@router.delete("/heygen/videos/{video_id}")
async def delete_heygen_video(video_id: str):
    """Delete a video from the library (database only, not from HeyGen)"""
    # Check if video exists
    video_doc = await db.heygen_videos.find_one({"video_id": video_id})
    if not video_doc:
        raise HTTPException(status_code=404, detail="Video not found")
    
    # Delete from database
    result = await db.heygen_videos.delete_one({"video_id": video_id})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=500, detail="Failed to delete video")
    
    logger.info(f"Deleted video {video_id} from library")
    
    return {
        "message": "Video deleted successfully",
        "video_id": video_id
    }


# HeyGen Credits/Quota Check
@router.get("/heygen/credits")
async def get_heygen_credits(force_refresh: bool = False):
    """Check remaining HeyGen API credits/quota (with caching)"""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")
    
    # Check cache first (unless force refresh requested)
    if not force_refresh and heygen_credits_cache["data"] is not None:
        cache_age = (datetime.now(timezone.utc) - heygen_credits_cache["timestamp"]).total_seconds()
        if cache_age < heygen_credits_cache["ttl"]:
            logger.info(f"Returning cached HeyGen credits (age: {cache_age:.1f}s)")
            return heygen_credits_cache["data"]
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as http_client:
            response = await heygen_v3_request(http_client, 'GET',
                f"{HEYGEN_BASE_URL}/v2/user/remaining_quota",
                headers=HEYGEN_HEADERS
            )
            
            if response.status_code != 200:
                logger.error(f"HeyGen credits error: {response.status_code} - {response.text}")
                raise HTTPException(status_code=response.status_code, detail="Failed to fetch credits from HeyGen")
            
            data = response.json()
            quota_data = data.get("data", {})
            
            # HeyGen API returns credits in different fields depending on plan type
            # - remaining_quota: legacy/pay-as-you-go quota
            # - details.plan_credit: credits available on subscription plans (Enterprise, etc.)
            remaining_quota = quota_data.get("remaining_quota", 0)
            details = quota_data.get("details", {})
            plan_credit = details.get("plan_credit", 0)
            
            # Use whichever is greater - plan_credit for subscription plans, remaining_quota for PAYG
            effective_credits = max(remaining_quota, plan_credit)
            
            result = {
                "remaining_quota": remaining_quota,
                "plan_credit": plan_credit,
                "used_quota": quota_data.get("used_quota"),
                "plan": quota_data.get("plan"),
                "has_credits": remaining_quota > 0 or (quota_data.get('wallet_balance') or 0) > 0,
                "wallet_balance": quota_data.get('wallet_balance'),
                "currency": quota_data.get('currency'),
                "balance_known": quota_data.get('balance_known', True),
                "balance_label": (f"{quota_data.get('currency') or 'USD'} {quota_data['wallet_balance']:.2f} na carteira API" if quota_data.get('wallet_balance') is not None else f"{remaining_quota} créditos API" if quota_data.get('balance_known', True) else 'Saldo não informado pelo HeyGen'),
                "has_plan_credits": plan_credit > 0,
                "api_note": "remaining_quota = créditos para API de vídeo, plan_credit = créditos do plano Studio"
            }
            
            # Update cache
            heygen_credits_cache["data"] = result
            heygen_credits_cache["timestamp"] = datetime.now(timezone.utc)
            
            return result
    except httpx.RequestError as e:
        logger.error(f"HeyGen credits request error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to HeyGen: {str(e)}")

# HeyGen Webhook Endpoint
class HeyGenWebhookPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    event_type: Optional[str] = None
    video_id: Optional[str] = None
    status: Optional[str] = None
    video_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration: Optional[float] = None

@router.post("/heygen/webhook")
async def heygen_webhook(request: Request):
    """Receive webhook notifications from HeyGen when video processing completes"""
    try:
        # Get raw body for signature verification if needed
        body = await request.json()
        logger.info(f"HeyGen webhook received: {body}")
        
        # Extract relevant data
        video_id = body.get("video_id") or body.get("data", {}).get("video_id")
        status = body.get("status") or body.get("data", {}).get("status")
        video_url = body.get("video_url") or body.get("data", {}).get("video_url")
        thumbnail_url = body.get("thumbnail_url") or body.get("data", {}).get("thumbnail_url")
        duration = body.get("duration") or body.get("data", {}).get("duration")
        
        if video_id:
            # Update video status in database
            update_data = {
                "webhook_received": True,
                "webhook_received_at": now_utc(),
                "updated_at": now_utc()
            }
            
            if status:
                update_data["status"] = status
            if video_url:
                update_data["video_url"] = video_url
            if thumbnail_url:
                update_data["thumbnail_url"] = thumbnail_url
            if duration:
                update_data["duration"] = duration
            
            result = await db.heygen_videos.update_one(
                {"video_id": video_id},
                {"$set": update_data}
            )
            
            logger.info(f"HeyGen webhook processed: video_id={video_id}, status={status}, matched={result.matched_count}")
            
            # Notify SSE subscribers waiting for this video
            if video_id in heygen_sse_subscribers:
                event_data = {
                    "event": "video_update",
                    "video_id": video_id,
                    "status": status,
                    "video_url": video_url,
                    "thumbnail_url": thumbnail_url,
                    "duration": duration
                }
                for queue in heygen_sse_subscribers[video_id]:
                    try:
                        queue.put_nowait(event_data)
                    except asyncio.QueueFull:
                        pass
                logger.info(f"Notified {len(heygen_sse_subscribers[video_id])} SSE subscribers for video {video_id}")
            
            # Invalidate credits cache after video generation
            heygen_credits_cache["data"] = None
            heygen_credits_cache["timestamp"] = None
            
            return {
                "success": True,
                "video_id": video_id,
                "status": status,
                "message": "Webhook processed successfully"
            }
        else:
            logger.warning(f"HeyGen webhook received without video_id: {body}")
            return {"success": True, "message": "Webhook received but no video_id found"}
            
    except Exception as e:
        logger.error(f"HeyGen webhook error: {e}")
        # Always return 200 to acknowledge receipt (avoid retries)
        return {"success": False, "error": str(e)}

# HeyGen Webhook Configuration Helper
@router.get("/heygen/webhook-url")
async def get_heygen_webhook_url(request: Request):
    """Get the webhook URL to configure in HeyGen dashboard"""
    # Get the base URL from the request or environment
    base_url = os.environ.get('REACT_APP_BACKEND_URL', str(request.base_url).rstrip('/'))
    webhook_url = f"{base_url}/api/heygen/webhook"
    
    return {
        "webhook_url": webhook_url,
        "instructions": [
            "1. Acesse o dashboard da HeyGen",
            "2. Vá em Settings > Webhooks",
            "3. Clique em 'Add Webhook Endpoint'",
            "4. Cole a URL acima no campo 'Endpoint URL'",
            "5. Selecione os eventos: 'video.completed', 'video.failed'",
            "6. Salve as configurações"
        ]
    }

# SSE endpoint for real-time video status updates
@router.get("/heygen/video-events/{video_id}")
async def heygen_video_events(video_id: str, request: Request):
    """Server-Sent Events stream for real-time video status updates.
    The frontend connects to this endpoint to receive webhook notifications without polling."""
    
    async def event_generator():
        queue = asyncio.Queue(maxsize=10)
        
        # Register subscriber
        if video_id not in heygen_sse_subscribers:
            heygen_sse_subscribers[video_id] = []
        heygen_sse_subscribers[video_id].append(queue)
        logger.info(f"SSE subscriber connected for video {video_id}")
        
        try:
            # Send initial connection confirmation
            yield f"data: {json.dumps({'event': 'connected', 'video_id': video_id})}\n\n"
            
            # Check current status from database immediately
            video_doc = await db.heygen_videos.find_one({"video_id": video_id})
            if video_doc:
                current_status = video_doc.get("status", "processing")
                current_url = video_doc.get("video_url")
                yield f"data: {json.dumps({'event': 'current_status', 'video_id': video_id, 'status': current_status, 'video_url': current_url})}\n\n"
                
                # If already completed, close stream
                if current_status in ["completed", "failed", "error"]:
                    yield f"data: {json.dumps({'event': 'final', 'video_id': video_id, 'status': current_status, 'video_url': current_url})}\n\n"
                    return
            
            # Wait for updates from webhook
            timeout_seconds = 900  # 15 minutes max
            start_time = datetime.now(timezone.utc)
            last_api_check = start_time
            api_check_interval = 10  # Check API every 10 seconds if no webhook
            
            while True:
                # Check if client disconnected
                if await request.is_disconnected():
                    logger.info(f"SSE client disconnected for video {video_id}")
                    break
                
                # Check timeout
                elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
                if elapsed > timeout_seconds:
                    yield f"data: {json.dumps({'event': 'timeout', 'video_id': video_id})}\n\n"
                    break
                
                try:
                    # Wait for event with timeout
                    event_data = await asyncio.wait_for(queue.get(), timeout=5.0)
                    yield f"data: {json.dumps(event_data)}\n\n"
                    
                    # If video is done, close the stream
                    if event_data.get("status") in ["completed", "failed", "error"]:
                        break
                        
                except asyncio.TimeoutError:
                    # No webhook received, check API directly as fallback
                    time_since_last_check = (datetime.now(timezone.utc) - last_api_check).total_seconds()
                    
                    if time_since_last_check >= api_check_interval:
                        last_api_check = datetime.now(timezone.utc)
                        
                        # Check status from HeyGen API directly
                        try:
                            async with httpx.AsyncClient() as client:
                                headers = {"X-Api-Key": HEYGEN_API_KEY}
                                resp = await heygen_v3_request(client, 'GET',
                                    f"https://api.heygen.com/v1/video_status.get?video_id={video_id}",
                                    headers=headers,
                                    timeout=10.0
                                )
                                if resp.status_code == 200:
                                    api_data = resp.json().get("data", {})
                                    api_status = api_data.get("status", "processing")
                                    api_video_url = api_data.get("video_url")
                                    
                                    # Update database
                                    if api_status in ["completed", "failed", "error"]:
                                        await db.heygen_videos.update_one(
                                            {"video_id": video_id},
                                            {"$set": {
                                                "status": api_status,
                                                "video_url": api_video_url,
                                                "api_checked_at": now_utc()
                                            }}
                                        )
                                        
                                        yield f"data: {json.dumps({'event': 'status_update', 'video_id': video_id, 'status': api_status, 'video_url': api_video_url})}\n\n"
                                        break
                                    else:
                                        # Send progress update
                                        yield f"data: {json.dumps({'event': 'ping', 'elapsed': int(elapsed), 'status': api_status})}\n\n"
                        except Exception as e:
                            logger.error(f"Error checking HeyGen API: {e}")
                            # Send keepalive ping
                            yield f"data: {json.dumps({'event': 'ping', 'elapsed': int(elapsed)})}\n\n"
                    else:
                        # Just send keepalive
                        yield f"data: {json.dumps({'event': 'ping', 'elapsed': int(elapsed)})}\n\n"
                    
        finally:
            # Unregister subscriber
            if video_id in heygen_sse_subscribers:
                try:
                    heygen_sse_subscribers[video_id].remove(queue)
                    if not heygen_sse_subscribers[video_id]:
                        del heygen_sse_subscribers[video_id]
                except ValueError:
                    pass
            logger.info(f"SSE subscriber disconnected for video {video_id}")
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )



# ============================================================
# SLIDE-TO-VIDEO: Generate avatar videos from course slides
# ============================================================

class SlideVideoRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    project_id: str
    slide_index: int
    avatar_id: str
    voice_id: str
    script: str
    title: Optional[str] = ""

class BatchSlideVideoRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    project_id: str
    avatar_id: str
    voice_id: str
    slides: List[Dict[str, Any]]  # [{index, script, title}]


def _get_slide_background_url(project_id: str, slide: dict, base_url: str) -> dict:
    """Get the best background for a slide (image URL or solid color)."""
    # 1. Check for rendered slide image (best quality - includes text + images)
    rendered_path = PROJECTS_DIR / project_id / "assets" / f"slide_render_{slide.get('id', '')}.png"
    if rendered_path.exists():
        return {"type": "image", "url": f"{base_url}/api/projects/{project_id}/assets/slide_render_{slide.get('id', '')}.png"}

    # 2. Check for backgroundImage (PPT imports)
    bg_image = slide.get('backgroundImage', '')
    if bg_image and bg_image.startswith('/api/'):
        return {"type": "image", "url": f"{base_url}{bg_image}"}

    # 3. Check for image elements (AI-generated images)
    for el in slide.get('elements', []):
        if el.get('type') == 'image' and el.get('src', '').startswith('/api/'):
            return {"type": "image", "url": f"{base_url}{el['src']}"}

    # 4. Fallback to background color
    bg_color = slide.get('background', '#1e293b')
    if not bg_color or bg_color == 'transparent':
        bg_color = '#1e293b'
    return {"type": "color", "value": bg_color}


@router.post("/heygen/render-slide/{project_id}/{slide_index}")
async def render_slide_image(project_id: str, slide_index: int):
    """Render a course slide as a PNG image for HeyGen video background.
    Composites: background color + AI image + text overlay with design template styling."""
    from PIL import Image, ImageDraw, ImageFont
    import re as _re
    import io

    project = await get_project_by_id(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    slides = project.get('course', {}).get('slides', [])
    if slide_index >= len(slides):
        raise HTTPException(status_code=404, detail="Slide not found")

    slide = slides[slide_index]
    width, height = 1280, 720

    # Parse background color
    bg_color_str = slide.get('background', '#1e293b')
    if not bg_color_str or bg_color_str == 'transparent':
        bg_color_str = '#1e293b'
    try:
        bg_color = bg_color_str.lstrip('#')
        bg_rgb = tuple(int(bg_color[i:i+2], 16) for i in (0, 2, 4))
    except Exception:
        bg_rgb = (30, 41, 59)

    # Create canvas
    img = Image.new('RGB', (width, height), bg_rgb)
    draw = ImageDraw.Draw(img)

    # Try to load and composite the AI/background image
    for el in slide.get('elements', []):
        if el.get('type') == 'image' and el.get('src', '').startswith('/api/'):
            parts = el['src'].split('/assets/')
            if len(parts) == 2:
                local_path = PROJECTS_DIR / project_id / "assets" / parts[1]
                if local_path.exists():
                    try:
                        bg_img = Image.open(local_path).convert('RGB')
                        # Calculate position based on element properties
                        el_x = int(el.get('x', 0) * width / slide.get('width', 1920))
                        el_y = int(el.get('y', 0) * height / slide.get('height', 1080))
                        el_w = int(el.get('width', width) * width / slide.get('width', 1920))
                        el_h = int(el.get('height', height) * height / slide.get('height', 1080))
                        bg_img = bg_img.resize((el_w, el_h), Image.LANCZOS)
                        img.paste(bg_img, (el_x, el_y))
                    except Exception as e:
                        logger.warning(f"Failed to composite image: {e}")

    # Extract and render text elements
    try:
        font_large = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 28)
        font_medium = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
    except Exception:
        font_large = ImageFont.load_default()
        font_medium = ImageFont.load_default()

    text_y = 40
    for el in slide.get('elements', []):
        if el.get('type') in ('text', 'html'):
            raw = el.get('content') or el.get('htmlContent') or ''
            clean = _re.sub(r'<[^>]+>', '', raw)
            clean = _re.sub(r'&[a-z]+;', ' ', clean)
            clean = _re.sub(r'\s+', ' ', clean).strip()
            if not clean:
                continue

            # Determine if header or body text
            is_header = '<h1' in raw or '<h2' in raw or '<h3' in raw or el.get('y', 999) < 200
            font = font_large if is_header else font_medium
            text_color = (255, 255, 255)

            # Wrap text
            max_chars = 55 if is_header else 70
            lines = []
            words = clean.split()
            current_line = ""
            for word in words:
                test = f"{current_line} {word}".strip()
                if len(test) <= max_chars:
                    current_line = test
                else:
                    if current_line:
                        lines.append(current_line)
                    current_line = word
            if current_line:
                lines.append(current_line)

            # Add semi-transparent background for text readability
            if lines:
                line_height = 36 if is_header else 24
                text_block_h = len(lines) * line_height + 16
                overlay = Image.new('RGBA', (width, text_block_h), (0, 0, 0, 140))
                img_rgba = img.convert('RGBA')
                img_rgba.paste(overlay, (0, text_y - 8), overlay)
                img = img_rgba.convert('RGB')
                draw = ImageDraw.Draw(img)

            for line in lines[:6]:
                draw.text((40, text_y), line, fill=text_color, font=font)
                text_y += 36 if is_header else 24
            text_y += 20

    # Add subtle gradient at bottom (for avatar area)
    for y_pos in range(height - 100, height):
        alpha = int((y_pos - (height - 100)) / 100 * 80)
        draw.rectangle([(0, y_pos), (width, y_pos + 1)], fill=(0, 0, 0, alpha) if alpha > 0 else (0, 0, 0))

    # Save rendered image
    assets_dir = PROJECTS_DIR / project_id / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    render_filename = f"slide_render_{slide.get('id', str(slide_index))}.png"
    render_path = assets_dir / render_filename

    img.save(render_path, 'PNG', optimize=True)
    logger.info(f"Rendered slide {slide_index} for project {project_id}: {render_path}")

    return {
        "url": f"/api/projects/{project_id}/assets/{render_filename}",
        "width": width,
        "height": height,
        "slide_index": slide_index,
    }


@router.post("/heygen/render-all-slides/{project_id}")
async def render_all_slides(project_id: str, request: Request):
    """Render all selected slides as PNG images for video backgrounds."""
    project = await get_project_by_id(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    selected_indices = body.get("selectedIndices")

    slides = project.get('course', {}).get('slides', [])
    results = []

    for i in range(len(slides)):
        if selected_indices is not None and i not in selected_indices:
            continue
        try:
            result = await render_slide_image(project_id, i)
            results.append(result)
        except Exception as e:
            logger.error(f"Failed to render slide {i}: {e}")
            results.append({"slide_index": i, "error": str(e)[:100]})

    return {"rendered": len(results), "results": results}


@router.post("/heygen/generate-slide-video")
async def generate_slide_video(request: SlideVideoRequest):
    """Generate a HeyGen avatar video for a single slide with the slide as background."""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")

    project = await get_project_by_id(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    slides = project.get('course', {}).get('slides', [])
    if request.slide_index >= len(slides):
        raise HTTPException(status_code=404, detail="Slide not found")

    slide = slides[request.slide_index]
    base_url = os.environ.get('BASE_URL', '').rstrip('/')
    if not base_url:
        base_url = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

    bg = _get_slide_background_url(request.project_id, slide, base_url)

    # Build HeyGen payload
    video_input = {
        "character": {
            "type": "avatar",
            "avatar_id": request.avatar_id,
            "avatar_style": "normal"
        },
        "voice": {
            "type": "text",
            "input_text": request.script[:5000],
            "voice_id": request.voice_id
        }
    }

    # Add background
    if bg["type"] == "image":
        video_input["background"] = {"type": "image", "url": bg["url"]}
    else:
        video_input["background"] = {"type": "color", "value": bg["value"]}

    payload = {
        "video_inputs": [video_input],
        "dimension": {"width": 1280, "height": 720},
        "title": request.title or f"Slide {request.slide_index + 1} - {slide.get('title', '')}"
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as http_client:
            response = await heygen_v3_request(http_client, 'POST',
                f"{HEYGEN_BASE_URL}/v2/video/generate",
                headers=HEYGEN_HEADERS,
                json=payload
            )

            if response.status_code != 200:
                logger.error(f"HeyGen slide video error: {response.status_code} - {response.text}")
                error_data = response.json()
                error_msg = error_data.get("error", {}).get("message", "")
                if not error_msg:
                    error_msg = error_data.get("data", {}).get("error", {}).get("message", response.text)
                raise HTTPException(status_code=response.status_code, detail=f"HeyGen error: {error_msg}")

            data = response.json()
            video_id = data.get("data", {}).get("video_id")

            if not video_id:
                raise HTTPException(status_code=500, detail="No video ID returned from HeyGen")

            # Store in database
            await db.heygen_videos.insert_one({
                "video_id": video_id,
                "avatar_id": request.avatar_id,
                "voice_id": request.voice_id,
                "script": request.script,
                "title": request.title or f"Slide {request.slide_index + 1}",
                "status": "processing",
                "transparent": False,
                "project_id": request.project_id,
                "slide_index": request.slide_index,
                "batch_type": "slide_video",
                "created_at": now_utc()
            })

            return {
                "video_id": video_id,
                "status": "processing",
                "slide_index": request.slide_index,
            }

    except httpx.RequestError as e:
        logger.error(f"HeyGen request error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to HeyGen: {str(e)}")


@router.post("/heygen/generate-batch-slide-videos")
async def generate_batch_slide_videos(request: BatchSlideVideoRequest):
    """Generate HeyGen avatar videos for multiple slides in batch."""
    if not HEYGEN_API_KEY:
        raise HTTPException(status_code=500, detail="HeyGen API key not configured")

    project = await get_project_by_id(request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    course_slides = project.get('course', {}).get('slides', [])
    base_url = os.environ.get('BASE_URL', '').rstrip('/')
    if not base_url:
        base_url = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

    batch_id = str(uuid.uuid4())
    results = []

    for slide_info in request.slides:
        idx = slide_info.get("index", 0)
        script = slide_info.get("script", "")
        title = slide_info.get("title", f"Slide {idx + 1}")

        if idx >= len(course_slides) or not script.strip():
            results.append({"slide_index": idx, "status": "skipped", "reason": "No script or invalid index"})
            continue

        slide = course_slides[idx]
        bg = _get_slide_background_url(request.project_id, slide, base_url)

        video_input = {
            "character": {
                "type": "avatar",
                "avatar_id": request.avatar_id,
                "avatar_style": "normal"
            },
            "voice": {
                "type": "text",
                "input_text": script[:5000],
                "voice_id": request.voice_id
            }
        }

        if bg["type"] == "image":
            video_input["background"] = {"type": "image", "url": bg["url"]}
        else:
            video_input["background"] = {"type": "color", "value": bg["value"]}

        payload = {
            "video_inputs": [video_input],
            "dimension": {"width": 1280, "height": 720},
            "title": title
        }

        try:
            async with httpx.AsyncClient(timeout=60.0) as http_client:
                response = await heygen_v3_request(http_client, 'POST',
                    f"{HEYGEN_BASE_URL}/v2/video/generate",
                    headers=HEYGEN_HEADERS,
                    json=payload
                )

                if response.status_code == 200:
                    data = response.json()
                    video_id = data.get("data", {}).get("video_id")
                    if video_id:
                        await db.heygen_videos.insert_one({
                            "video_id": video_id,
                            "avatar_id": request.avatar_id,
                            "voice_id": request.voice_id,
                            "script": script,
                            "title": title,
                            "status": "processing",
                            "transparent": False,
                            "project_id": request.project_id,
                            "slide_index": idx,
                            "batch_id": batch_id,
                            "batch_type": "slide_video",
                            "created_at": now_utc()
                        })
                        results.append({"slide_index": idx, "video_id": video_id, "status": "processing"})
                    else:
                        results.append({"slide_index": idx, "status": "failed", "reason": "No video ID"})
                else:
                    err = response.json()
                    msg = err.get("error", {}).get("message", response.text[:100])
                    results.append({"slide_index": idx, "status": "failed", "reason": msg})
                    logger.error(f"HeyGen batch slide {idx} error: {response.status_code} - {msg}")

        except Exception as e:
            results.append({"slide_index": idx, "status": "failed", "reason": str(e)[:100]})
            logger.error(f"HeyGen batch slide {idx} exception: {e}")

        # Small delay between API calls to avoid rate limiting
        await asyncio.sleep(0.5)

    # Save batch info
    await db.heygen_batches.insert_one({
        "batch_id": batch_id,
        "project_id": request.project_id,
        "avatar_id": request.avatar_id,
        "voice_id": request.voice_id,
        "total_slides": len(request.slides),
        "results": results,
        "created_at": now_utc()
    })

    return {
        "batch_id": batch_id,
        "total": len(request.slides),
        "processing": sum(1 for r in results if r["status"] == "processing"),
        "failed": sum(1 for r in results if r["status"] == "failed"),
        "skipped": sum(1 for r in results if r["status"] == "skipped"),
        "results": results
    }


@router.get("/heygen/batch-status/{batch_id}")
async def get_batch_status(batch_id: str):
    """Get status of all videos in a batch."""
    batch = await db.heygen_batches.find_one({"batch_id": batch_id}, {"_id": 0})
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    # Get updated status for each video
    updated_results = []
    for r in batch.get("results", []):
        if r.get("video_id"):
            video = await db.heygen_videos.find_one({"video_id": r["video_id"]}, {"_id": 0})
            if video:
                updated_results.append({
                    "slide_index": r["slide_index"],
                    "video_id": r["video_id"],
                    "status": video.get("status", "unknown"),
                    "video_url": video.get("video_url"),
                    "thumbnail_url": video.get("thumbnail_url"),
                    "duration": video.get("duration"),
                })
            else:
                updated_results.append(r)
        else:
            updated_results.append(r)

    completed = sum(1 for r in updated_results if r.get("status") == "completed")
    processing = sum(1 for r in updated_results if r.get("status") == "processing")
    failed = sum(1 for r in updated_results if r.get("status") in ("failed", "error"))

    return {
        "batch_id": batch_id,
        "total": batch.get("total_slides", 0),
        "completed": completed,
        "processing": processing,
        "failed": failed,
        "all_done": processing == 0,
        "results": updated_results
    }


@router.post("/heygen/generate-all-slide-scripts")
async def generate_all_slide_scripts(project_id: str, request: Request):
    """Generate narration scripts for selected slides using AI (Gemini 3 Flash Vision)."""
    from emergentintegrations.llm.chat import LlmChat, UserMessage, FileContent
    import re as _re

    emergent_key = os.environ.get('OPENAI_API_KEY', '').strip() or os.environ.get('EMERGENT_LLM_KEY', '').strip()
    if not emergent_key:
        raise HTTPException(status_code=500, detail="AI key not configured")

    project = await get_project_by_id(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Parse optional body for selected slide indices
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    selected_indices = body.get("selectedIndices")  # None = all slides

    slides = project.get('course', {}).get('slides', [])
    scripts = []

    for i, slide in enumerate(slides):
        # Skip unselected slides if filter provided
        if selected_indices is not None and i not in selected_indices:
            continue

        text_parts = []
        image_files = []

        for el in slide.get('elements', []):
            el_type = el.get('type', '')
            raw = el.get('content') or el.get('htmlContent') or ''
            if el_type in ('text', 'html') and raw:
                clean = _re.sub(r'<[^>]+>', ' ', raw)
                clean = _re.sub(r'\s+', ' ', clean).strip()
                if clean:
                    text_parts.append(clean)
            elif el_type == 'image' and el.get('src', '').startswith('/api/'):
                parts = el['src'].split('/assets/')
                if len(parts) == 2:
                    local_path = PROJECTS_DIR / project_id / "assets" / parts[1]
                    if local_path.exists():
                        try:
                            img_data = local_path.read_bytes()
                            ext = local_path.suffix.lower()
                            mime = 'image/png' if ext == '.png' else 'image/jpeg'
                            image_files.append(FileContent(
                                content_type=mime,
                                file_content_base64=base64.b64encode(img_data).decode()
                            ))
                        except Exception:
                            pass

        slide_text = "\n".join(text_parts) if text_parts else f"Slide {i+1}: {slide.get('title', '')}"

        prompt = f"""Gere um script de narração educativo para um apresentador de vídeo avatar.

Slide {i+1}: "{slide.get('title', '')}"
Conteúdo do slide:
{slide_text[:1500]}

Regras:
- Escreva em português brasileiro fluente e natural
- Fale como um professor/apresentador profissional
- Máximo 200 palavras
- Não mencione "este slide" ou "como podemos ver"
- Seja direto e informativo
- Dê contexto e exemplos quando possível"""

        try:
            file_contents = image_files[:2] if image_files else None
            chat = LlmChat(
                api_key=emergent_key,
                session_id=f"slide-script-{uuid.uuid4().hex[:8]}",
                system_message="Você é um roteirista profissional de vídeos educativos. Gere scripts naturais e envolventes em português brasileiro."
            ).with_model("openai", os.environ.get("OPENAI_VISION_MODEL", "gpt-4o"))

            user_msg = UserMessage(text=prompt, file_contents=file_contents)
            response = await chat.send_message(user_msg)
            scripts.append({
                "index": i,
                "title": slide.get('title', f'Slide {i+1}'),
                "script": response.strip(),
                "charCount": len(response.strip()),
            })
        except Exception as e:
            logger.error(f"Script generation error for slide {i}: {e}")
            scripts.append({
                "index": i,
                "title": slide.get('title', f'Slide {i+1}'),
                "script": f"Vamos falar sobre {slide.get('title', 'este tópico')}. {slide_text[:300]}",
                "charCount": 0,
                "error": str(e)[:100]
            })

    return {"scripts": scripts, "total": len(scripts)}
