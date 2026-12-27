"""AI Instructional Design Agent routes"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Request, Depends, BackgroundTasks
from pydantic import BaseModel, ConfigDict as PydanticConfigDict, Field
from typing import Optional, List, Dict, Any, Literal
import uuid
import os
import asyncio
import json
import hashlib
import logging
import base64
import re
import httpx
from services.heygen_api import request as heygen_v3_request
from pathlib import Path
from datetime import datetime, timezone, timedelta

from routes.deps import (
    db, now_utc, serialize_doc, get_project_by_id, update_project,
    PROJECTS_DIR, STORAGE_DIR, mongo_url, ELEVENLABS_API_KEY, HEYGEN_API_KEY,
    HEYGEN_BASE_URL, HEYGEN_HEADERS
)
from routes.auth import require_agent_access, require_auth, get_current_user, has_role
from routes.projects_common import load_authorized_project

logger = logging.getLogger("server")

router = APIRouter(tags=["Agent"])
from routes.storyboard_partial_diagnostic import register as register_partial_storyboard_diagnostic
register_partial_storyboard_diagnostic(router)
from routes.storyboard_partial_run import register as register_partial_storyboard_run
register_partial_storyboard_run(router)
from routes.didactic_structuring import register as register_didactic_structuring
register_didactic_structuring(router)
from routes.agent_pilot import register as register_agent_pilot
register_agent_pilot(router)
from routes.pedagogy import register as register_pedagogy
register_pedagogy(router)
from routes.pilot_continuation import register as register_pilot_continuation
register_pilot_continuation(router)
from routes.comic_course import register as register_comic_course
register_comic_course(router)


# =============================================================================
# AI INSTRUCTIONAL DESIGN AGENT
# =============================================================================

# Shared sync MongoClient for background tasks (limited pool to avoid Atlas exhaustion)
_bg_sync_client = None
_bg_sync_db = None

def _get_bg_db():
    """Get shared sync MongoDB client for background tasks. Creates once, reuses."""
    global _bg_sync_client, _bg_sync_db
    if _bg_sync_db is not None:
        return _bg_sync_db
    from pymongo import MongoClient
    _mongo_url = os.environ.get("MONGO_URL", "")
    _is_atlas = "mongodb.net" in _mongo_url or "mongodb+srv" in _mongo_url
    _bg_sync_client = MongoClient(
        _mongo_url,
        serverSelectionTimeoutMS=60000 if _is_atlas else 10000,
        connectTimeoutMS=60000 if _is_atlas else 10000,
        socketTimeoutMS=120000 if _is_atlas else 30000,
        maxPoolSize=3,
        retryWrites=True,
    )
    _bg_sync_db = _bg_sync_client[os.environ.get("DB_NAME", "scormify")]
    return _bg_sync_db

# Shared async MotorClient for background async tasks
_bg_motor_client = None
_bg_motor_db = None

async def _get_bg_motor_db():
    """Get shared async Motor client for background tasks. Creates once, reuses."""
    global _bg_motor_client, _bg_motor_db
    if _bg_motor_db is not None:
        return _bg_motor_db
    from motor.motor_asyncio import AsyncIOMotorClient
    _mongo_url = os.environ.get("MONGO_URL", "")
    _is_atlas = "mongodb.net" in _mongo_url or "mongodb+srv" in _mongo_url
    _bg_motor_client = AsyncIOMotorClient(
        _mongo_url,
        serverSelectionTimeoutMS=60000 if _is_atlas else 10000,
        connectTimeoutMS=60000 if _is_atlas else 10000,
        socketTimeoutMS=120000 if _is_atlas else 30000,
        maxPoolSize=3,
        retryWrites=True,
    )
    _bg_motor_db = _bg_motor_client[os.environ.get("DB_NAME", "scormify")]
    return _bg_motor_db

class AgentSessionCreate(BaseModel):
    """Create agent session - optionally with initial text content.

    `companyId` (super_admin only) attributes the resulting course to a
    specific client company; ignored for regular users.
    """
    contentText: Optional[str] = None
    fileName: Optional[str] = None
    companyId: Optional[str] = None

class GenerateHtmlRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=5000)
    courseContext: Optional[str] = Field(default=None, max_length=8000)
    simulatorComplexity: Literal['guided','applied','advanced'] = 'guided'
    simulatorVisualStyle: Literal['illustrated','technical'] = 'illustrated'
    simulatorActivityType: Literal['simulation','visualization'] = 'simulation'
    simulatorObjectImages: bool = False

from services.astryx_appearance import Appearance as AstryxAppearance
from services.slide_layouts import LayoutRequest,Layout
from services.agent_astryx_suggestions import SuggestionRequest
from services.astryx_gradients import Gradient,GradientIntensity
from services.comic_course import Options as ComicOptions

class AgentConfigUpdate(BaseModel):
    model_config = PydanticConfigDict(extra="allow")
    contentMode: Literal['create','didactic_structuring'] = 'create'
    title: Optional[str] = None
    depth: Optional[str] = "intermediario"
    simulatorComplexity: Literal['guided','applied','advanced'] = 'guided'
    simulatorVisualStyle: Literal['illustrated','technical'] = 'illustrated'
    simulatorActivityType: Literal['simulation','visualization'] = 'simulation'
    simulatorObjectImages: bool = False
    duration: Optional[int] = 30
    modules: Optional[int] = 3
    interactivity: Optional[str] = "media"
    visualStyle: Optional[str] = "moderno e profissional"
    visualCourseMode: Optional[str] = "standard"
    narrativeMode: Literal['standard','storytelling'] = 'standard'
    didacticHighlights: bool = Field(default=False,strict=True)
    lessonBlockSuggestions: bool = Field(default=False,strict=True)
    practicePauses: bool = Field(default=False,strict=True)
    designTemplateId: str = Field(default='',max_length=100)
    didacticVisualStyle: Literal['classic','expressive'] = 'classic'
    storytellingContext: str = Field(default='', max_length=1500)
    comicOptions: ComicOptions = Field(default_factory=ComicOptions)
    guidedUnitPassingScore: int = Field(default=100, ge=0, le=100)
    guidedPassingScore: int = Field(default=80, ge=0, le=100)
    guidedQuestionsPerUnit: int = Field(default=3, ge=1, le=10)
    guidedFinalQuestionCount: int = Field(default=12, ge=3, le=100)
    guidedProjectRequired: bool = True
    guidedAssessmentImages: bool = True
    guidedConfirmReading: bool = True
    assessmentQuestionCount: int = Field(default=3, ge=1, le=10)
    assessmentImages: bool = True
    adaptiveAssessments: bool = Field(default=False, strict=True)
    format: Optional[str] = "curso_completo"
    description: Optional[str] = None
    astryxAppearance: AstryxAppearance = Field(default_factory=AstryxAppearance)
    slideLayouts: dict[str,Layout] = Field(default_factory=dict)
    astryxLayoutGradients: dict[str,Gradient] = Field(default_factory=dict)
    astryxGradientIntensities: dict[str,GradientIntensity] = Field(default_factory=dict)
    astryxGradientModel: Literal['dark-v1']|None = None

class AgentChatMessage(BaseModel):
    message: str


class CourseChatTurn(BaseModel):
    role: Literal['user', 'agent']
    text: str = Field(max_length=4000)


class CourseChatSuggestion(BaseModel):
    slideIndex: int = Field(ge=0)
    type: str = Field(max_length=50)
    description: str = Field(default='', max_length=1200)
    suggestion: str = Field(default='', max_length=2200)


class CourseAnalysisChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: List[CourseChatTurn] = Field(default_factory=list, max_length=12)
    suggestions: List[CourseChatSuggestion] = Field(default_factory=list, max_length=30)


class GuidedRenderRequest(BaseModel):
    projectId: str = Field(max_length=100)
    elementId: str = Field(max_length=100)
    spec: Dict[str, Any]


@router.post('/agent/guided/render')
async def render_guided_edit(data: GuidedRenderRequest, user: dict = Depends(require_auth)):
    """Re-render structured data, without AI credits or writing the course."""
    project=await load_authorized_project(data.projectId,user)
    if len(json.dumps(data.spec))>250000:raise HTTPException(400,'Atividade muito extensa.')
    course=project.get('course') or {};path=(course.get('metadata') or {}).get('guidedPath')
    found=next(((s,e) for s in course.get('slides',[]) for e in s.get('elements',[]) if e.get('id')==data.elementId and e.get('guidedActivity')),None)
    if not path or not found:raise HTTPException(404,'Recurso do percurso não encontrado. Salve o curso antes de editar.')
    slide,element=found;original=element['guidedActivity'];spec=data.spec
    from services.guided_path import validate_activity, activity_element, text
    try:
        if original['kind'] in ('assessment','final'):
            from routes.assessments import normalise
            questions=spec.get('questions')
            if not isinstance(questions,list) or len(questions)!=len(original['questions']):raise ValueError('Mantenha a quantidade de questões configurada para o percurso.')
            validated={**original,'title':text(spec.get('title'),240),'instructions':text(spec.get('instructions'),1200),'questions':[]}
            for q,before in zip(questions,original['questions']):
                item=normalise(q,project,str(user.get('id') or ''),before['id'])
                item.update(unitId=before['unitId'],imageGenerationStatus='ready' if item.get('media') else before.get('imageGenerationStatus','disabled'))
                validated['questions'].append(item)
        else:
            request={'id':original['id'],'title':original['title'],'guidedRequest':original['kind'],'guidedUnitId':slide.get('guidedUnitId')}
            validated=validate_activity(spec,request,path)
        rendered=activity_element(validated)
        rendered['id']=element['id']
        return {'guidedActivity':validated,'htmlContent':rendered['htmlContent'],**({'assessmentConfig':rendered['assessmentConfig']} if 'assessmentConfig' in rendered else {})}
    except (ValueError,KeyError,TypeError) as exc:raise HTTPException(422,str(exc)) from exc


def _is_light_color(hex_color: str) -> bool:
    """Check if a hex color is light (luminance > 0.5)."""
    try:
        c = hex_color.lstrip('#')
        if len(c) < 6:
            return True
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
        return luminance > 0.5
    except Exception:
        return False


def _apply_design_token_to_slide(
    slide: dict,
    design_token: dict,
    sb_slide: dict = None,
    previous_design_token: dict = None,
):
    """Apply the same visual tokens used by the Agent course builders.

    Existing Editor projects cannot be rebuilt from their original storyboard,
    but Agent-generated HTML contains the source template's literal palette and
    font tokens.  Translating those tokens before applying the new typography
    makes the Editor result visually equivalent without destroying interactive
    HTML, quizzes, simulators or manually edited content.
    """
    import re as _re
    # A creation-only layout is not a palette migration of arbitrary saved HTML.
    if design_token.get('creationOnly'):
        return
    palette = design_token["palette"]
    font_heading = design_token["fonts"]["heading"]
    font_body = design_token["fonts"]["body"]
    header_style = design_token.get("headerStyle", "solid")
    corner_radius = design_token.get("cornerRadius", "12px")
    primary = palette["primary"]
    accent = palette["accent"]
    content_bg = palette.get("contentBg", "#f0fdf4")
    text_color = palette.get("text", "#1e293b")

    slide_type = slide.get("type", "")

    # Better slide type detection for slides without explicit type
    if not slide_type:
        title = (slide.get("title") or "").lower()
        if any(k in title for k in ("capa", "cover", "título", "title", "intro")):
            slide_type = "title"
        elif any(k in title for k in ("quiz", "prova", "teste", "avaliação")):
            slide_type = "quiz"
        elif any(k in title for k in ("resumo", "summary", "conclus")):
            slide_type = "summary"
        else:
            slide_type = "content"

    # Match generate_course_from_storyboard exactly.  The former Editor path
    # forced title/quiz/summary slides to ``primary`` + white, while the Agent
    # uses ``coverBg`` and derives contrast from that actual background.
    is_cover_slide = slide_type in ("title", "cover", "quiz", "scenario", "summary")
    target_background = palette.get("coverBg", primary) if is_cover_slide else content_bg
    slide["background"] = target_background
    is_dark_slide = not _is_light_color(target_background)
    slide_text_color = "#ffffff" if is_dark_slide else text_color
    slide_text_muted = "rgba(255,255,255,0.75)" if is_dark_slide else text_color + "cc"

    old_palette = (previous_design_token or {}).get("palette") or {}
    old_fonts = (previous_design_token or {}).get("fonts") or {}
    semantic_color_map = {
        old_palette.get("primary"): primary,
        old_palette.get("accent"): accent,
        old_palette.get("accentLight"): palette.get("accentLight", accent),
        old_palette.get("contentBg"): content_bg,
        old_palette.get("coverBg"): palette.get("coverBg", primary),
        old_palette.get("text"): text_color,
    }
    semantic_color_map = {
        source: target for source, target in semantic_color_map.items()
        if source and target and source.lower() != target.lower()
    }

    def _translate_agent_tokens(html: str) -> str:
        """Translate the previous Agent theme while preserving HTML behavior."""
        for source, target in semantic_color_map.items():
            html = _re.sub(_re.escape(source), target, html, flags=_re.IGNORECASE)
        for source, target in (
            (old_fonts.get("heading"), font_heading),
            (old_fonts.get("body"), font_body),
        ):
            if source and target and source != target:
                html = html.replace(source, target)
        return html

    # Update elements
    for el in slide.get("elements", []):
        # Update header bars (html element at top, reasonable height, wide)
        if el.get("type") == "html" and el.get("y", -1) <= 5 and el.get("height", 0) <= 55 and el.get("height", 0) >= 40 and el.get("width", 0) >= 1700:
            from services.ai_agent import _build_header_bar
            pal = {**palette, "fontHeading": font_heading, "fontBody": font_body, "headerStyle": header_style}
            module_name = ""
            slide_title = ""
            hc = el.get("htmlContent", "")
            import re
            spans = re.findall(r'>([^<]+)<', hc)
            if spans:
                module_name = spans[0].strip()
                if len(spans) > 1:
                    slide_title = spans[1].strip()
            el["htmlContent"] = _build_header_bar(pal, module_name, slide_title)
            continue

        # Update fonts AND text colors in html content
        if el.get("type") in ("html", "text") and el.get("htmlContent"):
            html = _translate_agent_tokens(el["htmlContent"])
            # Replace font-family
            html = _re.sub(r"font-family:[^;\"']+", f"font-family:{font_body}", html)
            html = _re.sub(r'(<h[1-3][^>]*style="[^"]*?)font-family:[^;"]+', lambda m: m.group(1) + f"font-family:{font_heading}", html)

            # Replace text colors in inline styles
            def _replace_text_color(match):
                prefix = match.group(1)
                old_color = match.group(2).strip()
                # Skip accent-colored elements
                if accent.lower().replace('#', '') in old_color.lower().replace('#', '').replace(' ', ''):
                    return match.group(0)
                # Simple rule: dark slide = white text, light slide = dark text
                if is_dark_slide:
                    return prefix + "#ffffff"
                else:
                    return prefix + slide_text_color

            html = _re.sub(r'((?:^|;|\s|")color\s*:\s*)(#[0-9a-fA-F]{3,8}|rgba?\([^)]+\))', _replace_text_color, html)
            el["htmlContent"] = html

            if el.get("style"):
                el["style"]["fontFamily"] = font_body

        # Native text elements use a style object rather than inline HTML.
        if el.get("type") == "text":
            style = el.setdefault("style", {})
            style["fontFamily"] = font_heading if el.get("role") in ("title", "heading") else font_body
            style["color"] = slide_text_color

        # Update image corner radius
        if el.get("type") == "image":
            if not el.get("style"):
                el["style"] = {}
            el["style"]["borderRadius"] = corner_radius

        # Update accent colors in small decorative elements
        if el.get("type") == "html" and el.get("htmlContent") and el.get("height", 0) <= 12:
            hc = el["htmlContent"]
            if "background:" in hc:
                hc = _re.sub(r'background:#[0-9a-fA-F]{3,8}', f'background:{accent}', hc)
                el["htmlContent"] = hc



def _html_generation_credentials() -> tuple[str, str]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    model = (
        os.environ.get("OPENAI_HTML_MODEL", "").strip()
        or os.environ.get("OPENAI_TEXT_MODEL", "").strip()
        or "gpt-4o"
    )
    return api_key, model


_HTML_FENCE_RE = re.compile(r"^```(?:html)?\s*|\s*```$", re.IGNORECASE)
_UNSAFE_HTML_PATTERNS = (
    (re.compile(r"<iframe\b[^>]*>.*?</iframe\s*>", re.IGNORECASE | re.DOTALL), ""),
    (re.compile(r"<(?:object|embed)\b[^>]*>.*?</(?:object|embed)\s*>", re.IGNORECASE | re.DOTALL), ""),
    (re.compile(r"<script\b[^>]*\bsrc\s*=[^>]*>.*?</script\s*>", re.IGNORECASE | re.DOTALL), ""),
    (re.compile(r"<link\b[^>]*\brel\s*=\s*[\"']?stylesheet[\"']?[^>]*>", re.IGNORECASE), ""),
)
_UNSAFE_JS_TOKEN_RE = re.compile(
    r"\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\s*\(|"
    r"\b(?:localStorage|sessionStorage|document\.cookie)\b|"
    r"\bwindow\.(?:parent|top|opener)\b",
    re.IGNORECASE,
)


def _clean_generated_interactive_html(value: object) -> str:
    """Keep interactive inline JS while removing network/embedding escape hatches."""
    html_code = _HTML_FENCE_RE.sub("", str(value or "").strip()).strip()
    for pattern, replacement in _UNSAFE_HTML_PATTERNS:
        html_code = pattern.sub(replacement, html_code)
    if _UNSAFE_JS_TOKEN_RE.search(html_code):
        raise ValueError(
            "O HTML gerado tentou acessar recursos externos ou dados do navegador"
        )
    if not re.search(r"<(?:!doctype|html|div|section|main)\b", html_code, re.IGNORECASE):
        raise ValueError("A IA não retornou um documento HTML válido")
    if len(html_code) > 200_000:
        raise ValueError("O HTML gerado excedeu o tamanho permitido")
    return html_code


@router.post("/generate-html")
async def generate_html_with_ai(
    body: GenerateHtmlRequest,
    _user: dict = Depends(require_auth),
):
    """Generate offline HTML; simulators use OpenAI unless explicitly configured otherwise."""
    from emergentintegrations.llm.chat import LlmChat, UserMessage

    api_key, model = _html_generation_credentials()
    provider = "openai"
    from services.html_activity_intent import html_activity_kind
    activity = html_activity_kind(body.prompt, getattr(body, 'simulatorActivityType', 'simulation'))
    is_visualization = activity == 'visualization'
    is_case_study = activity == 'case-study'
    is_simulator = activity in {'simulation','visualization'}
    if is_simulator:
        from services.simulator_permissions import require_simulators
        require_simulators(_user)
        from services.llm_config import simulator_generation_config
        try:
            provider, api_key, model = simulator_generation_config()
        except ValueError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail=(
                "Configure GEMINI_API_KEY no backend do Render para gerar simuladores."
                if provider == "gemini" else
                "A geração de HTML ainda não possui uma chave OpenAI configurada. Cadastre OPENAI_API_KEY no backend do Render."
            ),
        )
    
    system_msg = """Você é um especialista em desenvolvimento web front-end.
Sua tarefa é gerar código HTML completo, autocontido, com CSS e JavaScript embutidos.

REGRAS OBRIGATÓRIAS:
- Retorne APENAS o código HTML, sem explicações, sem markdown, sem blocos ```html
- O HTML deve ser COMPLETO e autocontido (todo CSS e JS inline/embutido)
- Use design moderno, bonito e responsivo
- Use cores vibrantes e profissionais
- O JavaScript DEVE ser funcional e interativo
- Inclua animações CSS quando apropriado
- Use apenas fontes seguras do sistema, sem dependências externas
- Todo texto deve ser em português brasileiro
- O conteúdo deve caber em um container de ~800x500px
- Use apenas HTML, CSS e JavaScript vanilla totalmente inline
- NÃO use fetch, XMLHttpRequest, WebSocket, iframe, script src, formulários
  externos, localStorage, cookies ou acesso a window.parent/window.top
- O conteúdo deve funcionar offline dentro de um pacote SCORM
- Inclua tratamento de erros no JavaScript
- Use flexbox/grid para layouts modernos"""

    context_hint = ""
    if body.courseContext:
        context_hint = f"\n\nContexto do curso: {body.courseContext}"
    
    prompt = f"""Crie o seguinte conteúdo HTML interativo:{context_hint}

Solicitação do usuário: {body.prompt}

Retorne APENAS o código HTML completo, começando com <div> ou <!DOCTYPE html>. Sem explicações."""

    try:
        if is_case_study:
            from services.case_studies import generate_case_study
            from services.ai_agent import _resilient_send
            generated = await generate_case_study(body.prompt, body.courseContext or "", _resilient_send,
                                                  f"editor-case-{uuid.uuid4().hex[:8]}")
            return {"html": _clean_generated_interactive_html(generated["html"])}
        if is_simulator:
            from services.visual_simulators import generate_visual_simulator
            generated = await generate_visual_simulator(
                body.prompt, body.courseContext or "", f"html-simulator-{uuid.uuid4().hex[:8]}",
                preferences={'complexity':getattr(body,'simulatorComplexity','guided'),'visualStyle':getattr(body,'simulatorVisualStyle','illustrated'), 'activityType':getattr(body,'simulatorActivityType','simulation'), 'objectImages':getattr(body,'simulatorObjectImages',False)}
            )
            if generated.get('spec', {}).get('mechanic') in {'entity-planning-v1', 'finite-rules-v1', 'didactic-visualization-v1'}:
                # This HTML is compiled from validated data and our own assets,
                # not AI-authored code. Topic text may legitimately mention API
                # names such as fetch/localStorage without invoking those APIs.
                return {"html": generated["html"]}
            return {"html": _clean_generated_interactive_html(generated["html"])}
        chat = LlmChat(
            api_key=api_key,
            session_id=f"html-gen-{uuid.uuid4().hex[:8]}",
            system_message=system_msg,
        ).with_model(provider, model).with_params(temperature=0.3)
        if is_simulator:
            chat.with_params(max_tokens=16000)

        resp = await chat.send_message(UserMessage(text=prompt))
        html_code = _clean_generated_interactive_html(resp)

        return {"html": html_code}
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("HTML generation rejected unsafe/invalid output: %s", e)
        detail = "A IA retornou um HTML inválido ou inseguro. Reformule o pedido e tente novamente."
        if is_simulator or is_case_study:
            from services.generation_errors import StoryboardActivityError, storyboard_error_message
            activity = "simulador" if is_simulator else "estudo de caso"
            detail = storyboard_error_message(StoryboardActivityError(activity, "do Editor", e)).replace(
                "Sua estrutura foi preservada.", "Seu curso não foi alterado.")
        raise HTTPException(
            status_code=422,
            detail=detail,
        )
    except Exception as e:
        logger.error(f"HTML generation error: {e}")
        if provider == "gemini":
            error = str(e).lower()
            if "404" in error or "notfound" in error or "not_found" in error:
                detail = "O modelo Gemini configurado não está disponível. Verifique GEMINI_SIMULATOR_MODEL no Render."
            elif "429" in error or "quota" in error or "resource_exhausted" in error:
                detail = "O limite ou a cota do Gemini foi atingido. Verifique os limites e o faturamento no Google AI Studio."
            elif any(term in error for term in ("401", "403", "api_key_invalid", "permission_denied")):
                detail = "O Gemini recusou o acesso. Verifique a chave e as permissões do projeto Google no ambiente seguro do Render."
            else:
                detail = "Não foi possível gerar o simulador com Gemini agora. Tente novamente; se persistir, consulte os logs do backend."
            raise HTTPException(status_code=503, detail=detail)
        from routes.ai_gen import _friendly_text_generation_error

        status_code, detail = _friendly_text_generation_error(e)
        raise HTTPException(status_code=status_code, detail=detail)


@router.get("/agent/check-access")
async def check_agent_access(request: Request):
    """Check if the current user has access to the AI Agent feature."""
    user = await get_current_user(request)
    if not user:
        return {"hasAccess": False, "reason": "not_authenticated"}
    
    # Super admins always have access
    if user.get("role") == "super_admin":
        return {"hasAccess": True, "reason": "super_admin"}
    
    # Aprovadores have access (limited to approval queue)
    if user.get("role") == "aprovador":
        return {"hasAccess": True, "reason": "aprovador"}
    
    # Check company permissions
    company = user.get("company")
    if not company:
        return {"hasAccess": False, "reason": "no_company"}
    
    if company.get("permissions", {}).get("agentAccess", False):
        return {"hasAccess": True, "reason": "company_permission"}
    
    return {"hasAccess": False, "reason": "not_authorized"}

@router.post("/agent/sessions")
async def create_agent_session(data: AgentSessionCreate, request: Request, user: dict = Depends(require_agent_access)):
    """Create a new AI agent session."""
    from routes.projects_common import resolve_company_id_for_creation
    company_id = await resolve_company_id_for_creation(user, data.companyId)
    last_error = None
    # Atlas can briefly reject writes while another long-running generation is
    # persisting several assets. Session creation is tiny and idempotent from
    # the caller's perspective, so retry transient write/pool failures instead
    # of surfacing an opaque 500 to the author.
    for attempt in range(3):
        session_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        session = {
            "id": session_id,
            "step": "created",  # created, analyzed, configured, structured, storyboarded, generated
            "contentText": data.contentText or "",
            "fileName": data.fileName or "",
            "analysis": None,
            "config": {},
            "pedagogyPolicyVersion": 1,
            "structure": None,
            "storyboard": None,
            "projectId": None,
            "chatHistory": [],
            "userId": user.get("user_id"),
            "companyId": company_id,
            "createdAt": now,
            "updatedAt": now,
        }
        try:
            await asyncio.wait_for(
                db.agent_sessions.insert_one({**session, "_id": session_id}),
                timeout=15.0,
            )
            return session
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Agent session creation attempt %s/3 failed for user=%s company=%s: %s",
                attempt + 1, user.get("user_id"), company_id, str(exc)[:240],
            )
            if attempt < 2:
                await asyncio.sleep(0.75 * (attempt + 1))
    logger.error("Agent session creation exhausted retries: %s", last_error)
    raise HTTPException(
        status_code=503,
        detail="Não foi possível iniciar a sessão no banco de dados. Aguarde alguns segundos e tente novamente.",
    )

@router.get("/agent/sessions/{session_id}")
async def get_agent_session(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
    """Get agent session state.

    Default behavior excludes large fields (`contentText`, `pdfPageImages`)
    so the polling path never trips Cloudflare's edge upstream timeout
    with multi-MB JSON payloads. Pass `?light=1` (legacy) or `?full=1` to
    explicitly opt-in to the full document. The frontend never needs
    `contentText` from this endpoint — it manages the textarea state
    locally — so excluding by default is safe.
    """
    exclude = {"_id": 0, "moduleDistributionSnapshot": 0}
    # Opt-in to the full document. By default we exclude oversized fields.
    if not request.query_params.get("full"):
        exclude["contentText"] = 0
        # PDF page images can also be huge (base64 encoded). Strip them
        # too unless explicitly requested.
        exclude["pdfPageImages"] = 0
    s = await db.agent_sessions.find_one({"id": session_id}, exclude)
    if not s:
        raise HTTPException(404, "Session not found")
    # Presentation cleanup only: resuming must not write or regenerate a draft.
    if s.get('structure'):
        from services.agent_language import normalize_structure_language
        s['structure'] = normalize_structure_language(s['structure'], s.get('config'))
    if s.get('step') == 'storyboarding':
        from services.storyboard_jobs import recover_session_view
        run = await db.agent_storyboard_runs.find_one({'_id': session_id})
        s = recover_session_view(s, run)
    if s.get('step') == 'analyzing':
        from services.analysis_jobs import recovery_view
        s=recovery_view(s,await db.agent_analysis_runs.find_one({'_id':session_id}))
    return s


@router.get('/agent/drafts/{session_id}')
async def get_owned_agent_draft(session_id: str, user: dict = Depends(require_agent_access)):
    """Resume an ungenerated draft by URL, strictly for the authenticated owner."""
    owner = user.get('user_id')
    if not owner:
        raise HTTPException(401, 'Sua sessão expirou.')
    session = await db.agent_sessions.find_one({'id': session_id, 'userId': owner},
                                             {'_id': 0, 'pdfPageImages': 0, 'moduleDistributionSnapshot': 0})
    if not session:
        raise HTTPException(404, 'Rascunho não encontrado para este usuário.')
    from services.agent_language import normalize_structure_language
    from services.storyboard_jobs import recover_session_view
    if session.get('structure'):
        session['structure'] = normalize_structure_language(session['structure'], session.get('config'))
    if session.get('step') == 'storyboarding':
        run = await db.agent_storyboard_runs.find_one({'_id': session_id})
        session = recover_session_view(session, run)
    if session.get('step') == 'analyzing':
        from services.analysis_jobs import recovery_view
        session=recovery_view(session,await db.agent_analysis_runs.find_one({'_id':session_id}))
    return session


@router.post("/agent/sessions/{session_id}/upload")
async def agent_upload_content(session_id: str, request: Request, file: UploadFile = File(None), text: str = Form(None), url: str = Form(None), user: dict = Depends(require_agent_access)):
    """Upload content to agent session (file, text, or URL).

    Extraction preserves document order. Source-first analysis and structure
    planning do not silently discard the ending of the submitted material.
    DOCX screenshots persist as source assets and keep their unit association.

    For PDFs: the raw bytes are saved to GridFS and the heavy extraction
    (image extraction + OCR + gallery preparation) is processed in a
    background task to avoid 504/520 gateway timeouts. The client polls
    GET /api/agent/sessions/{id} and watches `pdfExtractionStatus`
    to detect completion.
    """
    try:
        return await _agent_upload_content_impl(session_id, request, file, text, url, user)
    except HTTPException:
        raise
    except Exception as e:
        import traceback as _tb
        tb = _tb.format_exc()
        logger.error(f"[upload] session={session_id} unhandled error: {e}\n{tb}")
        raise HTTPException(500, f"Erro ao processar upload: {str(e)[:200]}")


async def _agent_upload_content_impl(session_id: str, request, file, text, url, user):
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")

    content_text = text or ""
    file_name = ""
    ext = ""
    file_bytes = b""
    document_extraction = None

    # Handle URL scraping
    if url and url.strip():
        clean_url = url.strip()
        # Auto-add protocol if missing
        if not clean_url.startswith("http://") and not clean_url.startswith("https://"):
            clean_url = "https://" + clean_url
        file_name = clean_url
        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
                resp = await client.get(clean_url, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
                })
                if resp.status_code == 200:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(resp.text, "html.parser")
                    # Remove scripts, styles, nav, footer
                    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "iframe"]):
                        tag.decompose()
                    # Try article/main content first
                    main = soup.find("article") or soup.find("main") or soup.find("body")
                    if main:
                        content_text = main.get_text(separator="\n", strip=True)
                    else:
                        content_text = soup.get_text(separator="\n", strip=True)
                    # Clean up excessive whitespace
                    import re as _re
                    content_text = _re.sub(r'\n{3,}', '\n\n', content_text).strip()
                    # Preserve the source; analysis enforces an explicit size
                    # limit instead of silently losing the document's ending.
                else:
                    content_text = f"[Erro ao acessar URL: HTTP {resp.status_code}]"
        except Exception as e:
            logger.warning(f"URL scraping failed: {e}")
            content_text = f"[Erro ao acessar URL: {str(e)[:200]}]"

    # Handle file upload
    elif file:
        file_name = file.filename or ""
        file_bytes = await file.read()
        ext = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else ""

        if ext == "txt":
            content_text = file_bytes.decode("utf-8", errors="ignore")

        elif ext == "pdf":
            # PDF: fast text-only extraction. Full image extraction was
            # disabled because it was unreliable in production (Tesseract OCR
            # hangs, Cloudflare 520 timeouts). Users are steered towards
            # "Modo Fiel" which renders each page as a slide background and
            # is far more predictable.
            try:
                from PyPDF2 import PdfReader
                import io as _io
                reader = PdfReader(_io.BytesIO(file_bytes))
                pages = []
                for page in reader.pages:
                    t = page.extract_text()
                    if t:
                        pages.append(t)
                content_text = "\n\n".join(pages)
            except Exception as e:
                logger.warning(f"PyPDF2 fast extraction failed: {e}")
                content_text = ""

        elif ext in ("docx",):
            try:
                from services.docx_assets import extract_docx_source, save_source_images
                content_text, source_images = await asyncio.to_thread(extract_docx_source, file_bytes)
                document_extraction = await save_source_images(db, source_images, s.get('userId'), s.get('companyId'))
            except Exception as e:
                logger.warning(f"python-docx extraction failed: {e}")
                raise HTTPException(422, f'Não foi possível preservar o DOCX e suas imagens. {str(e)[:250]}') from e

        elif ext == "pptx":
            from services.pptx_text import extract_text
            try:content_text = await asyncio.to_thread(extract_text, file_bytes)
            except ValueError as exc:raise HTTPException(422,str(exc)) from exc

        elif ext in ("ppt", "doc"):
            target = ".pptx" if ext == "ppt" else ".docx"
            raise HTTPException(422, "Formato legado: salve uma cópia como "+target+" e envie novamente. Para conversão visual, use Import PPT → SlideKiln.")

        else:
            content_text = file_bytes.decode("utf-8", errors="ignore")

    # For PDFs we store the raw bytes in GridFS (bucket "pdf_imports") so the
    # user can later regenerate in "Modo Fiel" without re-uploading. We don't
    # embed the bytes in the session document (MongoDB 16MB limit).
    pdf_gridfs_id = None
    if ext == "pdf" and file_bytes:
        try:
            from motor.motor_asyncio import AsyncIOMotorGridFSBucket
            pdf_bucket = AsyncIOMotorGridFSBucket(db, bucket_name="pdf_imports")
            pdf_gridfs_id = await pdf_bucket.upload_from_stream(
                f"session_{session_id}.pdf",
                file_bytes,
                metadata={"session_id": session_id, "file_name": file_name}
            )
        except Exception as e:
            logger.warning(f"PDF GridFS save failed (Modo Fiel will require re-upload): {e}")

    set_doc = {
        "contentText": content_text,
        "fileName": file_name,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    if pdf_gridfs_id:
        set_doc["rawFileGridFS"] = str(pdf_gridfs_id)
    set_doc['documentExtraction'] = document_extraction

    # For PDFs: mark the session as ready-for-Modo-Fiel. Image extraction is
    # NO LONGER done automatically because it was unreliable in production
    # (Cloudflare 520 timeouts, Tesseract hangs). Users choose Modo Fiel
    # explicitly, which is predictable and fast.
    if ext == "pdf" and file_bytes:
        set_doc["pdfExtractionStatus"] = {
            "status": "pdf_ready",
            "message": "PDF recebido. Use Modo Fiel para gerar o curso.",
            "progress": 0,
            "startedAt": datetime.now(timezone.utc).isoformat(),
        }

    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": set_doc}
    )

    return {
        "status": "ok",
        "contentLength": len(content_text),
        "fileName": file_name,
        "pdfReady": ext == "pdf" and bool(file_bytes),
        "sourceImageCount": len((document_extraction or {}).get('images', [])),
    }



@router.post("/agent/sessions/{session_id}/analyze")
async def agent_analyze(session_id: str, background_tasks: BackgroundTasks, force: bool = False, resume: bool = False, request_id: Optional[str] = None, user: dict = Depends(require_agent_access)):
    """Step 1: Analyze content with AI (async background processing to avoid 504 timeout)."""
    s = await _owned_diagnostic_session(session_id,user)
    if s.get('pilot'):
        return {'status':'already_done','analysis':s.get('analysis') or {},'message':'O piloto reutiliza a análise original; nenhuma chamada de IA foi iniciada.'}
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        return {'status':'already_done','analysis':s.get('analysis') or {},'message':'Estruturação Didática usa a auditoria dos originais; não executa análise criativa de conteúdo.'}
    if (force or resume) and not request_id:raise HTTPException(400,'Atualize o Agente antes de confirmar uma nova tentativa.')
    if request_id:
        try:uuid.UUID(request_id)
        except ValueError:raise HTTPException(400,'Identificador de solicitação inválido.') from None
    if not s:
        raise HTTPException(404, "Session not found")

    # PDF still being processed in background? Ask the client to wait.
    status_info = s.get("pdfExtractionStatus") or {}
    if status_info.get("status") == "processing":
        raise HTTPException(
            425,  # Too Early
            "O PDF ainda esta sendo processado. Aguarde a extracao terminar antes de analisar."
        )

    if not (s.get("contentText") or "").strip():
        # PDF extracted but no text? (likely a fully scanned PDF where PyPDF2
        # found nothing and the background OCR is still running, or finished
        # with no readable text.)
        if status_info.get("status") in ("done", "error"):
            raise HTTPException(
                400,
                "Nao foi possivel extrair texto do arquivo. Use 'Modo Fiel' para gerar slides a partir das imagens das paginas, ou envie um conteudo com texto."
            )
        raise HTTPException(400, "Nenhum conteudo recebido para analisar.")

    # If already analyzed, return cached result — unless the author asked
    # for a redo (?force=1, wizard "Reanalisar"). Any post-analysis step
    # counts as cached so resumed sessions don't re-bill the LLM.
    if (not force and s.get("analysis")
            and s.get("step") in ("analyzed", "configured", "structured",
                                  "storyboarded", "generated")):
        return s["analysis"]

    from services.analysis_jobs import acquire,execute,now as analysis_now
    database=_get_bg_db()
    decision=await asyncio.to_thread(acquire,database,s,force,resume,request_id=request_id)
    if decision['status']=='cached':
        # Reattach durable output without making another provider request.
        await db.agent_sessions.update_one({'id':session_id,'contentText':s['contentText'],'updatedAt':s.get('updatedAt')},
            {'$set':{'analysis':decision['analysis'],'step':'analyzed','error':None,'updatedAt':analysis_now().isoformat()}})
        return decision['analysis']
    if decision['status']!='claimed':return decision
    run=decision['run']
    changed=await db.agent_sessions.update_one({'id':session_id,'contentText':s['contentText'],'updatedAt':s.get('updatedAt')},
        {'$set':{'step':'analyzing','analysisRunId':run['runId'],'analysisInputHash':run['fingerprint'],
                 'analysisRecovery':None,'error':None,'updatedAt':analysis_now().isoformat()}})
    if not changed.matched_count:
        await asyncio.to_thread(database.agent_analysis_runs.update_one,{'_id':session_id,'runId':run['runId']},
            {'$set':{'status':'failed','leaseUntil':analysis_now()}})
        raise HTTPException(409,'O rascunho mudou antes da análise. Atualize a tela; nenhuma chamada foi enviada.')
    from services.ai_agent import analyze_content
    import threading
    threading.Thread(target=execute,args=(database,s,run,analyze_content),daemon=True).start()

    return {"status": "processing", "message": "Analise iniciada em segundo plano..."}

from services.storytelling_context import ContextRequest

@router.post('/agent/sessions/{session_id}/suggest-storytelling-context')
async def suggest_storytelling_context(session_id:str,body:ContextRequest,user:dict=Depends(require_agent_access)):
    session=await _owned_diagnostic_session(session_id,user)
    from services.storytelling_context import suggest
    return await suggest(db,session,body,user.get('user_id'))

@router.post("/agent/sessions/{session_id}/configure")
async def agent_configure(session_id: str, data: AgentConfigUpdate, user: dict = Depends(require_agent_access)):
    """Set course configuration parameters."""
    s = await _owned_diagnostic_session(session_id,user)
    if not s:
        raise HTTPException(404, "Session not found")

    config = data.model_dump(exclude_unset=True)
    if config.get('contentMode')=='didactic_structuring' and (not s.get('didacticSources') or s.get('projectId')):
        raise HTTPException(409,'Estruturação Didática exige os arquivos originais em um novo rascunho; não altera cursos existentes.')
    if config.get('contentMode')=='didactic_structuring':
        config.update(narrativeMode='standard',visualCourseMode='standard',narrationEnabled=False,didacticHighlights=False,lessonBlockSuggestions=False)
        if s.get('pedagogyPolicyVersion')==1 or (s.get('config') or {}).get('pedagogyComposition') is True:
            config['pedagogyComposition']=True
    from services.simulator_permissions import restrict_config
    config=restrict_config(config,user)
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {"config": config, "step": "configured", "updatedAt": datetime.now(timezone.utc).isoformat()}}
    )
    return {"status": "ok", "config": config}

@router.post("/agent/sessions/{session_id}/generate-structure")
async def agent_generate_structure(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
    """Step 2: Generate course structure (async background to avoid 504 timeout)."""
    s = await _owned_diagnostic_session(session_id,user)
    if s.get('pilot'):
        raise HTTPException(409,'A seleção do piloto é fixa. Abra o rascunho completo para escolher outra amostra, sem substituir o original.')
    from services.simulator_permissions import restrict_config,restrict_structure
    s['config']=restrict_config(s.get('config'),user)
    if not s:
        raise HTTPException(404, "Session not found")

    # Body may contain a templateId and/or a force flag (wizard redo).
    template_id = None
    force = False
    try:
        body = await request.json()
        template_id = body.get("templateId")
        force = bool(body.get("force"))
    except Exception:
        pass

    # If already structured, return cached result (unless forced redo).
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        from services.didactic_structuring import build_structure
        structure=build_structure(s.get('didacticSources') or [],s['config'])
        await db.agent_sessions.update_one({'id':session_id,'projectId':None},{'$set':{'structure':structure,'storyboard':None,'didacticSourceApproval':None,'step':'structured'}})
        return structure
    if (not force and s.get("structure")
            and s.get("step") in ("structured", "storyboarded", "generated")):
        from services.agent_language import normalize_structure_language
        return restrict_structure(normalize_structure_language(s["structure"], s.get('config')),user)

    # If already generating, check if stuck (> 3 min)
    if s.get("step") == "structuring":
        updated = s.get("updatedAt", "")
        try:
            from datetime import datetime as dt
            cache_time = dt.fromisoformat(updated.replace("Z", "+00:00"))
            age_seconds = (datetime.now(timezone.utc) - cache_time).total_seconds()
            if age_seconds > 180:
                logger.warning(f"Stale structuring step for session {session_id} (age={age_seconds:.0f}s), restarting")
            else:
                return {"status": "processing", "message": "Gerando estrutura..."}
        except Exception:
            return {"status": "processing", "message": "Gerando estrutura..."}

    # Mark as processing
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {"step": "structuring", "updatedAt": datetime.now(timezone.utc).isoformat()}}
    )

    def _sync_generate_structure():
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            if template_id:
                from services.ai_agent import generate_structure_from_template, generate_structure
                structure = loop.run_until_complete(
                    generate_structure_from_template(session_id, s["contentText"], s.get("config", {}), template_id)
                )
                if not structure:
                    structure = loop.run_until_complete(
                        generate_structure(session_id, s["contentText"], s.get("config", {}))
                    )
            else:
                from services.ai_agent import generate_structure
                structure = loop.run_until_complete(
                    generate_structure(session_id, s["contentText"], s.get("config", {}))
                )

            structure=restrict_structure(structure,user)
            _bgdb = _get_bg_db()
            _bgdb.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {"structure": structure, "step": "structured", "updatedAt": datetime.now(timezone.utc).isoformat()}}
            )
            logger.info(f"Structure generation complete for session {session_id}")
        except Exception as e:
            logger.error(f"Structure generation failed for session {session_id}: {e}")
            _bgdb = _get_bg_db()
            _bgdb.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {"step": "structure_error", "error": str(e)[:500], "updatedAt": datetime.now(timezone.utc).isoformat()}}
            )
        finally:
            loop.close()

    import threading
    threading.Thread(target=_sync_generate_structure, daemon=True).start()

    return {"status": "processing", "message": "Gerando estrutura em segundo plano..."}

@router.post('/agent/sessions/{session_id}/didactic-approval')
async def approve_didactic_highlights(session_id:str,data:dict,user:dict=Depends(require_agent_access)):
    from services.didactic_highlights import prepare_storyboard,revision,patch_plan,candidates,config_revision
    s=await _owned_diagnostic_session(session_id,user)
    if (s.get('config') or {}).get('didacticHighlights') is not True:raise HTTPException(400,'Ative Destaques didáticos com IA na configuração.')
    if not s.get('storyboard'):raise HTTPException(400,'Gere e revise o Storyboard antes de confirmar.')
    current=s['storyboard'];prepared=prepare_storyboard(current,s['config']);rev=prepared['didacticPlan']['revision']
    if data.get('action')=='prepare':
        saved=await db.agent_sessions.update_one({'id':session_id,'storyboard':current,'config':s['config']},{'$set':{'storyboard':prepared,'didacticApproval':None}})
        if not saved.matched_count:raise HTTPException(409,'O Storyboard mudou. Atualize a prévia.')
        from services.didactic_highlights import storyboard_review_plan
        items,plan=storyboard_review_plan(prepared,s['config'])
        return {'revision':rev,'rows':plan['rows'][:4],'count':len(items),'storyboard':prepared,'message':'Prévia atualizada sem IA adicional, mídias ou alterações em cursos. Confira todas as telas do Storyboard.'}
    if data.get('action')!='confirm' or data.get('confirm') is not True:raise HTTPException(400,'Confirme explicitamente a prévia.')
    if data.get('revision')!=rev or current!=prepared:raise HTTPException(409,'Salve suas edições e prepare novamente a prévia dos destaques.')
    saved=await db.agent_sessions.update_one({'id':session_id,'storyboard':current,'config':s['config']},{'$set':{'didacticApproval':{'revision':rev,'configRevision':config_revision(s['config']),'userId':user.get('user_id') or user.get('id')}}})
    if not saved.matched_count:raise HTTPException(409,'A versão mudou; atualize a prévia.')
    return {'message':'Destaques confirmados. A geração do curso continua sendo uma ação separada; nenhuma mídia foi gerada.'}

@router.post('/agent/sessions/{session_id}/lesson-block-approval')
async def approve_lesson_blocks(session_id:str,data:dict,user:dict=Depends(require_agent_access)):
    from services.agent_block_motion import review
    session=await _owned_diagnostic_session(session_id,user)
    return await review(db,session,user,data)


@router.post('/agent/sessions/{session_id}/slide-layouts/{action}')
async def agent_slide_layouts(session_id:str,action:str,data:LayoutRequest,user:dict=Depends(require_agent_access),request:Request=None):
    from services.slide_layouts import storyboard_project,preview,agent_token
    session=await _owned_diagnostic_session(session_id,user)
    if action not in ('preview','apply'):raise HTTPException(404,'Ação inválida.')
    if not (session.get('storyboard') or {}).get('slides'):raise HTTPException(422,'Prepare e salve o Storyboard antes de revisar os layouts.')
    if session.get('step') in ('generating_course','generating_media'):raise HTTPException(409,'Aguarde a tarefa em andamento antes de alterar a composição.')
    project=storyboard_project(session['storyboard'],session.get('config') or {})
    from routes.export import _get_external_url
    try:result=preview(project,data,_get_external_url(request))
    except ValueError as exc:raise HTTPException(422,str(exc))
    revision=agent_token(session)
    result['fingerprint']=hashlib.sha256((revision+data.layout+json.dumps(data.slideIds)).encode()).hexdigest()
    if action=='preview':return result
    if not data.confirm or data.fingerprint!=result['fingerprint']:raise HTTPException(409,'O Storyboard ou as opções mudaram. Prepare e confirme nova prévia.')
    if not result['eligible']:raise HTTPException(422,'Nenhum slide compatível.')
    options=dict((session.get('config') or {}).get('slideLayouts') or {})
    for row in result['rows']:
        if row['eligible']:options[row['id']]=data.layout
    config={**(session.get('config') or {}),'slideLayouts':options}
    approved={**session,'config':config}
    stored=await db.agent_sessions.update_one({'id':session_id,'storyboard':session['storyboard'],'config':session.get('config')},{'$set':{'config':config,'slideLayoutApproval':{'revision':agent_token(approved)},'updatedAt':datetime.now(timezone.utc).isoformat()}})
    if stored.matched_count!=1:raise HTTPException(409,'A versão mudou; nenhuma configuração foi sobrescrita.')
    return {'changed':result['eligible'],'config':config,'message':'Layouts confirmados para a próxima geração. Nenhuma mídia ou curso foi gerado.'}

@router.post('/agent/sessions/{session_id}/astryx-layout-suggestions/{action}')
async def agent_astryx_layout_suggestions(session_id:str,action:str,data:SuggestionRequest,
                                          user:dict=Depends(require_agent_access),request:Request=None):
    from services.agent_astryx_suggestions import review,approved_config,snapshot_guard,StaleReview
    from routes.export import _get_external_url

    if action not in ('preview','confirm'):raise HTTPException(404,'Ação inválida.')
    session=await _owned_diagnostic_session(session_id,user)
    if session.get('step') in ('generating_course','generating_media'):
        raise HTTPException(409,'Aguarde a tarefa em andamento antes de rever os layouts.')
    if action=='confirm' and (not data.confirm or not data.fingerprint or data.choices is None or data.gradients is None or not data.revision):
        raise HTTPException(409,'Revise e confirme as escolhas da prévia.')
    try:
        result,plan=await asyncio.to_thread(review,session,data,_get_external_url(request),render=action=='preview')
    except StaleReview as exc:raise HTTPException(409,str(exc))
    except ValueError as exc:raise HTTPException(422,str(exc))
    if action=='preview':return result
    if not result['canConfirm'] or data.fingerprint!=result['fingerprint']:
        raise HTTPException(409,'A seleção mudou. Prepare e confirme a nova prévia.')
    config,approval=approved_config(session,*plan)
    guard={'id':session_id,'userId':user['user_id'],**snapshot_guard(session)}
    updated=await db.agent_sessions.update_one(guard,{'$set':{
        'config':config,'slideLayoutApproval':approval,'updatedAt':datetime.now(timezone.utc).isoformat(),
    }})
    if updated.matched_count!=1:
        raise HTTPException(409,'O rascunho mudou. Nenhuma escolha foi salva; prepare novas sugestões.')
    return {'config':config,'count':result['layoutCount'],
            'message':'Escolhas salvas no rascunho. Nenhum curso ou mídia foi gerado.'}


@router.post('/agent/sessions/{session_id}/practice-pause-approval')
async def approve_practice_pauses(session_id:str,data:dict,user:dict=Depends(require_agent_access)):
    from services.practice_pauses import review
    session=await _owned_diagnostic_session(session_id,user)
    return await review(db,session,user,data)

@router.post("/agent/sessions/{session_id}/generate-storyboard")
async def agent_generate_storyboard(session_id: str, background_tasks: BackgroundTasks, force: bool = False, reuse_only: bool = False, user: dict = Depends(require_agent_access), budget_approval_id: str = None, budget_resume: bool = False, budget_conceptual: bool = False):
    """Step 3: Generate detailed storyboard (runs in thread pool to avoid blocking event loop)."""
    if reuse_only and force:
        raise HTTPException(400,'Recuperação sem IA não permite descartar os lotes salvos.')
    if budget_conceptual and not (budget_approval_id and budget_resume):
        raise HTTPException(409,'Conclusão conceitual exige retomar a aprovação original, sem novo orçamento.')
    s = await _owned_diagnostic_session(session_id, user)
    from services.pilot_continuation import generation_guard
    try:generation_guard(s)
    except ValueError as exc:raise HTTPException(409,str(exc))
    from services.simulator_permissions import restrict_config,restrict_structure
    if not s:
        raise HTTPException(404, "Session not found")
    if not s.get("structure"):
        raise HTTPException(400, "Structure not generated yet")
    original_structure=s['structure']
    if s.get('pilot'):
        from services.agent_pilot import assert_scope
        from services.agent_pilot_budget import consume_storyboard
        try:assert_scope(s)
        except ValueError as exc:raise HTTPException(409,str(exc))
        if restrict_structure(s['structure'],user)!=s['structure']:
            raise HTTPException(403,'Sua permissão atual não permite todas as atividades selecionadas. Revise o piloto antes de aprovar outra produção.')
        if force:raise HTTPException(409,'O piloto não refaz Storyboards automaticamente. Revise a tentativa salva.')
        if s.get('step')=='storyboarding':return {'status':'processing','message':'Acompanhando o piloto em andamento, sem duplicar chamadas.'}
        if s.get('storyboard'):return {'status':'already_done','message':'Storyboard selecionado já salvo; nenhuma geração iniciada.'}
        if not reuse_only:
            await consume_storyboard(db,s,user['user_id'])
    # Validate approval against the saved author snapshot, before adding transient
    # permission flags. Scope-changing permission restrictions still fail above.
    s['config']=restrict_config(s.get('config'),user)
    s['structure']=restrict_structure(s.get('structure') or {},user)
    spend=s.get('storyboardSpendApproval') or {}
    if spend and not reuse_only and not budget_approval_id:
        raise HTTPException(409,'Use a execução com teto aprovado; a geração comum está bloqueada para este orçamento.')
    if budget_approval_id:
        from services.storyboard_jobs import input_fingerprint
        if (force or reuse_only or s.get('pilot') or spend.get('id')!=budget_approval_id or bool(spend.get('consumedAt'))!=budget_resume
                or spend.get('fingerprint')!=input_fingerprint(s.get('contentText',''),s['structure'],s['config'])):
            raise HTTPException(409,'Aprovação ausente, consumida ou incompatível com a estrutura atual. Nenhum envio.')
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        from services.didactic_structuring import build_storyboard
        storyboard=build_storyboard(s['structure'],s['didacticSources'],s['documentExtraction']['assetProjectId'])
        await db.agent_sessions.update_one({'id':session_id,'projectId':None},{'$set':{'storyboard':storyboard,'step':'storyboarded','didacticSourceApproval':None}})
        return {'status':'done'}
    diagnostic_run = await db.simulator_diagnostic_runs.find_one({'_id': session_id, 'status': 'running',
        'updatedAt': {'$gt': datetime.now(timezone.utc)-timedelta(minutes=20)}})
    if diagnostic_run:
        raise HTTPException(409, 'Aguarde a tentativa isolada do simulador antes de retomar o Storyboard.')

    # If storyboard already exists, return it (unless forced redo).
    if (not force and s.get("storyboard")
            and s.get("step") in ("storyboarded", "generated")):
        return {"status": "already_done", "message": "Storyboard already generated"}

    from services.storyboard_jobs import acquire_run, input_fingerprint, BatchStore, StoryboardLeaseLost
    fingerprint = input_fingerprint(s['contentText'], s['structure'], s.get('config', {}))
    run = await asyncio.to_thread(acquire_run, _get_bg_db(), session_id, fingerprint, force)
    if run is None:
        return {"status": "processing", "message": "Já existe uma execução ativa. Acompanhando os lotes salvos."}
    store = BatchStore(_get_bg_db(), session_id, run)
    if budget_approval_id and not budget_resume:
        stamp=datetime.now(timezone.utc).isoformat()
        consumed=await db.agent_sessions.update_one({'id':session_id,'userId':user['user_id'],
            'storyboardSpendApproval.id':budget_approval_id,'storyboardSpendApproval.consumedAt':{'$exists':False}},
            {'$set':{'storyboardSpendApproval.consumedAt':stamp}})
        if consumed.matched_count!=1:
            store.finish('interrupted')
            raise HTTPException(409,'Esta aprovação já foi utilizada. Nenhuma chamada repetida.')
    try:
        changed = await db.agent_sessions.update_one(
            {"id": session_id, 'updatedAt': s.get('updatedAt')},
            {"$set": {"step": "storyboarding", "error": None, "storyboardProgress": None,
                      'storyboardRunId': run['runId'],
                      "updatedAt": datetime.now(timezone.utc).isoformat()}})
        if not changed.matched_count:
            store.finish('interrupted')
            raise HTTPException(409, 'A sessão foi alterada. Reabra a etapa Estrutura antes de retomar.')
    except Exception:
        store.finish('interrupted')
        raise
    run_filter = {'id': session_id, 'storyboardRunId': run['runId'], 'step': 'storyboarding'}
    if budget_approval_id:run_filter['structure']=original_structure

    def _sync_generate():
        """Run storyboard generation in its own event loop inside a thread."""
        import asyncio as _asyncio
        loop = _asyncio.new_event_loop()
        _asyncio.set_event_loop(loop)
        pilot_token = None
        try:
            from services.ai_agent import generate_storyboard
            if s.get('pilot'):
                from services.agent_pilot_budget import active_pilot_budget,PilotTextBudget,recorder
                pilot_token=active_pilot_budget.set(PilotTextBudget(s['pilotStoryboardApproval'],recorder(_get_bg_db(),s)))
            elif budget_approval_id:
                from services.agent_pilot_budget import active_pilot_budget
                from services.storyboard_spend import StoryboardSpendBudget,callbacks,lookup_callback
                record,received=callbacks(_get_bg_db(),session_id,spend,run['runId'],original_structure)
                pilot_token=active_pilot_budget.set(StoryboardSpendBudget(spend,record,received,lookup_callback(_get_bg_db(),session_id,spend),conceptual_only=budget_conceptual))

            async def _progress(batch_num, total, message):
                store.check()
                _bgdb = _get_bg_db()
                _bgdb.agent_sessions.update_one(
                    run_filter,
                    {"$set": {
                        "storyboardProgress": {"batch": batch_num, "total": total, "message": message},
                        "updatedAt": datetime.now(timezone.utc).isoformat()
                    }}
                )

            from services.simulator_diagnostics import diagnostic_scope
            diagnostic_db = _get_bg_db()
            cached = list(diagnostic_db.simulator_diagnostics.find({
                'sessionId': session_id, 'ownerId': s.get('userId'), 'status': {'$in': ['accepted','failed']},
                'expiresAt': {'$gt': datetime.now(timezone.utc)}}))
            from services.simulator_object_images import image_scope
            from contextlib import nullcontext
            artwork_scope = nullcontext() if s.get('pilot') or budget_approval_id else image_scope(diagnostic_db, {'user_id':s.get('userId'),'companyId':s.get('companyId')}, synchronous=True)
            with store, diagnostic_scope(_simulator_diagnostic_sink(diagnostic_db, s), cached), artwork_scope:
                storyboard = loop.run_until_complete(
                    generate_storyboard(session_id, s["contentText"], s["structure"], s.get("config", {}), progress_callback=_progress, checkpoint_store=store, pilot_scope=s.get('pilot'), reuse_only=reuse_only)
                )
                store.check()
                if budget_approval_id:
                    from services.storyboard_inventory import planned_batches
                    expected,_=planned_batches(s['structure'])
                    actual=storyboard.get('slides',[])
                    if len(actual)!=len(expected) or any(a.get('id')!=b.get('id') or a.get('type')!=b.get('type') for a,b in zip(actual,expected)):
                        raise ValueError('O resultado não preservou os IDs, tipos e quantidade dos slides aprovados; curso não alterado.')
                changed = _get_bg_db().agent_sessions.update_one(
                    run_filter,
                    {"$set": {"storyboard": storyboard, "step": "storyboarded", "error": None, "storyboardProgress": None, "updatedAt": datetime.now(timezone.utc).isoformat()}})
                if not changed.matched_count:
                    raise StoryboardLeaseLost('A sessão mudou; o resultado anterior não será sobrescrito.')
                store.finish('completed')
        except Exception as e:
            from services.generation_errors import storyboard_error_message
            logger.exception("Storyboard generation error: session=%s", session_id)
            error_detail = storyboard_error_message(e)
            try:
                _bgdb = _get_bg_db()
                _bgdb.agent_sessions.update_one(
                    run_filter,
                    {"$set": {"step": "structured", "error": error_detail, "storyboardProgress": None, "updatedAt": datetime.now(timezone.utc).isoformat()}}
                )
                store.finish('failed')
            except Exception:
                pass
        finally:
            if pilot_token is not None:
                from services.agent_pilot_budget import active_pilot_budget
                active_pilot_budget.reset(pilot_token)
            loop.close()

    # Run in thread pool - this keeps the main event loop free for other requests
    import threading
    thread = threading.Thread(target=_sync_generate, daemon=True)
    try:
        thread.start()
    except Exception:
        store.finish('interrupted')
        await db.agent_sessions.update_one(run_filter, {'$set': {'step': 'structured', 'error': 'Não foi possível iniciar a geração. Tente retomar.'}})
        raise
    return {"status": "processing", "message": "Storyboard being generated..."}


@router.post('/agent/sessions/{session_id}/recover-storyboard-no-ai')
async def recover_storyboard_no_ai(session_id: str, user: dict = Depends(require_agent_access)):
    """Dedicated path fails closed on older servers that ignore unknown query flags."""
    return await agent_generate_storyboard(session_id, None, force=False, reuse_only=True, user=user)


from routes.storyboard_inventory import register as _register_storyboard_inventory
_register_storyboard_inventory(router)


def _simulator_diagnostic_sink(database, session):
    """Store generated source privately, never in logs or public project assets."""
    def save(record):
        now = datetime.now(timezone.utc)
        database.simulator_diagnostics.replace_one(
            {'_id': session['id'] + ':' + record['generationKey']},
            dict(record, sessionId=session['id'], ownerId=session.get('userId'),
                 updatedAt=now, expiresAt=now + timedelta(days=7)), upsert=True)
    return save


async def _owned_diagnostic_session(session_id, user):
    owner = user.get('user_id')
    if not owner:
        raise HTTPException(401, 'Sua sessão expirou.')
    session = await db.agent_sessions.find_one({'id': session_id, 'userId': owner}, {'_id': 0})
    if not session:
        raise HTTPException(404, 'Sessão não encontrada para este usuário.')
    return session


@router.get('/agent/simulator-diagnostics/sessions')
async def simulator_diagnostic_sessions(user: dict = Depends(require_agent_access)):
    from services.simulator_diagnostics import simulator_sources
    if not user.get('user_id'):
        raise HTTPException(401, 'Sua sessão expirou.')
    sessions = await db.agent_sessions.find({'userId': user['user_id'], 'structure': {'$ne': None}},
        {'_id': 0, 'id': 1, 'config.title': 1, 'structure': 1, 'step': 1, 'error': 1, 'updatedAt': 1}).sort('updatedAt', -1).limit(20).to_list(20)
    return [{'id': s['id'], 'title': s.get('config', {}).get('title') or (s.get('structure') or {}).get('title') or 'Curso',
             'error': s.get('error'), 'step': s.get('step'),
             'simulators': [{'index': index, 'title': source.get('title', 'Simulador')} for index, source in simulator_sources(s)]}
            for s in sessions]


@router.get('/agent/sessions/{session_id}/simulator-diagnostics')
async def get_simulator_diagnostics(session_id: str, full: bool = False, user: dict = Depends(require_agent_access)):
    await _owned_diagnostic_session(session_id, user)
    projection = {'_id': 0, 'ownerId': 0}
    if not full:
        projection.update({'result': 0, 'attempts.document': 0, 'attempts.review': 0})
    records = await db.simulator_diagnostics.find({'sessionId': session_id, 'ownerId': user['user_id'],
        'expiresAt': {'$gt': datetime.now(timezone.utc)}}, projection).sort('updatedAt', -1).limit(3).to_list(3)
    run = await db.simulator_diagnostic_runs.find_one({'_id': session_id, 'ownerId': user['user_id']}, {'_id': 0, 'ownerId': 0})
    if run and run.get('status') == 'running':
        terminal = next((record for record in records if record.get('status') in ('accepted', 'failed')
            and record.get('generatorSessionId') == f"{session_id}_visual_simulator_{run['slideIndex']}"
            and record['updatedAt'].replace(tzinfo=timezone.utc) >= run['updatedAt'].replace(tzinfo=timezone.utc)), None)
        if terminal:
            update = {'status': terminal['status'], 'error': terminal.get('error'), 'updatedAt': terminal['updatedAt']}
            await db.simulator_diagnostic_runs.update_one({'_id': session_id, 'runId': run['runId'], 'status': 'running'}, {'$set': update})
            run = dict(run, **update)
    if run and run.get('status') == 'running' and run['updatedAt'].replace(tzinfo=timezone.utc) < datetime.now(timezone.utc)-timedelta(minutes=20):
        run = dict(run, status='failed', error='A tentativa foi interrompida ou excedeu o tempo. Você pode tentar novamente.')
    return {'records': records, 'run': run}


class SimulatorDiagnosticRetry(BaseModel):
    slideIndex: int = Field(ge=0, le=1000)


@router.post('/agent/sessions/{session_id}/simulator-diagnostics/retry', status_code=202)
async def retry_simulator_diagnostic(session_id: str, body: SimulatorDiagnosticRetry, user: dict = Depends(require_agent_access)):
    from services.simulator_permissions import require_simulators
    require_simulators(user)
    from services.simulator_diagnostics import simulator_sources
    session = await _owned_diagnostic_session(session_id, user)
    source = dict(simulator_sources(session)).get(body.slideIndex)
    if source is None:
        raise HTTPException(400, 'Escolha um simulador existente na estrutura.')
    if session.get('step') == 'storyboarding':
        raise HTTPException(409, 'O Storyboard já está sendo gerado. Aguarde a conclusão.')
    from pymongo.errors import DuplicateKeyError
    now = datetime.now(timezone.utc)
    run_id = str(uuid.uuid4())
    try:
        claimed = await db.simulator_diagnostic_runs.update_one(
            {'_id': session_id, '$or': [{'status': {'$ne': 'running'}}, {'updatedAt': {'$lt': now-timedelta(minutes=20)}}]},
            {'$set': {'ownerId': user['user_id'], 'status': 'running', 'runId': run_id,
                      'slideIndex': body.slideIndex, 'title': source.get('title'), 'error': None, 'updatedAt': now}}, upsert=True)
    except DuplicateKeyError:
        raise HTTPException(409, 'Já existe uma tentativa em andamento para este curso.')
    if not (claimed.modified_count or claimed.upserted_id):
        raise HTTPException(409, 'Já existe uma tentativa em andamento.')

    def work():
        from services.simulator_diagnostics import diagnostic_scope, simulator_request
        from services.visual_simulators import generate_visual_simulator
        database = _get_bg_db()
        loop = asyncio.new_event_loop()
        try:
            cached = list(database.simulator_diagnostics.find({'sessionId': session_id, 'ownerId': user['user_id'],
                'status': {'$in': ['accepted','failed']}, 'expiresAt': {'$gt': datetime.now(timezone.utc)}}))
            from services.source_coverage import batch_source
            from services.simulator_object_images import image_scope
            prompt, context = simulator_request(source, batch_source(session.get('contentText', ''), [source]), session.get('config', {}))
            with diagnostic_scope(_simulator_diagnostic_sink(database, session), cached), image_scope(database, {'user_id':session.get('userId'),'companyId':session.get('companyId')}, synchronous=True):
                loop.run_until_complete(generate_visual_simulator(prompt, context, f'{session_id}_visual_simulator_{body.slideIndex}'))
            update = {'status': 'accepted', 'error': None}
        except Exception as exc:
            update = {'status': 'failed', 'error': str(exc)[:12000]}
            logger.warning('Simulator diagnostic retry failed: session=%s slide=%s type=%s', session_id, body.slideIndex, type(exc).__name__)
        update['updatedAt'] = datetime.now(timezone.utc)
        database.simulator_diagnostic_runs.update_one({'_id': session_id, 'runId': run_id}, {'$set': update})
        loop.close()
    import threading
    threading.Thread(target=work, daemon=True).start()
    return {'status': 'running', 'runId': run_id}


@router.post("/agent/generate-bg-image")
async def agent_generate_bg_image(data: dict):
    """Generate a background image using Gemini Nano Banana based on a text prompt."""
    prompt = data.get("prompt", "")
    if not prompt:
        raise HTTPException(400, "Prompt required")
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
        import uuid as _uuid
        emergent_key = os.environ.get("OPENAI_API_KEY", "").strip() or os.environ.get("EMERGENT_LLM_KEY", "").strip()
        chat = LlmChat(
            api_key=emergent_key,
            session_id=f"bg_{_uuid.uuid4().hex[:8]}",
            system_message="You are an image generator.",
        ).with_model("gemini", "gemini-3-pro-image-preview").with_params(modalities=["image", "text"])

        full_prompt = f"Abstract artistic background for presentation slide: {prompt}. No text, no watermarks, smooth gradients, professional, suitable as slide background."
        text_resp, images = await chat.send_message_multimodal_response(UserMessage(text=full_prompt))
        if images and len(images) > 0:
            img_bytes = base64.b64decode(images[0]['data'])
            import hashlib
            seed = hashlib.md5(prompt.encode(), usedforsecurity=False).hexdigest()[:10]
            fname = f"bg_ai_{seed}.png"
            fpath = os.path.join(str(PROJECTS_DIR), "bg_temp", fname)
            os.makedirs(os.path.dirname(fpath), exist_ok=True)
            with open(fpath, "wb") as f:
                f.write(img_bytes)
            
            # Persist in MongoDB for production environments with ephemeral storage
            try:
                from services.asset_store import store_asset_async
                await store_asset_async(db, "bg_temp", fname, fpath)
            except Exception as e:
                logger.warning(f"Failed to persist BG image in MongoDB (non-fatal): {e}")
            
            return {"imageUrl": f"/api/projects/bg_temp/assets/{fname}", "imageBase64": f"data:image/png;base64,{images[0]['data']}"}
        raise HTTPException(500, "No image generated")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"BG image generation error: {e}")
        raise HTTPException(500, f"Failed to generate background image: {str(e)}")


@router.get("/agent/sessions/by-project/{project_id}")
async def agent_get_session_by_project(project_id: str,user:dict=Depends(require_agent_access)):
    """Find the agent session associated with a project (for editing media of existing course)."""
    s = await db.agent_sessions.find_one(
        {"projectId": project_id},
        {"_id": 0, "contentText": 0}
    )
    if not s:
        raise HTTPException(404, "No agent session found for this project")
    await _owned_diagnostic_session(s['id'],user)
    return s



@router.post("/agent/sessions/{session_id}/media-config")
async def agent_set_media_config(session_id: str, data: dict, user: dict = Depends(require_agent_access)):
    """Save media and background configuration for each slide."""
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if not has_role(user,'super_admin') and s.get('companyId')!=user.get('companyId'):
        raise HTTPException(404,'Session not found')
    media_config = data.get("mediaConfig", {})
    from services.agent_assessments import media_options
    if not isinstance(media_config,dict):raise HTTPException(422,'Configuração de mídia inválida.')
    for index,media in media_config.items():
        if not isinstance(media,dict):raise HTTPException(422,'Configuração de mídia inválida.')
        if 'interactiveAssessment' in media:
            try:media_options({},media)
            except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    for media in media_config.values():
        if isinstance(media,dict) and media.get('type')=='heygem':
            record=await db.heygem_videos.find_one({'video_id':media.get('heygemVideoId'),
                'companyId':s.get('companyId'),'status':'completed'})
            if not record:raise HTTPException(422,'Selecione um vídeo HeyGem concluído da empresa.')
            media['url']=record['video_url']
    bg_config = data.get("bgConfig", {})
    global_text_color = data.get("globalTextColor", "")
    global_font_size = data.get("globalFontSize", "")
    global_animation = data.get("globalAnimation", "")
    design_template_id = data.get("designTemplateId", "")
    # Brand Library toggle (Wizard step 5): when on, the AI Agent prefers
    # the company's curated imagery over Leonardo/Gemini generations.
    use_brand_library = bool(data.get("useBrandLibrary"))
    brand_library_mode = (data.get("brandLibraryMode") or "preferred").lower()
    if brand_library_mode not in ("preferred", "strict"):
        brand_library_mode = "preferred"
    update_data = {
        "mediaConfig": media_config, "bgConfig": bg_config,
        "globalTextColor": global_text_color, "globalFontSize": global_font_size,
        "globalAnimation": global_animation,
        "useBrandLibrary": use_brand_library,
        "brandLibraryMode": brand_library_mode,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    if design_template_id:
        update_data["config.designTemplateId"] = design_template_id
    if 'astryxAppearance' in data:
        try:
            update_data['config.astryxAppearance'] = AstryxAppearance.model_validate(data['astryxAppearance']).model_dump()
        except ValueError:
            raise HTTPException(422, 'Aparência Astryx inválida. Confira o estilo, a paleta e a cor hexadecimal.')
    await db.agent_sessions.update_one({"id": session_id}, {"$set": update_data})
    return {"status": "ok", "configured": len(media_config), "backgrounds": len(bg_config)}


@router.post("/agent/sessions/{session_id}/media-chat")
async def media_config_chat(session_id: str, data: dict, user: dict = Depends(require_auth)):
    """Conversational chat for the Media Config step (step 5 of the Agent).

    Lets the author tweak per-slide media choices via natural language
    BEFORE clicking "Apply Media Changes". Only mutates `mediaConfig` /
    `bgConfig` — does NOT trigger expensive Leonardo/HeyGen generations
    (those happen in the dedicated endpoint).

    Examples: "troca o avatar de todos os slides para mulher" /
    "use Leonardo em vez de Gemini nos slides 3 ao 5" /
    "desabilita narracao do slide 1".
    """
    message = (data.get("message") or "").strip()
    if not message:
        raise HTTPException(400, "Mensagem vazia")

    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session nao encontrada")

    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        await _owned_diagnostic_session(session_id,user)
        raise HTTPException(409,'Use Ilustrações e atividades da Estruturação Didática; propostas e custos exigem revisão explícita.')
    storyboard = s.get("storyboard") or {}
    slides = storyboard.get("slides") or []
    if not slides:
        raise HTTPException(400, "Session sem storyboard")

    media_config = s.get("mediaConfig") or {}
    bg_config = s.get("bgConfig") or {}

    # Build a compact context for the LLM
    slides_summary = [
        {
            "index": i,
            "title": (sl.get("title") or "")[:80],
            "media": media_config.get(str(i), {}),
            "bg": bg_config.get(str(i), {}),
        }
        for i, sl in enumerate(slides[:50])
    ]

    system_prompt = """Voce e um assistente conversacional para configuracao de midias de um curso e-learning.

Seu trabalho: interpretar pedidos do autor sobre a configuracao de midia POR SLIDE e retornar JSON estruturado com ops que o backend aplica.

## Tipos de op
- `set_image_source`: {slideIndex: int, source: "gemini"|"leonardo"|"none"}
- `set_image_prompt`: {slideIndex: int, prompt: str}
- `set_avatar_enabled`: {slideIndex: int, enabled: bool}
- `set_avatar_voice_gender`: {slideIndex: int, gender: "male"|"female"}
- `set_narration_enabled`: {slideIndex: int, enabled: bool}
- `set_background_color`: {slideIndex: int, color: "#hex"}
- `bulk_set_image_source`: {slideIndices: [int], source: str}
- `bulk_set_avatar`: {slideIndices: [int], enabled: bool}

## Regras
- Indices 0-based. Usuario fala "slide 3", voce converte para 2.
- "todos os slides" = `slideIndices` com TODOS os indices de 0 a N-1.
- "slides 3 ao 5" = [2, 3, 4].
- Se ambiguo, retorne ops=[] e peca esclarecimento.

## Formato
```json
{
  "reply": "Troquei a fonte de imagem de todos os slides para Leonardo.",
  "ops": [
    {"type": "bulk_set_image_source", "slideIndices": [0,1,2,3], "source": "leonardo"}
  ]
}
```
"""

    history = (data.get("history") or [])[-6:]
    user_prompt = (
        f"SLIDES E MIDIA ATUAL:\n{json.dumps(slides_summary, ensure_ascii=False)[:6000]}\n\n"
        f"CONVERSA:\n{json.dumps(history, ensure_ascii=False) if history else '(primeira mensagem)'}\n\n"
        f"AUTOR: {message}"
    )

    # Reuse the storyboard_chat LLM caller pattern
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
        emergent_key = os.environ.get("OPENAI_API_KEY", "").strip() or os.environ.get("EMERGENT_LLM_KEY", "").strip()
        llm_chat_obj = LlmChat(
            api_key=emergent_key,
            session_id=f"media_chat_{session_id}_{uuid.uuid4().hex[:6]}",
            system_message=system_prompt,
        ).with_model("openai", os.environ.get("OPENAI_TEXT_MODEL", "gpt-4o"))
        raw = await llm_chat_obj.send_message(UserMessage(text=user_prompt))
    except Exception as e:
        logger.warning(f"media_chat LLM error: {e}")
        try:
            from emergentintegrations.llm.chat import LlmChat, UserMessage
            emergent_key = os.environ.get("OPENAI_API_KEY", "").strip() or os.environ.get("EMERGENT_LLM_KEY", "").strip()
            llm_chat_obj = LlmChat(
                api_key=emergent_key,
                session_id=f"media_chat_{session_id}_{uuid.uuid4().hex[:6]}",
                system_message=system_prompt,
            ).with_model("openai", "gpt-4o")
            raw = await llm_chat_obj.send_message(UserMessage(text=user_prompt))
        except Exception as e2:
            raise HTTPException(500, f"LLM error: {str(e2)[:100]}")

    # Parse
    parsed = None
    m = re.search(r"```json\s*([\s\S]*?)```", raw)
    if m:
        try:
            parsed = json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass
    if parsed is None:
        try:
            parsed = json.loads(raw.strip())
        except json.JSONDecodeError:
            parsed = {"reply": raw[:500], "ops": []}

    reply = parsed.get("reply") or "Entendi."
    ops = parsed.get("ops") or []

    applied = []
    for op in ops:
        try:
            t = op.get("type")
            if t == "set_image_source":
                idx = str(int(op["slideIndex"]))
                mc = media_config.setdefault(idx, {})
                mc["type"] = str(op.get("source", "gemini"))
                applied.append({"type": t, "slideIndex": int(idx)})
            elif t == "set_image_prompt":
                idx = str(int(op["slideIndex"]))
                mc = media_config.setdefault(idx, {})
                mc["prompt"] = str(op.get("prompt", ""))
                applied.append({"type": t, "slideIndex": int(idx)})
            elif t == "set_avatar_enabled":
                idx = str(int(op["slideIndex"]))
                mc = media_config.setdefault(idx, {})
                mc["avatarEnabled"] = bool(op.get("enabled"))
                applied.append({"type": t, "slideIndex": int(idx)})
            elif t == "set_avatar_voice_gender":
                idx = str(int(op["slideIndex"]))
                mc = media_config.setdefault(idx, {})
                mc["voiceGender"] = str(op.get("gender", "female"))
                applied.append({"type": t, "slideIndex": int(idx)})
            elif t == "set_narration_enabled":
                idx = str(int(op["slideIndex"]))
                mc = media_config.setdefault(idx, {})
                mc["narrationEnabled"] = bool(op.get("enabled"))
                applied.append({"type": t, "slideIndex": int(idx)})
            elif t == "set_background_color":
                idx = str(int(op["slideIndex"]))
                bc = bg_config.setdefault(idx, {})
                bc["color"] = str(op.get("color", "#ffffff"))
                applied.append({"type": t, "slideIndex": int(idx)})
            elif t == "bulk_set_image_source":
                src = str(op.get("source", "gemini"))
                for i in (op.get("slideIndices") or []):
                    idx = str(int(i))
                    mc = media_config.setdefault(idx, {})
                    mc["type"] = src
                applied.append({"type": t, "count": len(op.get("slideIndices") or [])})
            elif t == "bulk_set_avatar":
                enabled = bool(op.get("enabled"))
                for i in (op.get("slideIndices") or []):
                    idx = str(int(i))
                    mc = media_config.setdefault(idx, {})
                    mc["avatarEnabled"] = enabled
                applied.append({"type": t, "count": len(op.get("slideIndices") or [])})
        except (ValueError, TypeError, KeyError) as e:
            logger.warning(f"media_chat skipped op {op}: {e}")
            continue

    if applied:
        await db.agent_sessions.update_one(
            {"id": session_id},
            {"$set": {
                "mediaConfig": media_config,
                "bgConfig": bg_config,
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }}
        )

    return {
        "reply": reply,
        "ops": applied,
        "opsProposed": len(ops),
        "mediaConfig": media_config,
        "bgConfig": bg_config,
    }


@router.post("/agent/sessions/{session_id}/apply-media-changes")
async def apply_media_changes(session_id: str, data: dict, user: dict = Depends(require_agent_access)):
    """Apply media config changes (backgrounds, animations, text color) to an existing project.
    Supports changedSlides parameter to only update specific slides."""
    project_id = data.get("projectId")
    if not project_id:
        raise HTTPException(400, "projectId is required")

    # changedSlides: list of slide indices that were modified, or None for all
    changed_slides = data.get("changedSlides")  # None = apply to all, [] = none, [0,2,5] = specific

    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if not has_role(user,'super_admin') and s.get('companyId')!=user.get('companyId'):
        raise HTTPException(404,'Session not found')

    project = await load_authorized_project(project_id,user)
    if not project:
        raise HTTPException(404, "Project not found")

    bg_config = s.get("bgConfig") or {}
    global_text_color = s.get("globalTextColor") or ""
    global_font_size = s.get("globalFontSize") or ""
    global_animation = s.get("globalAnimation") or ""
    media_config = s.get("mediaConfig") or {}
    slides = project.get("course", {}).get("slides", [])
    storyboard = s.get("storyboard") or {}
    storyboard_slides = storyboard.get("slides", []) if isinstance(storyboard, dict) else []
    updated_count = 0
    kling_tasks = []

    # Design template support - apply visual theme to all slides
    design_template_id = s.get("config", {}).get("designTemplateId", "") or data.get("designTemplateId", "")
    design_token = None
    if design_template_id:
        from services.ai_agent import get_design_template_by_id
        design_token = get_design_template_by_id(design_template_id)

    if design_token and design_token.get('creationOnly') and (project.get('course',{}).get('metadata',{}).get('designTemplateId') != design_template_id):
        raise HTTPException(422, 'Astryx é uma opção para novos cursos; não converte o curso existente.')

    for i, slide in enumerate(slides):
        # Skip slides that were not changed (if changedSlides is specified)
        if changed_slides is not None and i not in changed_slides:
            continue

        changed = False
        idx_str = str(i)

        # Apply background from bgConfig
        bg = bg_config.get(idx_str, {})
        if bg:
            bg_type = bg.get("type", "")
            if bg_type == "solid":
                slide["background"] = bg.get("color", "#FFFFFF")
                slide.pop("backgroundImage", None)
                changed = True
            elif bg_type == "gradient":
                c1 = bg.get("color1", "#1e293b")
                c2 = bg.get("color2", "#10b981")
                direction = bg.get("direction", "to right")
                slide["background"] = f"linear-gradient({direction}, {c1}, {c2})"
                slide.pop("backgroundImage", None)
                changed = True
            elif bg_type in ("image", "ai_image"):
                bg_url = bg.get("imageUrl", "")
                bg_data = bg.get("imageData", "")
                # If we have base64 imageData but no imageUrl, persist it first
                if bg_data and bg_data.startswith("data:image") and not bg_url:
                    try:
                        import hashlib
                        header, b64 = bg_data.split(",", 1)
                        ext = "png"
                        if "jpeg" in header or "jpg" in header:
                            ext = "jpg"
                        seed = hashlib.md5(b64[:200].encode(), usedforsecurity=False).hexdigest()[:12]
                        fname = f"bg_upload_{seed}.{ext}"
                        fpath = os.path.join(str(PROJECTS_DIR), "bg_temp", fname)
                        os.makedirs(os.path.dirname(fpath), exist_ok=True)
                        img_bytes = base64.b64decode(b64)
                        with open(fpath, "wb") as f:
                            f.write(img_bytes)
                        bg_url = f"/api/projects/bg_temp/assets/{fname}"
                        # Persist to MongoDB for production
                        try:
                            from services.asset_store import store_asset_async
                            await store_asset_async(db, "bg_temp", fname, fpath)
                        except Exception as pe:
                            logger.warning(f"Failed to persist uploaded BG to MongoDB: {pe}")
                    except Exception as e:
                        logger.error(f"Failed to save uploaded BG image: {e}")
                if bg_url:
                    slide["backgroundImage"] = bg_url
                    slide["backgroundOpacity"] = bg.get("opacity", 0.3)
                    changed = True

        # Apply global text color
        if global_text_color:
            for el in slide.get("elements", []):
                if el.get("type") in ("html", "text"):
                    if not el.get("style"):
                        el["style"] = {}
                    el["style"]["color"] = global_text_color
                    changed = True

        # Apply global font size scale
        if global_font_size:
            scale = int(global_font_size) / 100.0
            import re as _re
            for el in slide.get("elements", []):
                if el.get("type") in ("html", "text") and el.get("htmlContent"):
                    def _scale_font(m):
                        orig = float(m.group(1))
                        return f"font-size:{round(orig * scale)}px"
                    el["htmlContent"] = _re.sub(r'font-size:\s*(\d+(?:\.\d+)?)px', _scale_font, el["htmlContent"])
                    changed = True

        # Apply global animation
        if global_animation:
            stagger_idx = 0
            for el in slide.get("elements", []):
                if el.get("type") in ("html", "text"):
                    el["animation"] = {
                        "type": "entrance",
                        "effect": global_animation,
                        "duration": 0.5,
                        "delay": stagger_idx * 0.2,
                    }
                    el["animations"] = [{
                        "type": "entrance",
                        "effect": global_animation,
                        "duration": 0.5,
                        "startTime": (el.get("startTime", 0) or 0) + stagger_idx * 0.2,
                    }]
                    stagger_idx += 1
                    changed = True

        # Apply design template styling (headers, fonts, backgrounds, corner radius)
        if design_token:
            _apply_design_token_to_slide(slide, design_token, storyboard_slides[i] if i < len(storyboard_slides) else {})
            changed = True

        # Apply media config (AI image generation, video embeds, etc.)
        mc = media_config.get(idx_str, {})
        media_type = mc.get("type", "")

        if media_type == "ai_image":
            # Generate AI image for this slide
            sb_slide = storyboard_slides[i] if i < len(storyboard_slides) else {}
            kw = sb_slide.get("imageKeywords", slide.get("title", "education"))
            try:
                from services.ai_agent import _fetch_stock_image
                img_url = await _fetch_stock_image(
                    kw, str(PROJECTS_DIR), project_id, slide_context=sb_slide
                )
                if img_url:
                    # Find existing image element and update, or add one
                    img_found = False
                    for el in slide.get("elements", []):
                        if el.get("type") == "image":
                            el["src"] = img_url
                            el["content"] = img_url
                            img_found = True
                            break
                    if not img_found:
                        from models import generate_id
                        # Add image element and resize text to two-column layout
                        slide.setdefault("elements", [])
                        slide["elements"].append({
                            "id": generate_id(), "type": "image",
                            "x": 1160, "y": 90, "width": 700, "height": 440,
                            "src": img_url, "content": img_url,
                            "style": {"borderRadius": "12px"}, "startTime": 0,
                            "animations": [{"id": generate_id(), "type": "entrance", "effect": "fade", "trigger": "withPrevious", "duration": 0.5, "delay": 0.3}],
                        })
                        # Resize text elements to left column
                        for el in slide.get("elements", []):
                            if el.get("type") in ("html", "text") and el.get("width", 0) > 1200:
                                el["width"] = 1050
                                el["x"] = 60
                    changed = True
                    logger.info(f"AI image generated for slide {i}: {img_url}")
            except Exception as e:
                logger.error(f"Failed to generate AI image for slide {i}: {e}")

        elif media_type == "gallery_image":
            # Use a pre-existing image from the gallery
            gallery_url = mc.get("galleryImageUrl", "")
            if gallery_url:
                img_found = False
                for el in slide.get("elements", []):
                    if el.get("type") == "image":
                        el["src"] = gallery_url
                        el["content"] = gallery_url
                        img_found = True
                        break
                if not img_found:
                    from models import generate_id
                    slide.setdefault("elements", [])
                    slide["elements"].append({
                        "id": generate_id(), "type": "image",
                        "x": 1160, "y": 90, "width": 700, "height": 440,
                        "src": gallery_url, "content": gallery_url,
                        "style": {"borderRadius": "12px"}, "startTime": 0,
                        "animations": [{"id": generate_id(), "type": "entrance", "effect": "fade", "trigger": "withPrevious", "duration": 0.5, "delay": 0.3}],
                    })
                    for el in slide.get("elements", []):
                        if el.get("type") in ("html", "text") and el.get("width", 0) > 1200:
                            el["width"] = 1050
                            el["x"] = 60
                changed = True
                logger.info(f"Gallery image applied to slide {i}: {gallery_url}")

        elif media_type in ("youtube", "vimeo"):
            video_url = mc.get("url", "")
            if video_url:
                from services.ai_agent import _parse_video_url
                video_info = _parse_video_url(video_url)
                if video_info:
                    from models import generate_id
                    embed_url = video_info["embedUrl"]
                    platform = "YouTube" if video_info["type"] == "youtube" else "Vimeo"
                    video_html = f'''<div style="width:100%;height:100%;border-radius:12px;overflow:hidden;background:#000;position:relative;">
<iframe src="{embed_url}" style="width:100%;height:100%;border:none;" allowfullscreen allow="autoplay; encrypted-media"></iframe>
<div style="position:absolute;bottom:0;left:0;right:0;padding:6px 12px;background:linear-gradient(transparent,rgba(0,0,0,0.7));">
<span style="color:rgba(255,255,255,0.6);font-size:11px;">{platform}</span>
</div>
</div>'''
                    # Replace existing image/video or add new
                    replaced = False
                    for el in slide.get("elements", []):
                        if el.get("type") == "image":
                            el["type"] = "html"
                            el["htmlContent"] = video_html
                            el.pop("src", None)
                            el.pop("content", None)
                            replaced = True
                            break
                    if not replaced:
                        slide.setdefault("elements", [])
                        slide["elements"].append({
                            "id": generate_id(), "type": "html",
                            "x": 1160, "y": 90, "width": 700, "height": 440,
                            "htmlContent": video_html,
                            "style": {}, "startTime": 0,
                            "animations": [{"id": generate_id(), "type": "entrance", "effect": "fade", "trigger": "withPrevious", "duration": 0.5, "delay": 0.3}],
                        })
                        for el in slide.get("elements", []):
                            if el.get("type") in ("html", "text") and el.get("width", 0) > 1200:
                                el["width"] = 1050
                                el["x"] = 60
                    changed = True

        elif media_type == "heygem":
            from services.heygem import video_element
            record=await db.heygem_videos.find_one({'video_id':mc.get('heygemVideoId'),
                'companyId':project.get('companyId'),'status':'completed'})
            if not record:raise HTTPException(422,'Selecione um vídeo HeyGem concluído da empresa.')
            element=video_element(record['video_url'])
            slide.setdefault('elements',[])
            previous=next((e for e in slide['elements'] if e.get('type')=='image' or e.get('provider')=='heygem'),None)
            if previous:
                element.update({k:previous[k] for k in ('id','x','y','width','height') if k in previous})
                slide['elements'][slide['elements'].index(previous)]=element
            else:slide['elements'].append(element)
            changed=True

        elif media_type == "none":
            # Remove image/video elements and expand text to full width
            slide["elements"] = [el for el in slide.get("elements", []) if el.get("type") != "image"]
            for el in slide.get("elements", []):
                if el.get("type") in ("html", "text") and el.get("x", 0) <= 80:
                    el["width"] = 1760
                    el["x"] = 80
            changed = True

        elif media_type == "leonardo":
            # Generate image via Leonardo AI
            leo_prompt = mc.get("leonardoPrompt", "")
            sb_slide = storyboard_slides[i] if i < len(storyboard_slides) else {}
            kw = leo_prompt or sb_slide.get("imageKeywords", slide.get("title", "education"))
            try:
                from services.leonardo_ai import generate_and_wait, download_image_to_disk
                from services.asset_store import store_asset_async
                import uuid as _uuid
                leo_urls = await generate_and_wait(prompt=kw, width=1024, height=576, num_images=1)
                if leo_urls:
                    fname = f"leonardo_{_uuid.uuid4().hex[:10]}.png"
                    assets_dir = PROJECTS_DIR / project_id / "assets"
                    assets_dir.mkdir(parents=True, exist_ok=True)
                    dest = str(assets_dir / fname)
                    ok = await download_image_to_disk(leo_urls[0], dest)
                    if ok:
                        # Persist to MongoDB so the image survives K8s pod restarts
                        # (local disk is ephemeral in production).
                        try:
                            persisted = await store_asset_async(db, project_id, fname, dest)
                            if not persisted:
                                logger.error(f"Leonardo image {fname} failed to persist in MongoDB")
                                ok = False
                        except Exception as persist_err:
                            logger.error(f"Leonardo MongoDB persist error for {fname}: {persist_err}")
                            ok = False
                    if ok:
                        img_url = f"/api/projects/{project_id}/assets/{fname}"
                        img_found = False
                        for el in slide.get("elements", []):
                            if el.get("type") == "image":
                                el["src"] = img_url
                                el["content"] = img_url
                                img_found = True
                                break
                        if not img_found:
                            from models import generate_id
                            slide.setdefault("elements", [])
                            slide["elements"].append({
                                "id": generate_id(), "type": "image",
                                "x": 1160, "y": 90, "width": 700, "height": 440,
                                "src": img_url, "content": img_url,
                                "style": {"borderRadius": "12px"}, "startTime": 0,
                                "animations": [{"id": generate_id(), "type": "entrance", "effect": "fade", "trigger": "withPrevious", "duration": 0.5, "delay": 0.3}],
                            })
                            for el in slide.get("elements", []):
                                if el.get("type") in ("html", "text") and el.get("width", 0) > 1200:
                                    el["width"] = 1050
                                    el["x"] = 60
                        changed = True
                        logger.info(f"Leonardo AI image generated for slide {i}: {img_url}")
                        # Auto-save to gallery
                        try:
                            from routes.gallery import auto_save_to_gallery
                            await auto_save_to_gallery(img_url, f"leonardo: {kw}", project_id, "", "", "")
                        except Exception:
                            pass
            except Exception as e:
                logger.error(f"Failed to generate Leonardo image for slide {i}: {e}")

        elif media_type == "kling":
            from services.ai_agent import _build_kling_processing_element
            sb_slide = storyboard_slides[i] if i < len(storyboard_slides) else {}
            # Replace previous visual/Kling result with a fresh durable placeholder.
            kept = []
            for element in slide.get("elements", []):
                html = element.get("htmlContent") or ""
                if element.get("type") in ("image", "video") or "data-kling-slide=" in html:
                    continue
                kept.append(element)
            placeholder = _build_kling_processing_element(slide.get("id", ""))
            kept.append(placeholder)
            slide["elements"] = kept
            for element in slide.get("elements", []):
                if element is not placeholder and element.get("type") in ("html", "text") and element.get("width", 0) > 1200:
                    element["width"] = 960
                    element["x"] = 120

            raw_text = " ".join(
                str(el.get("content") or "") for el in sb_slide.get("elements", [])
                if el.get("content")
            )
            clean_text = re.sub(r'<[^>]+>', ' ', raw_text)
            clean_text = re.sub(r'\s+', ' ', clean_text).strip()
            prompt = (mc.get("klingPrompt") or "").strip() or (
                "Educational cinematic scene for an online course. "
                f"Topic: {slide.get('title', '')}. Scene: {clean_text[:1800]}. "
                "Professional lighting, realistic motion, no captions, no logos."
            )
            duration = max(3, min(15, int(mc.get("duration") or 5)))
            slide["duration"] = float(duration)
            kling_tasks.append({
                "slideIndex": i,
                "slideId": slide.get("id", ""),
                "title": slide.get("title", f"Slide {i+1}"),
                "prompt": prompt[:3072],
                "firstFrameUrl": mc.get("firstFrameUrl") or None,
                "lastFrameUrl": mc.get("lastFrameUrl") or None,
                "resolution": mc.get("resolution", "720p"),
                "aspectRatio": mc.get("aspectRatio", "16:9"),
                "duration": duration,
                "audio": mc.get("audio", "off"),
                "multiShot": bool(mc.get("multiShot", False)),
                "status": "pending",
                "createdAt": datetime.now(timezone.utc).isoformat(),
            })
            changed = True

        # Apply narration config from media config
        narr = mc.get("narration", {})
        if narr.get("enabled") and narr.get("selectedScript") and narr.get("voiceId"):
            # Mark for narration generation
            slide.setdefault("_narrationPending", {
                "script": narr["selectedScript"],
                "voiceId": narr["voiceId"],
            })
            changed = True

        if changed:
            updated_count += 1

    # Save updated slides
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"course.slides": slides, "updatedAt": datetime.now(timezone.utc).isoformat()}}
    )

    if kling_tasks:
        slide_ids = [item["slideId"] for item in kling_tasks]
        await db.projects.update_one(
            {"id": project_id},
            {"$pull": {"klingPending": {"slideId": {"$in": slide_ids}}}},
        )
        await db.projects.update_one(
            {"id": project_id},
            {"$push": {"klingPending": {"$each": kling_tasks}}},
        )
        from services import kling_ai
        if kling_ai.is_configured():
            from routes.kling import submit_project_pending
            asyncio.create_task(submit_project_pending(project_id, kling_tasks))
        else:
            await db.projects.update_one(
                {"id": project_id},
                {"$set": {
                    "klingPending.$[].status": "failed",
                    "klingPending.$[].error": "KLING_API_KEY não configurada no backend.",
                }},
            )

    # Handle narration generation for new narration configs
    narration_tasks = []
    for i, slide in enumerate(slides):
        pending = slide.pop("_narrationPending", None)
        if pending:
            # Check if this slide already has narration audio
            has_narration = any(a.get("type") == "narration" for a in slide.get("audio", []))
            if not has_narration:
                from services.agent_narration import saved_script,MODEL
                script=saved_script(pending['script'])
                narration_tasks.append({
                    "slideIndex": i,
                    "slideId": slide.get("id", ""),
                    "slideTitle": slide.get("title", f"Slide {i+1}"),
                    "text": script,'modelId':MODEL,'scriptHash':hashlib.sha256(script.encode()).hexdigest(),
                    'voiceId':pending.get('voiceId',''),
                    "status": "pending",
                })

    if narration_tasks and ELEVENLABS_API_KEY:
        voice_id = narration_tasks[0].get("voiceId", "") if narration_tasks else ""
        # Get voiceId from first narration config
        for idx_str, mc in media_config.items():
            narr = mc.get("narration", {})
            if narr.get("voiceId"):
                voice_id = narr["voiceId"]
                break
        if voice_id:
            await db.projects.update_one(
                {"id": project_id},
                {"$set": {"narrationPending": narration_tasks, "narrationVoiceId": voice_id,'narrationPlanVersion':1}}
            )
            # Generate narrations in background
            import asyncio
            asyncio.create_task(_generate_narrations(project_id, narration_tasks, voice_id))

    return {"status": "ok", "updatedSlides": updated_count, "projectId": project_id}



@router.post("/agent/sessions/{session_id}/generate-slide-narration")
async def agent_generate_slide_narration(session_id: str, data: dict,user:dict=Depends(require_agent_access)):
    """Generate 3 narration script options for an agent storyboard slide."""
    from emergentintegrations.llm.chat import LlmChat, UserMessage
    emergent_key = os.environ.get('OPENAI_API_KEY', '').strip() or os.environ.get('EMERGENT_LLM_KEY', '').strip()
    if not emergent_key:
        raise HTTPException(500, "AI key not configured")

    s = await _owned_diagnostic_session(session_id,user)
    if not s:
        raise HTTPException(404, "Session not found")
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        raise HTTPException(409,'Este modo não cria nova narração do material-base. Use as atividades e ilustrações com aprovação de custos.')

    storyboard = s.get("storyboard", {})
    slides = storyboard.get("slides", [])
    slide_index = data.get("slideIndex", 0)
    if slide_index >= len(slides):
        raise HTTPException(400, "Invalid slide index")

    slide = slides[slide_index]
    style = data.get("style", "educational")
    language = data.get("language", "português brasileiro")

    # Extract text content from storyboard slide
    text_parts = []
    slide_title = slide.get("title", "")
    if slide_title:
        text_parts.append(f"Título: {slide_title}")
    for el in slide.get("elements", []):
        content = el.get("content", "")
        if content:
            import re as _re
            clean = _re.sub(r'<[^>]+>', '', content).strip()
            if clean:
                text_parts.append(clean)
    narration_script = slide.get("narrationScript", "")
    if narration_script:
        text_parts.append(f"Roteiro sugerido: {narration_script}")

    slide_text = "\n".join(text_parts)

    style_guide = {
        "educational": "educativo e didático, explicando conceitos de forma clara e objetiva",
        "conversational": "conversacional e descontraído, como se estivesse falando com um amigo",
        "formal": "formal e profissional, adequado para ambientes corporativos",
        "friendly": "amigável e acolhedor, criando conexão com o espectador"
    }

    try:
        system_msg = f"""Você é um especialista em criar textos de narração para slides de cursos e apresentações.

Suas diretrizes:
1. Escreva em {language}
2. Use tom {style_guide.get(style, style_guide['educational'])}
3. O texto deve ser adequado para narração em voz alta (TTS)
4. Escreva de forma natural, fluida e envolvente
5. Use pausas naturais (vírgulas, pontos) para dar ritmo
6. O texto deve complementar e explicar o conteúdo do slide
7. Cada opção deve ter entre 2 e 5 frases (ideal para 20-60 segundos de narração)
8. Cada opção deve ter uma abordagem ligeiramente diferente

FORMATO DE RESPOSTA OBRIGATÓRIO:
Retorne exatamente 3 opções, separadas por "---". Cada opção deve conter APENAS o texto de narração, sem numeração, títulos ou marcadores."""

        chat = LlmChat(
            api_key=emergent_key,
            session_id=f"agent-narration-{uuid.uuid4()}",
            system_message=system_msg
        ).with_model("openai", os.environ.get("OPENAI_TEXT_MODEL", "gpt-4o"))

        prompt = f"Crie 3 opções de texto de narração para o seguinte slide:\n\n{slide_text}"
        response = await chat.send_message(UserMessage(text=prompt))

        options = [opt.strip() for opt in response.split("---") if opt.strip()]
        while len(options) < 3:
            options.append(options[-1] if options else "Narração não disponível.")
        options = options[:3]

        return {"options": options, "slideIndex": slide_index, "style": style}
    except Exception as e:
        logger.error(f"Agent narration generation error: {e}")
        raise HTTPException(500, f"Falha ao gerar narração: {str(e)}")



@router.post("/agent/sessions/{session_id}/save-narration-config")
async def agent_save_narration_config(session_id: str, data: dict,user:dict=Depends(require_agent_access)):
    """Save per-slide narration configuration from the Storyboard screen."""
    s = await _owned_diagnostic_session(session_id,user)
    if not s:
        raise HTTPException(404, "Session not found")
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        raise HTTPException(409,'Narração criativa não está habilitada sobre o original neste modo.')

    narration_slides = data.get("narrationSlides", {})
    narration_voice_id = data.get("narrationVoiceId", "")
    narration_enabled = data.get("narrationEnabled", False)

    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "config.narrationEnabled": narration_enabled,
            "config.narrationVoiceId": narration_voice_id,
            "config.narrationSlides": narration_slides,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )

    enabled_count = sum(1 for v in narration_slides.values() if v)
    return {"status": "ok", "enabledSlides": enabled_count}


@router.post("/agent/sessions/{session_id}/save-type-overrides")
async def agent_save_type_overrides(session_id: str, data: dict,user:dict=Depends(require_agent_access)):
    """Save slide type overrides from the Storyboard screen (e.g., avatar_scene -> content)."""
    s = await _owned_diagnostic_session(session_id,user)
    if not s:
        raise HTTPException(404, "Session not found")
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        raise HTTPException(409,'O tipo do bloco original é protegido; revise módulos e atividades no fluxo de Estruturação Didática.')

    type_overrides = data.get("typeOverrides", {})

    # Apply type overrides to the storyboard slides
    storyboard = s.get("storyboard") or {}
    slides = storyboard.get("slides", [])
    for idx_str, new_type in type_overrides.items():
        idx = int(idx_str)
        if 0 <= idx < len(slides):
            slides[idx]["originalType"] = slides[idx].get("type", "content")
            slides[idx]["type"] = new_type

    # Build update dict - only set storyboard.slides if storyboard exists
    update_dict = {
        "config.slideTypeOverrides": type_overrides,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    
    # Only update storyboard.slides if there's an existing storyboard
    if s.get("storyboard") is not None:
        update_dict["storyboard.slides"] = slides
    else:
        # Initialize storyboard with empty slides if it doesn't exist
        update_dict["storyboard"] = {"slides": slides}

    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": update_dict}
    )

    return {"status": "ok", "overrides": len(type_overrides)}


@router.post("/agent/sessions/{session_id}/remaining-cost-estimate")
@router.post("/agent/sessions/{session_id}/cost-estimate", deprecated=True)
async def agent_remaining_cost_estimate(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
    """Read-only quote of the actual saved storyboard plus unsaved media choices."""
    from services.agent_remaining_cost import quote, configured_rates
    from services.film_exchange import usd_brl_reference
    s = await _owned_diagnostic_session(session_id, user)
    if not s:
        raise HTTPException(404, 'Session not found')
    raw = await request.body()
    if len(raw) > 250000: raise HTTPException(413, 'Configuração de mídia muito grande.')
    try:
        body = json.loads(raw) if raw else {}
        if not isinstance(body, dict): raise ValueError('Configuração inválida.')
        media = body.get('mediaConfig')
        if media is not None and (not isinstance(media, dict) or len(media) > 1000 or
                                  any(not isinstance(v, dict) for v in media.values())):
            raise ValueError('Configuração de mídia inválida.')
        proposal = body.get('includeAssessmentImages', False)
        if type(proposal) is not bool: raise ValueError('Escolha se deseja orçar imagens das avaliações.')
        result = quote(s, await usd_brl_reference(), configured_rates(os.environ), media, proposal)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))
    recovery = None
    if s.get('projectId') and (s.get('generationBudgetApproval') or {}).get('consumedAt') and s.get('step') != 'generated':
        from services.agent_generation_recovery import prepare_checkpoint
        recovery = await prepare_checkpoint(s, db, media)
    return {'estimate': result, 'generationRecovery': recovery}


@router.get('/agent/narration-reference')
async def narration_reference(user:dict=Depends(require_agent_access)):
    """Public tariff/FX reference only, authenticated; no audio or account query."""
    from services.agent_remaining_cost import configured_rates
    from services.film_exchange import usd_brl_reference
    from services.agent_narration import MODEL,MAX_CHARACTERS
    return {'model':MODEL,'maxCharacters':MAX_CHARACTERS,'rate':configured_rates(os.environ).get('narration_character'),
            'exchange':await usd_brl_reference(),'generated':False}


@router.post('/agent/sessions/{session_id}/module-assessment-plan')
async def module_assessment_plan(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
    """Dedicated, read-only module protocol; never fall back to a legacy quote."""
    from fastapi.responses import JSONResponse
    from services.module_assessment_context import prepare_quote
    from services.agent_remaining_cost import configured_rates
    from services.film_exchange import usd_brl_reference
    s=await _owned_diagnostic_session(session_id,user)
    if not s:raise HTTPException(404,'Sessão não encontrada.')
    raw=await request.body()
    if len(raw)>250000:raise HTTPException(413,'Configuração de mídia muito grande.')
    try:
        body=json.loads(raw)
        if not isinstance(body,dict):raise ValueError('Consulta inválida.')
        result=prepare_quote(s,body.get('mediaConfig'),await usd_brl_reference(),configured_rates(os.environ),body.get('requestId'))
    except (ValueError,TypeError) as exc:raise HTTPException(400,str(exc))
    return JSONResponse(result,headers={'Cache-Control':'no-store'})


@router.post('/agent/sessions/{session_id}/save-module-assessment-bindings')
async def save_module_assessment_bindings(session_id:str,request:Request,user:dict=Depends(require_agent_access)):
    """Explicit source-bound config write only. No provider, approval or generation."""
    from services.module_assessment_context import save_bindings
    s=await _owned_diagnostic_session(session_id,user)
    if not s:raise HTTPException(404,'Sessão não encontrada.')
    body=await request.json();media=body.get('mediaConfig');revision=body.get('bindingRevision')
    if (not isinstance(media,dict) or len(media)>1000 or any(not isinstance(v,dict) for v in media.values())
        or not isinstance(revision,str) or len(revision)!=64):
        raise HTTPException(400,'Confira a configuração e o vínculo atuais antes de salvar.')
    try:return await save_bindings(db,s,media,revision)
    except (ValueError,TypeError,KeyError) as exc:raise HTTPException(409,str(exc))


@router.post('/agent/sessions/{session_id}/approve-additional-assessment-attempt')
async def approve_additional_assessment_attempt(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
    from services.agent_generation_recovery import prepare_checkpoint
    s = await _owned_diagnostic_session(session_id, user)
    if not s: raise HTTPException(404, 'Session not found')
    body = await request.json()
    current = await prepare_checkpoint(s, db)
    if not current.get('requiresAdditionalApproval') or current.get('id') != body.get('recoveryId'):
        raise HTTPException(409, 'A recuperação mudou ou a tentativa adicional já foi autorizada.')
    if body.get('confirmSingleAdditionalAttempt') is not True:
        raise HTTPException(400, 'Confirme uma única tentativa adicional, incluindo os envios anteriores no limite original.')
    approval = s['generationBudgetApproval']
    extra = {'count': 1, 'revision': approval['revision'], 'afterOperations': s['generationPaidOperations'],
             'approvedAt': datetime.now(timezone.utc).isoformat(), 'approvedBy': user.get('user_id') or user.get('id')}
    result = await db.agent_sessions.update_one({'id': session_id, 'step': s.get('step'),
        'generationBudgetApproval.id': approval['id'], 'generationPaidOperations': s['generationPaidOperations'],
        'generationBudgetApproval.additionalAssessmentAttempt': {'$exists': False}},
        {'$set': {'generationBudgetApproval.additionalAssessmentAttempt': extra}})
    if not result.modified_count: raise HTTPException(409, 'A sessão mudou; nenhuma geração foi iniciada.')
    approval['additionalAssessmentAttempt'] = extra
    return {'approved': True, 'generationRecovery': await prepare_checkpoint(s, db)}


@router.post('/agent/sessions/{session_id}/approve-generation-budget')
async def approve_generation_budget(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
    from services.agent_remaining_cost import quote, configured_rates, money
    from services.agent_generation_budget import LEDGER_KINDS, revision
    from services.film_exchange import usd_brl_reference
    s = await _owned_diagnostic_session(session_id, user)
    if not s: raise HTTPException(404, 'Session not found')
    if s.get('projectId') or s.get('step') == 'generating_course':
        raise HTTPException(409, 'Já há um projeto ou geração nesta sessão. Confira o resultado salvo; não repita a produção.')
    if (s.get('generationBudgetApproval') or {}).get('consumedAt') or s.get('generationPaidOperations'):
        raise HTTPException(409,'Esta produção já tem envios reservados; não haverá aprovação nova ou zeragem automática.')
    body = await request.json()
    media = body.get('mediaConfig')
    if not isinstance(media, dict) or any(not isinstance(v, dict) for v in media.values()):
        raise HTTPException(400, 'Configuração de mídia inválida.')
    from services.pilot_continuation import generation_guard
    try:generation_guard({**s,'mediaConfig':media})
    except ValueError as exc:raise HTTPException(409,str(exc))
    try:
        current = quote(s, await usd_brl_reference(), configured_rates(os.environ), media)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    ceiling = money(body.get('ceilingBrl'))
    if not current['complete'] or current['id'] != body.get('quoteId'):
        raise HTTPException(409, 'O orçamento mudou ou está incompleto. Confira os valores novamente.')
    if ceiling is None or ceiling < money(current['estimatedBrl']):
        raise HTTPException(400, 'O limite autorizado não cobre a estimativa atual.')
    approval = {'id': str(uuid.uuid4()), 'revision': revision(s, media), 'quote': current,
                'ceilingBrl': float(ceiling), 'approvedAt': datetime.now(timezone.utc).isoformat(),
                'approvedBy': user.get('user_id') or user.get('id'),'ledgerVersion':2,'reservedMicroUsd':0,'operationIds':[],
                'ledgerCalls':{k:0 for k in LEDGER_KINDS},
                'ledgerUnits':{k:0 for k in LEDGER_KINDS}}
    changes={'$set': {'generationBudgetApproval': approval}}
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        from services.approved_budgets import snapshot
        changes['$push']={'approvedCostHistory':snapshot('agent_sessions',s,current,
            {'quoteId':current['id'],'revision':approval['revision'],'ceilingBrl':approval['ceilingBrl'],'userId':approval['approvedBy']},approval['approvedAt'])}
    check = {'id': session_id, 'projectId': None, 'step': s.get('step')}
    if (s.get('config') or {}).get('visualCourseMode') == 'comic_course':
        check['comicPortraits'] = s.get('comicPortraits')
    result = await db.agent_sessions.update_one(check, changes)
    if not result.modified_count: raise HTTPException(409, 'A sessão mudou; confira antes de aprovar.')
    return {'approved': True, 'approvalId': approval['id'], 'ceilingBrl': approval['ceilingBrl']}


@router.post("/agent/sessions/{session_id}/generate-course")
async def agent_generate_course(session_id: str, request: Request, user:dict=Depends(require_agent_access)):
    """Step 5: Generate actual Scormfy project from storyboard with media (background thread)."""
    s = await _owned_diagnostic_session(session_id,user)
    from services.pilot_continuation import generation_guard
    try:generation_guard(s)
    except ValueError as exc:raise HTTPException(409,str(exc))
    from services.pedagogical_review import require_ready
    try:require_ready(s)
    except ValueError as exc:raise HTTPException(409,str(exc))
    if s.get('pilot'):
        from services.agent_pilot import assert_scope
        try:assert_scope(s)
        except ValueError as exc:raise HTTPException(409,str(exc))
        if not s.get('generationBudgetApproval'):
            raise HTTPException(409,'Aprove separadamente o orçamento real de mídias deste piloto antes de gerar o curso.')
    if not s:
        raise HTTPException(404, "Session not found")
    if not s.get("storyboard"):
        raise HTTPException(400, "Storyboard not generated yet")
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        from services.didactic_structuring import validate
        try:validate(s,approved=True)
        except ValueError as exc:raise HTTPException(409,str(exc))
        from services.didactic_structuring import validate_media
        try:validate_media(s,s.get('mediaConfig') or {})
        except ValueError as exc:raise HTTPException(409,str(exc))
        if not s.get('generationBudgetApproval'):
            raise HTTPException(409,'Aprove o orçamento em reais na etapa Mídia antes de gerar atividades ou imagens.')
    from services.agent_block_motion import approved_settings
    try:approved_settings(s)
    except ValueError as exc:raise HTTPException(409,str(exc))
    from services.practice_pauses import approved as approved_practice
    try:approved_practice(s)
    except ValueError as exc:raise HTTPException(409,str(exc))
    if (s.get('config') or {}).get('didacticHighlights') is True:
        from services.didactic_highlights import approved,config_revision
        if not approved(s['storyboard'],s.get('didacticApproval')) or (s.get('didacticApproval') or {}).get('configRevision')!=config_revision(s.get('config')):raise HTTPException(409,'Revise e confirme os destaques didáticos no Storyboard antes de gerar o curso.')

    # If already generating, don't start another
    if s.get("step") == "generating_course":
        return {"status": "processing", "message": "Geração do curso já em andamento..."}

    # Optional body: {"mode": "new"|"replace"} — used when regenerating a
    # course from a resumed session. "new" keeps the old project intact;
    # "replace" deletes the old project after the new one is generated.
    mode = None
    resume_plan = False
    recovery_id = None
    reuse_saved_quiz_questions=False
    try:
        body = await request.json()
        mode = (body.get("mode") or "").lower() or None
        resume_plan = body.get('resumePaidPlan') is True
        recovery_id = body.get('recoveryId')
        reuse_saved_quiz_questions=body.get('reuseSavedQuizQuestions') is True
    except Exception:
        pass

    # If already done and the author didn't ask for a redo, return cached.
    if s.get("step") == "generated" and s.get("projectId") and mode not in ("new", "replace"):
        return {"status": "already_done", "projectId": s["projectId"]}

    # Server-side only: the project deleted after a successful "replace"
    # regeneration. Always taken from the session, never from the client.
    replace_project_id = s.get("projectId") if mode == "replace" else None
    from services.slide_layouts import check_agent_approval
    try:check_agent_approval(s)
    except ValueError as exc:raise HTTPException(409,str(exc))
    from services.comic_course import check_approval as check_comic_approval
    try:check_comic_approval(s, replace=mode=='replace')
    except ValueError as exc:raise HTTPException(409,str(exc))
    if replace_project_id and any((s.get('config') or {}).get(key) for key in ('slideLayouts','astryxLayoutGradients')):
        raise HTTPException(409,'Layouts confirmados no Agente criam somente um curso novo. Use a prévia no Editor para cursos existentes.')
    if replace_project_id and (s.get('config') or {}).get('practicePauses') is True:
        raise HTTPException(409,'Pausas para praticar criam somente novos cursos, sem substituir os existentes.')
    if replace_project_id and (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        raise HTTPException(409,'Estruturação Didática cria somente cursos novos; seus cursos existentes são preservados.')
    if replace_project_id and (s.get('config') or {}).get('lessonBlockSuggestions') is True:
        raise HTTPException(409,'A sugestão de pequenos blocos não substitui cursos existentes; crie um novo curso.')

    approval = s.get('generationBudgetApproval')
    from services.agent_narration import plan as saved_narration_plan
    try:narration_selection=saved_narration_plan(s['storyboard'],s.get('config') or {},s.get('mediaConfig'))
    except ValueError as exc:raise HTTPException(409,str(exc))
    if any(not t.get('voiceId') for t in narration_selection):
        raise HTTPException(409,'Escolha e salve a voz dos roteiros antes de iniciar mídias; nenhuma chamada paga foi enviada.')
    if narration_selection and approval and approval.get('quote',{}).get('version')!='remaining-work-v2-saved-narration':
        raise HTTPException(409,'Confira e aprove o orçamento atualizado dos roteiros salvos antes de gerar; nenhuma mídia foi iniciada.')
    recovery = None
    if resume_plan:
        from services.agent_generation_recovery import prepare_checkpoint
        recovery = await prepare_checkpoint(s, db)
        if not recovery.get('available') or recovery.get('id') != recovery_id:
            raise HTTPException(409, recovery.get('reason') or 'A recuperação mudou; confira os arquivos prontos antes de retomar.')
        if recovery.get('savedGameProposal') and not reuse_saved_quiz_questions:
            raise HTTPException(409,'Confirme reutilizar as perguntas salvas do mesmo módulo para montar o jogo sem nova chamada paga.')
        recovery['reuseSavedQuizQuestions']=reuse_saved_quiz_questions
    if approval:
        from services.agent_generation_budget import revision
        if (approval.get('consumedAt') and not recovery) or approval.get('revision') != revision(s) or mode == 'replace':
            raise HTTPException(409, 'Orçamento já utilizado ou configuração alterada. Confira o resultado salvo antes de qualquer nova aprovação.')
        if approval.get('quote', {}).get('comicPortraitPanels'):
            from services.comic_portraits import PANEL_KIND, load_bindings, panel_rate
            if panel_rate(os.environ) != approval['quote']['pricing'].get(PANEL_KIND):
                raise HTTPException(409, 'A integração ou a tarifa dos quadros com caricatura mudou. Revise o orçamento antes de gerar.')
            try:
                await load_bindings(db.agent_comic_portraits, s)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
    claim = {'id': session_id, 'step': s.get('step')}
    update = {'step': 'generating_course', 'courseProgress': {'message': 'Iniciando geração...'}, 'updatedAt': datetime.now(timezone.utc).isoformat()}
    if approval:
        claim['generationBudgetApproval.id'] = approval['id']
        if recovery:
            claim['generationPaidOperations'] = s.get('generationPaidOperations') or []
            update['generationRecoveryManifest'] = recovery
        else:
            claim['generationBudgetApproval.consumedAt'] = {'$exists': False}
            update['generationBudgetApproval.consumedAt'] = update['updatedAt']
    claimed = await db.agent_sessions.update_one(claim, {'$set': update})
    if not claimed.modified_count:
        return {'status': 'processing', 'message': 'A geração já foi iniciada; acompanhe a tarefa existente.'}

    def _sync_generate_course():
        import asyncio as _asyncio
        loop = _asyncio.new_event_loop()
        _asyncio.set_event_loop(loop)
        project = None
        budget_token = None
        try:
            from services.ai_agent import generate_course_from_storyboard
            from motor.motor_asyncio import AsyncIOMotorClient as _MotorClient

            _client = _MotorClient(
                os.environ.get("MONGO_URL"),
                serverSelectionTimeoutMS=30000,
                connectTimeoutMS=30000,
                socketTimeoutMS=120000,
                maxPoolSize=3,
                retryWrites=True,
            )
            _db = _client[os.environ.get("DB_NAME")]

            _s = loop.run_until_complete(_db.agent_sessions.find_one({"id": session_id}, {"_id": 0}))
            from services.slide_layouts import check_agent_approval
            check_agent_approval(_s)
            check_comic_approval(_s, replace=mode=='replace')
            comic_portraits = None
            if (_s.get('generationBudgetApproval') or {}).get('quote', {}).get('comicPortraitPanels'):
                from services.comic_portraits import load_bindings
                from services.agent_generation_budget import revision as current_budget_revision
                if _s['generationBudgetApproval']['revision'] != current_budget_revision(_s):
                    raise ValueError('O vínculo das caricaturas ou a seleção mudou. Nenhum quadro foi enviado.')
                comic_portraits = loop.run_until_complete(load_bindings(_db.agent_comic_portraits, _s))
            if _s.get('generationBudgetApproval'):
                from services.agent_generation_budget import active_budget, PaidPlan,persist_reservation
                import copy as _copy
                source_guard={k:_copy.deepcopy(_s.get(k)) for k in ('config','storyboard','mediaConfig')}
                if comic_portraits:
                    source_guard['comicPortraits'] = _copy.deepcopy(_s['comicPortraits'])
                def record_paid(event):
                    event['at'] = datetime.now(timezone.utc).isoformat()
                    if _s['generationBudgetApproval'].get('ledgerVersion')==2:
                        persist_reservation(_get_bg_db(),session_id,_s['generationBudgetApproval'],event,source_guard)
                        return
                    outcome = _get_bg_db().agent_sessions.update_one(
                        {'id': session_id, 'generationBudgetApproval.id': _s['generationBudgetApproval']['id']},
                        {'$push': {'generationPaidOperations': event}})
                    if not outcome.modified_count: raise ValueError('Não foi possível registrar a operação paga; envio bloqueado.')
                budget_token = active_budget.set(PaidPlan(_s['generationBudgetApproval'], record_paid,
                    previous=_s.get('generationPaidOperations') if recovery else None,
                    recovery=_s.get('generationRecoveryManifest') if recovery else None))
            config = _s.get("config", {})
            if config.get('contentMode')=='didactic_structuring':
                from services.didactic_structuring import validate
                validate(_s,approved=True)
                from services.didactic_structuring import validate_media
                validate_media(_s,_s.get('mediaConfig') or {})
                config={**config,'_sourceAssetProject':_s['documentExtraction']['assetProjectId']}
            from services.agent_block_motion import approved_settings
            lesson_block_plan=approved_settings(_s)
            from services.practice_pauses import approved as approved_practice
            practice_pause_plan=approved_practice(_s)
            if config.get('didacticHighlights') is True:
                from services.didactic_highlights import approved,config_revision
                if not approved(_s.get('storyboard') or {},_s.get('didacticApproval')) or (_s.get('didacticApproval') or {}).get('configRevision')!=config_revision(config):raise ValueError('A versão aprovada dos destaques mudou; revise novamente antes de gerar.')
            media_config = _s.get("mediaConfig", {})
            bg_config = _s.get("bgConfig", {})
            global_text_color = _s.get("globalTextColor", "")
            global_font_size = _s.get("globalFontSize", "")
            global_animation = _s.get("globalAnimation", "")
            from services.agent_project_metadata import project_metadata,with_project_description
            metadata = project_metadata(_s)
            title, desc = metadata['name'], metadata['description']

            from models import Project
            project = Project(**({'id': recovery['projectId']} if recovery else {}), name=title, description=desc)
            project_dir = PROJECTS_DIR / project.id
            (project_dir / "assets").mkdir(parents=True, exist_ok=True)

            # Save project early with "generating" status so images aren't lost on failure
            project.course.metadata.title = title
            project.course.metadata.description = desc
            if config.get("visualCourseMode") == "illustrated_journey":
                project.singlePageMode = True
            project_dict = project.model_dump()
            project_dict["createdAt"] = project.createdAt.isoformat()
            project_dict["updatedAt"] = project.updatedAt.isoformat()
            project_dict["course"]["createdAt"] = project.course.createdAt.isoformat()
            project_dict["course"]["updatedAt"] = project.course.updatedAt.isoformat()
            project_dict["course"]["slides"] = []
            project_dict["createdByAgent"] = True
            project_dict["agentSessionId"] = session_id
            project_dict["status"] = "generating"
            project_dict["userId"] = _s.get("userId")
            project_dict["companyId"] = _s.get("companyId")
            if recovery:
                project_dict = loop.run_until_complete(_db.projects.find_one({'id': project.id, 'agentSessionId': session_id}, {'_id': 0}))
                if not project_dict: raise ValueError('Projeto parcial original indisponível; retomada cancelada.')
                loop.run_until_complete(_db.projects.update_one({'id': project.id, 'agentSessionId': session_id}, {'$set': {'status': 'generating'}, '$unset': {'error': ''}}))
            else:
                loop.run_until_complete(_db.projects.insert_one(project_dict))
            logger.info(f"Early project save: {project.id} (status=generating)")

            # Update progress
            loop.run_until_complete(_db.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {"courseProgress": {"message": "Gerando slides com IA..."}, "projectId": project.id, "updatedAt": datetime.now(timezone.utc).isoformat()}}
            ))

            if _s.get('documentExtraction'):
                from services.docx_assets import copy_source_images
                loop.run_until_complete(copy_source_images(_db, _s['documentExtraction'], project.id))
            course_data = loop.run_until_complete(generate_course_from_storyboard(
                session_id, _s["storyboard"], {**config, '_courseSourceText': _s.get('contentText') or ''},
                project_dir=str(PROJECTS_DIR), project_id=project.id,
                media_config=media_config, bg_config=bg_config,
                global_text_color=global_text_color, global_font_size=global_font_size, global_animation=global_animation,
                design_template_id=config.get("designTemplateId", ""),
                # Brand Library: when the wizard opts in, the picker uses
                # the company's curated imagery before falling back to AI.
                company_id=_s.get("companyId") or "",
                use_brand_library=bool(_s.get("useBrandLibrary") or config.get("useBrandLibrary")),
                brand_library_mode=(_s.get("brandLibraryMode") or config.get("brandLibraryMode") or "preferred"),
                lesson_block_plan=lesson_block_plan,
                practice_pause_plan=practice_pause_plan,
                comic_portraits=comic_portraits,
            ))
            course_data=with_project_description(course_data,desc)
            if config.get('contentMode')=='didactic_structuring':
                course_data['metadata']['didacticSources']=_s['didacticSources']
                course_data['metadata']['didacticIllustrations']=_s.get('didacticIllustrations',[])

            if (course_data.get('metadata') or {}).get('guidedPath') or any(e.get('agentAssessment') for s in course_data.get('slides',[]) for e in s.get('elements',[])):
                # Preserve the generated course before requesting paid images.
                loop.run_until_complete(_db.projects.update_one({'id':project.id}, {'$set':{'course.slides':course_data['slides'], 'course.metadata':course_data['metadata']}}))
                from services.guided_path import populate_assessments
                async def image_progress(done, total):
                    await _db.agent_sessions.update_one({'id':session_id},{'$set':{'courseProgress':{'message':f'Preparando imagens das avaliações interativas: {done}/{total}'}}})
                loop.run_until_complete(populate_assessments(course_data, project_dict, _db, PROJECTS_DIR, image_progress))

            # PDF imports: migrate extracted images from the temp project to the
            # real one, and replace [IMG:filename] markers in slides with real
            # image elements.
            try:
                pdf_meta = _s.get("pdfExtraction") or {}
                if pdf_meta.get("tmpProjectId"):
                    from services.pdf_extractor import (
                        migrate_pdf_assets, replace_img_markers_in_slides,
                    )
                    loop.run_until_complete(migrate_pdf_assets(
                        _db,
                        pdf_meta["tmpProjectId"],
                        project.id,
                        PROJECTS_DIR,
                    ))
                    available = set(pdf_meta.get("assetFilenames", []))
                    image_prefs = (_s.get("pdfPreview") or {}).get("images", {})
                    inserted = replace_img_markers_in_slides(
                        course_data.get("slides", []),
                        project.id,
                        available,
                        image_prefs=image_prefs,
                        total_pdf_pages=pdf_meta.get("totalPages"),
                    )
                    logger.info(
                        f"PDF import post-processing: {inserted} image elements "
                        f"added from {len(available)} extracted assets "
                        f"(user excluded: {sum(1 for p in image_prefs.values() if not p.get('included', True))})"
                    )
            except Exception as pdf_err:
                logger.warning(f"PDF post-processing failed (non-fatal): {pdf_err}")

            loop.run_until_complete(_db.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {"courseProgress": {"message": "Salvando projeto..."}, "updatedAt": datetime.now(timezone.utc).isoformat()}}
            ))

            heygen_pending = course_data.get("heygenPending", [])
            kling_pending = course_data.get("klingPending", [])
            
            # Update project with final course data (project was already created early)
            loop.run_until_complete(_db.projects.update_one(
                {"id": project.id},
                {"$set": {
                    "course.slides": course_data["slides"],
                    "course.metadata": course_data.get("metadata", {}),
                    **({'designTemplateId':'astryx'} if config.get('designTemplateId') == 'astryx' else {}),
                    "singlePageMode": bool(config.get("visualCourseMode") == "illustrated_journey"),
                    "playerTemplate": "visual_journey" if config.get("visualCourseMode") == "illustrated_journey" else "traditional",
                    "course.updatedAt": datetime.now(timezone.utc).isoformat(),
                    "status": "draft",
                    "updatedAt": datetime.now(timezone.utc).isoformat(),
                    "heygenPending": heygen_pending if heygen_pending else [],
                    "klingPending": kling_pending if kling_pending else [],
                }}
            ))

            # Save quiz questions
            for q in course_data.get("quizQuestions", []):
                q["projectId"] = project.id
                q["createdAt"] = datetime.now(timezone.utc).isoformat()
                q["updatedAt"] = datetime.now(timezone.utc).isoformat()
                loop.run_until_complete(_db.questions.insert_one({**q, "_id": q["id"]}))

            # Persist exactly the contextual snapshot embedded in each game.
            # IDs are generated server-side; ownership comes from this project.
            for question in course_data.get("gameQuestions", []):
                record = {**question, "projectId": project.id,
                          "companyId": _s.get("companyId") or ""}
                loop.run_until_complete(_db.game_questions.update_one(
                    {"id": record["id"], "projectId": project.id, "companyId": record["companyId"]},
                    {"$setOnInsert": record}, upsert=True))

            # One ID-remapped queue from saved scripts, identical to pricing.
            from services.agent_narration import queued_tasks
            narration_tasks=queued_tasks(course_data.get('narrationPending',[]))
            narration_count=len(narration_tasks)
            if narration_tasks:
                loop.run_until_complete(_db.projects.update_one({'id':project.id},{'$set':{
                    'narrationPending':narration_tasks,'narrationPlanVersion':1,
                    'narrationBudgetScope':{'sessionId':session_id,'approvalId':(_s.get('generationBudgetApproval') or {}).get('id')},
                    'narrationVoiceId':config.get('narrationVoiceId') or narration_tasks[0].get('voiceId','')}}))

            # Update session with result
            result_data = {
                "projectId": project.id,
                "projectName": title,
                "slidesCount": len(course_data["slides"]),
                "quizCount": len(course_data.get("quizQuestions", [])),
                "assessmentQuestionCount": sum(len((e.get('assessmentConfig') or {}).get('questions',[])) for slide in course_data['slides'] for e in slide.get('elements',[])),
                "assessmentImages": (course_data.get('metadata') or {}).get('guidedAssessmentImages'),
                "heygenPending": len(heygen_pending),
                "klingPending": len(kling_pending),
                "narrationPending": narration_count,
            }
            loop.run_until_complete(_db.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {
                    "projectId": project.id,
                    "step": "generated",
                    "courseProgress": None,
                    "courseResult": result_data,
                    "updatedAt": datetime.now(timezone.utc).isoformat()
                }}
            ))

            # "Substituir": the author chose to replace the previously
            # generated project — delete it now that the new one is live.
            if replace_project_id and replace_project_id != project.id:
                try:
                    loop.run_until_complete(_db.projects.delete_one({"id": replace_project_id}))
                    loop.run_until_complete(_db.project_assets.delete_many({"project_id": replace_project_id}))
                    import shutil as _shutil
                    _shutil.rmtree(str(PROJECTS_DIR / replace_project_id), ignore_errors=True)
                    logger.info(f"Replaced project {replace_project_id} with {project.id} (session {session_id})")
                except Exception as e:
                    logger.warning(f"Failed to delete replaced project {replace_project_id}: {e}")

            # Trigger background tasks (HeyGen, narration, suggestions) in their own threads
            if heygen_pending and HEYGEN_API_KEY:
                import threading
                threading.Thread(target=lambda: asyncio.run(_trigger_heygen_videos(project.id, heygen_pending)), daemon=True).start()
            if kling_pending:
                from services import kling_ai
                if not kling_ai.is_configured():
                    loop.run_until_complete(_db.projects.update_many(
                        {"id": project.id},
                        {"$set": {
                            "klingPending.$[].status": "failed",
                            "klingPending.$[].error": "KLING_API_KEY não configurada no backend.",
                        }},
                    ))
                else:
                    # Keep jobs pending here. The generated-course worker owns
                    # a private asyncio loop, while Kling persistence belongs
                    # to FastAPI's main loop. GeneratedPanel immediately calls
                    # the status endpoint, which atomically claims and submits
                    # pending scenes on the correct loop. This also survives a
                    # Render restart because the pending state is durable.
                    logger.info(
                        "Kling scenes queued for main-loop submission: project=%s count=%s",
                        project.id, len(kling_pending),
                    )
            if narration_tasks and ELEVENLABS_API_KEY:
                voice=config.get('narrationVoiceId') or narration_tasks[0].get('voiceId','')
                if voice:
                    import threading
                    threading.Thread(target=lambda: asyncio.run(_generate_narrations(project.id,narration_tasks,voice)),daemon=True).start()

            # Suggestions in background
            import threading
            if not _s.get('generationBudgetApproval'):
                threading.Thread(target=lambda: asyncio.run(_generate_improvement_suggestions(session_id, project.id)), daemon=True).start()

            # Log usage for reporting
            try:
                slides_count = len(course_data.get("slides", []))
                ai_images_count = sum(1 for s in course_data.get("slides", []) for e in s.get("elements", []) if e.get("type") == "image" and "ai_img" in e.get("src", ""))
                assessment_images_count = (course_data.get('metadata',{}).get('guidedAssessmentImages') or {}).get('ready',0)
                leonardo_images_count = sum(1 for s in course_data.get("slides", []) for e in s.get("elements", []) if e.get("type") == "image" and "leonardo_" in e.get("src", ""))
                from services.agent_remaining_cost import configured_rates
                narration_rate=(configured_rates(os.environ).get('narration_character') or {}).get('unitUsd')
                usage_log = {
                    "id": str(uuid.uuid4()),
                    "type": "course_generation",
                    "userId": _s.get("userId"),
                    "companyId": _s.get("companyId"),
                    "projectId": project.id,
                    "sessionId": session_id,
                    "details": {
                        "slides": slides_count,
                        "aiImages": ai_images_count,
                        "leonardoImages": leonardo_images_count,
                        "narrations": narration_count,
                        "heygenVideos": len(heygen_pending) if heygen_pending else 0,
                        "klingVideos": len(kling_pending) if kling_pending else 0,
                    },
                    "estimatedCost": {
                        "textGeneration": round((len(_s.get("storyboard", {}).get("slides", [])) / 5 + 2) * 0.006, 4),
                        "imageGeneration": round((ai_images_count + assessment_images_count) * 0.02, 4),
                        "leonardoGeneration": round(leonardo_images_count * 0.036, 4),
                        "narration": round(sum(len(t['text']) for t in narration_tasks)*narration_rate,6) if narration_rate is not None else None,
                        "currency": "USD"
                    },
                    "createdAt": datetime.now(timezone.utc).isoformat()
                }
                loop.run_until_complete(_db.usage_logs.insert_one(usage_log))
            except Exception as e:
                logger.warning(f"Failed to log usage (non-fatal): {e}")

            _client.close()
            logger.info(f"Course generation completed for session {session_id}, project {project.id}")

            # Send email notification about course generation
            try:
                from services.email_service import notify_course_generated
                author_id = _s.get("userId")
                if author_id:
                    author = loop.run_until_complete(_get_bg_motor_db())
                    author_doc = loop.run_until_complete(author.users.find_one({"user_id": author_id}, {"_id": 0, "email": 1}))
                    if author_doc and author_doc.get("email"):
                        course_title = project.title or "Curso"
                        slides_ct = len(course_data.get("slides", []))
                        quiz_ct = sum(1 for s in course_data.get("slides", []) if s.get("type") == "quiz")
                        loop.run_until_complete(notify_course_generated(author_doc["email"], course_title, slides_ct, quiz_ct, project.id))
            except Exception as notif_err:
                logger.warning(f"Failed to send course generation notification: {notif_err}")

        except Exception as e:
            err_msg = str(e)
            logger.exception(f"Course generation error: {err_msg}")
            error_detail = "Erro ao gerar curso."
            if "Budget" in err_msg or "budget" in err_msg:
                error_detail = "Orçamento da chave LLM excedido. Acesse Profile > Universal Key > Add Balance para adicionar saldo."
            elif "502" in err_msg or "BadGateway" in err_msg:
                error_detail = "Serviço de IA temporariamente indisponível (502). Tente novamente em alguns minutos."
            elif isinstance(e, ValueError) and ('O game precisa de conteúdo didático' in err_msg or 'Não foi possível gerar questões vinculadas' in err_msg):
                error_detail = 'Falha nas questões do game: ' + err_msg[:450] + '. O storyboard foi preservado.'
            elif isinstance(e, ValueError) and err_msg.startswith('Vídeo com perguntas —'):
                error_detail = err_msg[:650] + ' O storyboard foi preservado; a geração de imagens ainda não foi iniciada.'
            try:
                from motor.motor_asyncio import AsyncIOMotorClient as _MotorClient2
                _c2 = _MotorClient2(os.environ.get("MONGO_URL"), serverSelectionTimeoutMS=10000, maxPoolSize=2)
                _d2 = _c2[os.environ.get("DB_NAME")]
                loop.run_until_complete(_d2.agent_sessions.update_one(
                    {"id": session_id},
                    {"$set": {"step": "media_configured", "error": error_detail, "courseProgress": None, "updatedAt": datetime.now(timezone.utc).isoformat()}}
                ))
                # Mark early-saved project as failed (but keep images)
                if project:
                    loop.run_until_complete(_d2.projects.update_one(
                        {"id": project.id},
                        {"$set": {"status": "error", "error": error_detail, "updatedAt": datetime.now(timezone.utc).isoformat()}}
                    ))
                    logger.info(f"Project {project.id} marked as error - images preserved")
                _c2.close()
            except Exception:
                pass
        finally:
            if budget_token is not None:
                from services.agent_generation_budget import active_budget
                active_budget.reset(budget_token)
            loop.close()

    import threading
    thread = threading.Thread(target=_sync_generate_course, daemon=True)
    thread.start()
    return {"status": "processing", "message": "Geração do curso iniciada..."}


@router.get("/agent/sessions/{session_id}/course-status")
async def agent_course_status(session_id: str):
    """Poll for course generation status."""
    s = await db.agent_sessions.find_one(
        {"id": session_id},
        {"_id": 0, "step": 1, "courseProgress": 1, "courseResult": 1, "error": 1, "projectId": 1}
    )
    if not s:
        raise HTTPException(404, "Session not found")

    if s.get("step") == "generated" and (s.get("courseResult") or s.get("projectId")):
        result = s.get("courseResult", {"projectId": s.get("projectId"), "status": "done"})
        return {"status": "done", **result}
    elif s.get("step") == "generating_course":
        progress = s.get("courseProgress", {})
        return {"status": "processing", "message": progress.get("message", "Gerando...")}
    elif s.get("error"):
        return {"status": "error", "error": s["error"]}
    else:
        return {"status": "unknown", "step": s.get("step")}



async def _generate_improvement_suggestions(session_id: str, project_id: str):
    """Background task: analyze the course creation process and generate improvement suggestions."""
    try:
        _db = await _get_bg_motor_db()

        session = await _db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
        if not session:
            return
        if session.get('generationBudgetApproval'):
            await _db.agent_sessions.update_one({'id': session_id}, {'$set': {
                'suggestionsError': 'Sugestões automáticas não estão no plano aprovado. Nenhuma chamada adicional de IA foi enviada.'}})
            return

        # Build analysis context
        config = session.get("config", {})
        analysis = session.get("analysis", {})
        storyboard = session.get("storyboard", {})
        media_config = session.get("mediaConfig", {})
        bg_config = session.get("bgConfig", {})
        slides_count = len(storyboard.get("slides", []))
        modules_count = len(storyboard.get("modules", []))

        # Collect slide types
        slide_types = {}
        for s in storyboard.get("slides", []):
            t = s.get("type", "unknown")
            slide_types[t] = slide_types.get(t, 0) + 1

        # Media usage
        media_types = {}
        for v in media_config.values():
            t = v.get("type", "none")
            media_types[t] = media_types.get(t, 0) + 1

        # Custom backgrounds
        custom_bg_count = sum(1 for v in bg_config.values() if v.get("type", "default") != "default")

        context = f"""
ANÁLISE DO PROCESSO DE CRIAÇÃO DO CURSO:
- Título: {config.get('title', 'N/A')}
- Template: {config.get('template', 'N/A')}
- Tom: {config.get('tone', 'N/A')}
- Idioma: {config.get('language', 'pt-BR')}
- Módulos: {modules_count}
- Total de slides: {slides_count}
- Tipos de slides: {slide_types}
- Mídias configuradas: {media_types}
- Fundos personalizados: {custom_bg_count}
- Narração habilitada: {config.get('narrationEnabled', False)}
- HeyGen habilitado: {any(v.get('type') == 'heygen' for v in media_config.values())}
- Conteúdo fonte: {analysis.get('contentType', 'texto')}
- Palavras no conteúdo fonte: {analysis.get('wordCount', 'N/A')}
- Tópicos identificados: {', '.join(analysis.get('topics', [])[:5])}
- Nível de complexidade: {analysis.get('complexity', 'N/A')}

ESTRUTURA DOS MÓDULOS:
{chr(10).join(f"- {m.get('title', '?')}: {m.get('slidesCount', '?')} slides" for m in storyboard.get('modules', [])[:10])}
"""

        prompt = f"""Você é um consultor especialista em design instrucional e plataformas de e-learning.
Analise o seguinte processo de criação de curso e gere sugestões de melhoria detalhadas.

{context}

Gere sugestões organizadas nas seguintes categorias. Para cada sugestão, inclua:
- "title": título curto (max 60 chars)
- "description": descrição detalhada (2-3 frases)
- "priority": "alta", "media" ou "baixa"
- "impact": breve descrição do impacto esperado

Responda APENAS em JSON válido com esta estrutura exata:
{{
  "platform_ux": [sugestões para melhorar a experiência do usuário na plataforma Scormfy],
  "platform_features": [sugestões de novas funcionalidades para a plataforma],
  "platform_performance": [sugestões para melhorar performance e confiabilidade],
  "course_content": [sugestões para melhorar a qualidade do conteúdo do curso gerado],
  "course_design": [sugestões para melhorar o design visual do curso],
  "course_pedagogy": [sugestões para melhorar a metodologia pedagógica do curso],
  "course_interactivity": [sugestões de simuladores, jogos educativos e elementos interativos HTML+JS para adicionar ao curso. Tipos de jogos: Forca Educacional (adivinhação de termos), Bate-pênalti com perguntas (quiz esportivo), Jogo de acerto ao alvo (certo x errado), Jogo da memória educativa (cartas pergunta+resposta), Quiz gamificado com barra de energia, Calculadoras temáticas, Flashcards, Drag-and-drop, Linha do tempo interativa. Foco: fixação de conteúdo, engajamento emocional, repetição ativa, feedback imediato]
}}

Gere 2-3 sugestões por categoria, totalizando 14-21 sugestões. Seja específico e actionable."""

        from emergentintegrations.llm.chat import LlmChat, UserMessage
        emergent_key = os.environ.get("OPENAI_API_KEY", "").strip() or os.environ.get("EMERGENT_LLM_KEY", "").strip()

        async def _try_llm(provider, model_name):
            chat = LlmChat(
                api_key=emergent_key,
                session_id=f"suggestions_{session_id}",
                system_message="Você é um consultor especialista em design instrucional e plataformas de e-learning. Responda sempre em JSON válido.",
            ).with_model(provider, model_name)
            return await chat.send_message(UserMessage(text=prompt))

        raw = await _try_llm("openai", os.environ.get("OPENAI_TEXT_MODEL", "gpt-4o"))

        import json
        import re
        # Extract JSON from possible markdown blocks
        json_match = re.search(r"```json\s*([\s\S]*?)```", raw)
        if json_match:
            suggestions = json.loads(json_match.group(1).strip())
        else:
            suggestions = json.loads(raw.strip())

        # Store suggestions
        await _db.agent_sessions.update_one(
            {"id": session_id},
            {"$set": {
                "suggestions": suggestions,
                "suggestionsGeneratedAt": datetime.now(timezone.utc).isoformat(),
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }}
        )
        logger.info(f"Improvement suggestions generated for session {session_id}")
    except Exception as e:
        logger.error(f"Failed to generate suggestions for session {session_id}: {e}")
        try:
            _db = await _get_bg_motor_db()
            await _db.agent_sessions.update_one(
                {"id": session_id},
                {"$set": {"suggestionsError": str(e), "updatedAt": datetime.now(timezone.utc).isoformat()}}
            )
        except Exception:
            pass


@router.get("/agent/sessions/{session_id}/suggestions")
async def agent_get_suggestions(session_id: str):
    """Get improvement suggestions for a session."""
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0, "suggestions": 1, "suggestionsGeneratedAt": 1, "suggestionsError": 1})
    if not s:
        return {"status": "pending"}
    if s.get("suggestions"):
        return {"status": "ready", "suggestions": s["suggestions"], "generatedAt": s.get("suggestionsGeneratedAt")}
    if s.get("suggestionsError"):
        return {"status": "error", "error": s["suggestionsError"]}
    return {"status": "pending"}


@router.post("/agent/sessions/{session_id}/suggestions/regenerate")
async def agent_regenerate_suggestions(session_id: str, background_tasks: BackgroundTasks):
    """Regenerate improvement suggestions on demand."""
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0, "projectId": 1, "step": 1})
    if not s:
        raise HTTPException(404, "Session not found")
    if s.get("step") != "generated":
        raise HTTPException(400, "Course not generated yet")
    # Clear old suggestions
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$unset": {"suggestions": "", "suggestionsError": ""}, "$set": {"updatedAt": datetime.now(timezone.utc).isoformat()}}
    )
    background_tasks.add_task(_generate_improvement_suggestions, session_id, s.get("projectId", ""))
    return {"status": "regenerating"}


async def _trigger_heygen_videos(project_id: str, pending_list: list):
    """Submit on a thread-owned Mongo client; never borrow the FastAPI loop."""
    from motor.motor_asyncio import AsyncIOMotorClient
    worker_client = AsyncIOMotorClient(os.environ.get("MONGO_URL"), serverSelectionTimeoutMS=15000, maxPoolSize=2)
    worker_db = worker_client[os.environ.get("DB_NAME", "scormify")]
    try:
        for item in pending_list:
            video_id = None
            try:
                existing = await worker_db.heygen_videos.find_one({"project_id": project_id, "slide_id": item["slideId"]})
                if existing and existing.get("video_id"):
                    await worker_db.projects.update_one(
                        {"id": project_id, "heygenPending.slideId": item["slideId"]},
                        {"$set": {"heygenPending.$.videoId": existing["video_id"], "heygenPending.$.status": existing.get("status", "processing")}}
                    )
                    continue  # Never submit a second paid job for the same slide.
                claimed = await worker_db.projects.find_one_and_update(
                    {"id": project_id, "heygenPending": {"$elemMatch": {"slideId": item["slideId"], "status": {"$in": [None, "pending"]}}}},
                    {"$set": {"heygenPending.$.status": "submitting"}}
                )
                if not claimed:
                    continue  # Another worker already owns submission (or needs recovery).
                used_transparent = False
                async with httpx.AsyncClient(timeout=60.0) as http_client:
                    response = None

                    # Strategy 1: Try transparent WebM first (v1/video.webm)
                    webm_payload = {
                        "avatar_pose_id": item["avatar_id"],
                        "avatar_style": "normal",
                        "input_text": item["script"],
                        "voice_id": item["voice_id"],
                        "dimension": {"width": 1280, "height": 720},
                    }
                    response = await heygen_v3_request(http_client, 'POST',
                        f"{HEYGEN_BASE_URL}/v1/video.webm",
                        headers=HEYGEN_HEADERS,
                        json=webm_payload,
                    )
                    if response.status_code == 200:
                        used_transparent = True
                        logger.info(f"HeyGen WebM transparent succeeded for slide {item['slideId']}")
                    elif response.status_code in (400, 422):
                        logger.warning(f"WebM transparent failed for slide {item['slideId']} ({response.status_code}): {response.text[:200]}")
                        response = None

                    # Strategy 2: Fallback to standard v2 endpoint
                    if response is None:
                        fallback_payload = {
                            "video_inputs": [{
                                "character": {
                                    "type": "avatar",
                                    "avatar_id": item["avatar_id"],
                                    "avatar_style": "normal"
                                },
                                "voice": {
                                    "type": "text",
                                    "input_text": item["script"],
                                    "voice_id": item["voice_id"]
                                }
                            }],
                            "dimension": {"width": 1280, "height": 720},
                            "title": f"Agent-{project_id}-{item['slideId']}"
                        }
                        response = await heygen_v3_request(http_client, 'POST',
                            f"{HEYGEN_BASE_URL}/v2/video/generate",
                            headers=HEYGEN_HEADERS,
                            json=fallback_payload,
                        )

                    if response.status_code == 200:
                        data = response.json()
                        video_id = data.get("data", {}).get("video_id")
                        if video_id:
                            await worker_db.heygen_videos.insert_one({
                                "video_id": video_id,
                                "avatar_id": item["avatar_id"],
                                "voice_id": item["voice_id"],
                                "script": item["script"],
                                "title": item["title"],
                                "status": "processing",
                                "transparent": used_transparent,
                                "project_id": project_id,
                                "slide_id": item["slideId"],
                                "created_at": now_utc(),
                            })
                            await worker_db.projects.update_one(
                                {"id": project_id, "heygenPending.slideId": item["slideId"]},
                                {"$set": {"heygenPending.$.videoId": video_id, "heygenPending.$.status": "processing"}}
                            )
                            logger.info(f"HeyGen video triggered: {video_id} (transparent={used_transparent}) for slide {item['slideId']}")
                        else:
                            raise ValueError("HeyGen não retornou identificador. Consulte a biblioteca antes de tentar novamente.")
                    else:
                        logger.error(f"HeyGen video generation failed: {response.status_code} - {response.text}")
                        await worker_db.projects.update_one(
                            {"id": project_id, "heygenPending.slideId": item["slideId"]},
                            {"$set": {"heygenPending.$.status": "failed", "heygenPending.$.error": response.text[:200]}}
                        )
            except Exception as e:
                logger.error(f"HeyGen video trigger error: {e}")
                failure = {"heygenPending.$.status": "processing" if video_id else "failed",
                           "heygenPending.$.error": "Registro do vídeo precisa de reconciliação. Nenhuma nova geração deve ser solicitada automaticamente."}
                if video_id:
                    failure["heygenPending.$.videoId"] = video_id
                await worker_db.projects.update_one(
                    {"id": project_id, "heygenPending.slideId": item["slideId"]},
                    {"$set": failure}
                )
    finally:
        worker_client.close()


@router.get("/agent/projects/{project_id}/heygen-status")
async def agent_heygen_status(project_id: str, user: dict = Depends(require_auth)):
    """Read/reconcile existing jobs only; this endpoint never starts generation."""
    project = await load_authorized_project(project_id, user)
    if not project.get("heygenPending"):
        return {"status": "no_heygen", "videos": []}
    from services.heygen_recovery import reconcile_project

    async def fetch_status(video_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,150}", str(video_id)):
            raise ValueError("Identificador de vídeo inválido; nenhuma geração foi solicitada.")
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await heygen_v3_request(client, 'GET', f"{HEYGEN_BASE_URL}/v1/video_status.get",
                params={"video_id":video_id}, headers=HEYGEN_HEADERS)
            response.raise_for_status()
            return response.json().get("data", {})

    async def apply_video(slide_id, url, metadata, item):
        if item.get("videoQuizEnabled"):
            from services.video_lesson import fetch_timing_metadata
            metadata = await fetch_timing_metadata(item["videoId"], metadata, HEYGEN_BASE_URL, HEYGEN_HEADERS)
        return await _update_slide_with_heygen_video(project_id, slide_id, url, metadata)

    return await reconcile_project(db, project, fetch_status, apply_video)


async def _update_slide_with_heygen_video(project_id: str, slide_id: str, video_url: str, metadata: dict = None):
    """Replace the HeyGen processing element with actual video player."""
    from services.heygen_recovery import original_placeholder
    project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not project:
        return False

    slides = project.get("course", {}).get("slides", [])
    for si, slide in enumerate(slides):
        if slide.get("id") == slide_id:
            if sum(original_placeholder(element, slide_id) for element in slide.get('elements', [])) > 1:
                return False  # Ambiguous copies: never choose a block by position.
            # Find and replace the heygen processing element
            for ei, el in enumerate(slide.get("elements", [])):
                html = el.get("htmlContent", "")
                if not el.get('videoQuizPending') and ((el.get('videoQuizConfig') or {}).get('src') == video_url or f'<video src="{video_url}"' in html):
                    return True  # Already attached: do not reset edited questions.
                if original_placeholder(el, slide_id):
                    if el.get('videoQuizPending'):
                        from services.video_quiz import build_video_quiz
                        from services.video_lesson import resolve_lesson_timing
                        pending = await resolve_lesson_timing(el['videoQuizPending'], video_url, metadata or {})
                        quiz_config, quiz_html = build_video_quiz(dict(pending, src=video_url))
                        attached = await db.projects.update_one(
                            {'id': project_id, f'course.slides.{si}.id': slide_id,
                             f'course.slides.{si}.elements.{ei}.htmlContent': html},
                            {'$set': {f'course.slides.{si}.elements.{ei}.htmlContent': quiz_html,
                                      f'course.slides.{si}.elements.{ei}.videoQuizConfig': quiz_config,
                                      f'course.slides.{si}.elements.{ei}.htmlDisplayMode': 'page'},
                             '$unset': {f'course.slides.{si}.elements.{ei}.videoQuizPending': ''}}
                        )
                        return getattr(attached, 'matched_count', None) != 0
                    from models import generate_id
                    new_html = f'''<div data-heygen-ready="{slide_id}" style="width:100%;height:100%;border-radius:12px;overflow:hidden;background:transparent;position:relative;">
<video src="{video_url}" style="width:100%;height:100%;object-fit:cover;" controls autoplay muted></video>
<div style="position:absolute;bottom:0;left:0;right:0;padding:6px 12px;background:linear-gradient(transparent,rgba(0,0,0,0.7));">
<span style="color:rgba(255,255,255,0.6);font-size:11px;">Avatar HeyGen</span>
</div>
</div>'''
                    attached = await db.projects.update_one(
                        {"id": project_id, f"course.slides.{si}.id": slide_id,
                         f"course.slides.{si}.elements.{ei}.htmlContent": html},
                        {"$set": {f"course.slides.{si}.elements.{ei}.htmlContent": new_html}}
                    )
                    logger.info(f"Updated slide {slide_id} with HeyGen video")
                    return getattr(attached, 'matched_count', None) != 0
    return False


@router.post("/agent/projects/{project_id}/generate-narration")
async def agent_generate_narration(project_id: str, background_tasks: BackgroundTasks, user: dict = Depends(require_auth)):
    """Trigger narration generation for all content slides of a project."""
    project = await load_authorized_project(project_id, user)

    # Get narration config from the agent session
    session_id = project.get("agentSessionId", "")
    session = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0, "config": 1}) if session_id else None
    config = session.get("config", {}) if session else {}
    voice_id = project.get('narrationVoiceId') or config.get("narrationVoiceId", "")

    if not voice_id:
        raise HTTPException(400, "No narration voice configured")
    if not ELEVENLABS_API_KEY:
        raise HTTPException(400, "ElevenLabs API key not configured")

    # Only persisted saved-script snapshots, never reconstruct speech from HTML.
    slides = project.get("course", {}).get("slides", [])
    if project.get('narrationPlanVersion')!=1:
        raise HTTPException(409,'Fila antiga sem roteiros conferidos. Revise a narração antes de preparar outra produção; os áudios existentes não serão alterados.')
    available={s.get('id'):i for i,s in enumerate(slides) if not s.get('audio')}
    narration_tasks=[dict(t,slideIndex=available[t['slideId']]) for t in project.get('narrationPending',[])
                     if t.get('status')=='pending' and t.get('slideId') in available]

    if not narration_tasks:
        return {"status": "no_slides", "message": "No slides need narration"}

    # Trigger background generation
    background_tasks.add_task(_generate_narrations, project_id, narration_tasks, voice_id)

    return {"status": "ok", "slides": len(narration_tasks), "voiceId": voice_id}


async def _new_narration_db():
    """A Motor client belongs to this worker's loop, never a shared other loop."""
    from motor.motor_asyncio import AsyncIOMotorClient
    client=AsyncIOMotorClient(os.environ['MONGO_URL'],serverSelectionTimeoutMS=30000,
                             connectTimeoutMS=30000,socketTimeoutMS=120000,maxPoolSize=2)
    return client,client[os.environ.get('DB_NAME','scormify')]


async def _generate_narrations(project_id: str, tasks: list, voice_id: str):
    """Background task: generate ElevenLabs narration for each slide."""
    local_client=None
    try:
        import aiofiles as _aiofiles
        from elevenlabs import ElevenLabs
        from elevenlabs.types import VoiceSettings

        local_client,_db = await _new_narration_db()

        # Audio runs in its own thread, but reservations belong to the same
        # persisted approval as images/scenarios, never to a fresh local balance.
        project=await _db.projects.find_one({'id':project_id},{'agentSessionId':1,'userId':1,'narrationBudgetScope':1})
        audio_budget=None
        scope=(project or {}).get('narrationBudgetScope') or {}
        if scope.get('approvalId'):
            session=await _db.agent_sessions.find_one({'id':scope['sessionId'],'userId':project.get('userId')})
            approval=(session or {}).get('generationBudgetApproval') or {}
            if approval.get('id')!=scope['approvalId'] or approval.get('ledgerVersion')!=2 or not approval.get('consumedAt'):
                raise ValueError('Aprovação conjunta ausente ou alterada; áudio não enviado.')
            from services.agent_generation_budget import PaidPlan,persist_reservation,revision
            if revision(session)!=approval.get('revision'):
                raise ValueError('Rascunho alterado após a aprovação; áudio não enviado.')
            source_guard={k:session.get(k) for k in ('config','storyboard','mediaConfig')}
            audio_budget=PaidPlan(approval,lambda event:persist_reservation(_get_bg_db(),session['id'],approval,event,source_guard),
                                 previous=session.get('generationPaidOperations') or [])
        el_client = ElevenLabs(api_key=ELEVENLABS_API_KEY)
        voice_settings = VoiceSettings(stability=0.5, similarity_boost=0.75, style=0.0, use_speaker_boost=True)

        for task in tasks:
            try:
                from services.agent_narration import synthesis_args
                args=synthesis_args(task,voice_id,voice_settings);text=args['text']
                claim=await _db.projects.update_one({'id':project_id,'narrationPending':{'$elemMatch':{
                    'slideId':task['slideId'],'status':'pending','scriptHash':task['scriptHash'],'text':text}}},
                    {'$set':{'narrationPending.$.status':'processing'}})
                if claim.matched_count!=1:continue
                if audio_budget:audio_budget.narration(task)
                # Generate TTS
                audio_generator = el_client.text_to_speech.convert(**args)
                audio_data = b""
                for chunk in audio_generator:
                    audio_data += chunk

                # Save audio file
                audio_id = str(uuid.uuid4())
                filename = f"narration_{project_id}_{task['slideIndex']}.mp3"
                audio_path = STORAGE_DIR / "audio" / filename
                audio_path.parent.mkdir(exist_ok=True)

                async with _aiofiles.open(audio_path, "wb") as f:
                    await f.write(audio_data)

                # Persist audio data to MongoDB for production durability
                await _db.tts_generations.update_one(
                    {"filename": filename},
                    {"$set": {
                        "filename": filename,
                        "audio_data": base64.b64encode(audio_data).decode(),
                        "file_size": len(audio_data),
                        "project_id": project_id,
                        "type": "narration",
                        "created_at": now_utc().isoformat()
                    }},
                    upsert=True
                )

                # Add audio to the slide
                slide_audio = {
                    "id": audio_id,
                    "url": f"/api/audio/{filename}",
                    "filename": filename,
                    "type": "narration",
                    "volume": 1.0,
                    "startTime": 0,
                    "duration": len(audio_data) / 16000,  # Approximate
                }
                attachment=await _db.projects.update_one(
                    {"id": project_id,'course.slides.id':task['slideId']},
                    {"$push": {"course.slides.$[target].audio": slide_audio}},
                    array_filters=[{'target.id':task['slideId']}]
                )
                if attachment.matched_count!=1:raise ValueError('MP3 salvo, mas slide de destino não localizado; não gerar novamente.')

                # Update status
                await _db.projects.update_one(
                    {"id": project_id, "narrationPending.slideId": task["slideId"]},
                    {"$set": {"narrationPending.$.status": "completed", "narrationPending.$.audioUrl": f"/api/audio/{filename}"}}
                )
                logger.info(f"Narration generated for slide {task['slideIndex']} of project {project_id}")

            except Exception as e:
                logger.error(f"Narration error for slide {task['slideIndex']}: {e}")
                await _db.projects.update_one(
                    {"id": project_id, "narrationPending.slideId": task["slideId"]},
                    {"$set": {"narrationPending.$.status": "failed", "narrationPending.$.error": str(e)[:200]}}
                )

    except Exception as e:
        logger.error(f"Narration generation failed: {e}")
    finally:
        if local_client is not None:local_client.close()


@router.get("/agent/projects/{project_id}/narration-status")
async def agent_narration_status(project_id: str, user: dict = Depends(require_auth)):
    """Check narration generation status for a project."""
    project = await load_authorized_project(project_id, user)
    pending = project.get("narrationPending", [])
    if not pending:
        return {"status": "no_narration", "slides": []}

    from services.agent_audio_attachment import attached
    slides_by_id={s.get('id'):s for s in project.get('course',{}).get('slides',[])}
    missing=sum(t.get('status')=='completed' and not attached(slides_by_id.get(t.get('slideId'),{}),t.get('audioUrl')) for t in pending)
    completed = sum(1 for t in pending if t.get("status") == "completed")-missing
    failed = sum(1 for t in pending if t.get("status") == "failed")
    total = len(pending)
    all_done = (completed + failed+missing) == total

    return {
        "status": "all_done" if all_done else "processing",
        "total": total,
        "completed": completed,
        "failed": failed,
        "missingAttachments":missing,
        "slides": [
            {"slideIndex": t.get("slideIndex"), "title": t.get("slideTitle"), "status": ('file_ready_unattached' if t.get('status')=='completed' and not attached(slides_by_id.get(t.get('slideId'),{}),t.get('audioUrl')) else t.get("status", "pending")), "audioUrl": t.get("audioUrl")}
            for t in pending
        ],
    }


@router.api_route('/agent/projects/{project_id}/narration-attachment-review',methods=['GET','POST'])
async def narration_attachment_review(project_id:str,request:Request,user:dict=Depends(require_auth)):
    await load_authorized_project(project_id,user)
    from services.agent_audio_attachment import prepare,stored_records
    project=await db.projects.find_one({'id':project_id},{'_id':0})
    try:review,updates=prepare(project,await stored_records(db,project))
    except ValueError as exc:raise HTTPException(409,str(exc))
    if request.method=='GET':return review
    from routes.auth import has_any_role
    if not has_any_role(user,'editor','company_admin','super_admin'):raise HTTPException(403,'É necessária permissão de edição.')
    body=await request.json()
    if body.get('confirm') is not True or body.get('reviewId')!=review['id']:raise HTTPException(409,'Confira novamente o vínculo e confirme; nada foi alterado.')
    if not updates:return {**review,'restored':0,'message':'Vínculos já presentes; nenhum arquivo foi duplicado.'}
    updates['narrationAttachmentRecovery']={'at':datetime.now(timezone.utc).isoformat(),'reviewId':review['id'],'rows':review['rows']}
    outcome=await db.projects.update_one({'id':project_id,'course.slides':project['course']['slides'],'narrationPending':project['narrationPending']},{'$set':updates})
    if outcome.matched_count!=1:raise HTTPException(409,'O curso mudou durante a revisão; nada foi aplicado.')
    return {**review,'restored':review['missing'],'message':'Arquivos existentes vinculados aos slides; nenhuma geração, chamada paga ou alteração de conteúdo.'}

@router.post("/agent/sessions/{session_id}/chat")
async def agent_chat_endpoint(session_id: str, data: AgentChatMessage,user:dict=Depends(require_agent_access)):
    """Chat with the agent for adjustments."""
    s = await _owned_diagnostic_session(session_id,user)
    if s.get('pilot'):
        return {'response':'Piloto isolado: revise os módulos e o orçamento na Estrutura. O Storyboard exige confirmação própria e as mídias exigem aprovação separada. Para mudar a seleção, volte ao rascunho completo. Nenhuma chamada de IA foi feita neste Chat.'}
    if not s:
        raise HTTPException(404, "Session not found")
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        return {'response':'Na Estruturação Didática, revise módulos na Estrutura, consulte a proposta opcional com IA e seu orçamento, confirme origens no Storyboard e escolha imagens adicionais/atividades em Mídia. O Chat não reescreve o original nem gera atividades fora do orçamento.'}
    from services.ai_agent import agent_chat
    context = {"structure": s.get("structure"), "config": s.get("config"), "analysis": s.get("analysis")}
    response = await agent_chat(session_id, data.message, context)

    # Save to chat history
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$push": {"chatHistory": {"role": "user", "text": data.message, "ts": datetime.now(timezone.utc).isoformat()}}}
    )
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$push": {"chatHistory": {"role": "agent", "text": response, "ts": datetime.now(timezone.utc).isoformat()}}}
    )

    return {"response": response}


# --- Agent: Templates ---

@router.get("/agent/templates")
async def agent_list_templates():
    """List available course templates."""
    from services.ai_agent import get_templates
    return get_templates()


@router.get("/agent/design-templates")
async def agent_list_design_templates(scope: str = ''):
    """List available visual/design templates for course styling."""
    from services.ai_agent import get_design_templates
    return get_design_templates(include_creation_only=scope == 'creation')



@router.post("/agent/sessions/{session_id}/generate-structure-from-template")
async def agent_generate_structure_from_template(session_id: str, data: dict):
    """Generate course structure using a template as base."""
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")

    template_id = data.get("templateId")
    if not template_id:
        raise HTTPException(400, "templateId is required")

    from services.ai_agent import generate_structure_from_template
    structure = await generate_structure_from_template(session_id, s["contentText"], s.get("config", {}), template_id)
    if not structure:
        raise HTTPException(500, "Failed to generate structure from template")

    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {"structure": structure, "step": "structured", "updatedAt": datetime.now(timezone.utc).isoformat()}}
    )
    return structure


# --- Agent: Course Editing ---

@router.get("/agent/courses")
async def agent_list_courses(user: dict = Depends(require_auth)):
    """List courses available for agent analysis (agent-created + imported).

    Enforces per-company isolation: super_admin sees everything, other roles
    see only projects whose companyId matches theirs.
    """
    match_stage: dict = {}
    if not has_role(user, "super_admin"):
        user_company = user.get("companyId")
        if not user_company:
            return []
        match_stage = {"companyId": user_company}

    pipeline = []
    if match_stage:
        pipeline.append({"$match": match_stage})
    pipeline.extend([
        {"$project": {
            "_id": 0,
            "id": 1,
            "name": 1,
            "description": 1,
            "createdAt": 1,
            "updatedAt": 1,
            "agentSessionId": 1,
            "createdByAgent": 1,
            "source": 1,
            "gammaJobId": 1,
            "slidesCount": {"$size": {"$ifNull": ["$course.slides", []]}}
        }},
        {"$sort": {"createdAt": -1}},
        {"$limit": 500}
    ])
    projects = await db.projects.aggregate(pipeline).to_list(500)
    for p in projects:
        is_agent = bool(p.get("createdByAgent")) or bool(p.get("agentSessionId"))
        p["visualAnalysisAvailable"] = p.get('source') in ('ppt','gamma') or bool(p.get('gammaJobId'))
        p["source"] = "gamma" if p.get('source')=='gamma' or p.get('gammaJobId') else "ppt" if p.get('source')=='ppt' else "agent" if is_agent else "imported"
    return projects


class AgentImprovementsApply(BaseModel):
    improvements: list
    selectedNewSlides: Optional[list] = None
    previewId: Optional[str] = None


def _build_improved_elements(ai_elements: list, generate_id_fn) -> list:
    """Build properly positioned HTML elements from AI response."""
    new_html_elements = []
    current_y = 80
    for elem in ai_elements:
        if not isinstance(elem, dict):
            continue
        
        elem_type = elem.get("type", "text")
        elem_height = elem.get("height", 400)
        if elem_type=='quiz' and isinstance(elem.get('quizConfig'),dict):
            import copy
            new_html_elements.append({**copy.deepcopy(elem),'id':generate_id_fn()})
            continue
        
        # Handle HTML/simulator elements (full HTML documents)
        if elem_type == "html" and elem.get("htmlContent"):
            html_content = elem["htmlContent"]
            if isinstance(html_content, str) and ("<!DOCTYPE" in html_content or "<html" in html_content or "<script" in html_content):
                el = {
                    "id": generate_id_fn(),
                    "type": "html",
                    "x": 0,
                    "y": 0,
                    "width": elem.get("width", 960),
                    "height": elem.get("height", 540),
                    "content": "",
                    "htmlContent": html_content,
                    "style": {},
                    "startTime": 0,
                    "animations": [],
                }
                if elem.get('resourceLayoutVersion'):
                    el['resourceLayoutVersion'] = elem['resourceLayoutVersion']
                    el['htmlDisplayMode'] = 'page'
                if isinstance(elem.get('assessmentConfig'),dict):
                    import copy
                    el['assessmentConfig'] = copy.deepcopy(elem['assessmentConfig'])
                    el['htmlDisplayMode'] = 'fit'
                new_html_elements.append(el)
                continue
        
        # Standard text/content elements
        raw_content = elem.get("htmlContent") or elem.get("content", "")
        if isinstance(raw_content, dict):
            raw_content = raw_content.get("html", "") or raw_content.get("text", "") or json.dumps(raw_content, ensure_ascii=False)
        elif isinstance(raw_content, list):
            raw_content = " ".join(str(c) for c in raw_content)
        elif not isinstance(raw_content, str):
            raw_content = str(raw_content) if raw_content else ""

        el = {
            "id": generate_id_fn(),
            "type": "html",
            "x": 80,
            "y": current_y,
            "width": elem.get("width", 1760),
            "height": elem_height,
            "content": "",
            "htmlContent": raw_content,
            "style": {"fontSize": 18, "fontFamily": "Inter, sans-serif", "fontColor": "#333333"},
            "startTime": 0,
            "animations": [],
        }
        new_html_elements.append(el)
        current_y += elem_height + 20
    return new_html_elements


def _apply_ai_result_to_slides(slides: list, result: dict, generate_id_fn, project=None) -> int:
    """Apply AI improvement result to slides in-place. Returns count of new slides added."""
    import copy
    from services.gamma_course_analysis import additive_result, is_visual_project
    context = project or {'source':'gamma' if any(s.get('gammaSource') for s in slides) else None,'course':{'slides':slides}}
    if is_visual_project(context):
        result = additive_result(result, context)
    for upd in result.get("updatedSlides", []):
        if not isinstance(upd, dict):
            continue
        idx = upd.get("slideIndex")
        if idx is not None and 0 <= idx < len(slides):
            title = upd.get("title")
            if title and isinstance(title, str):
                slides[idx]["title"] = title
            notes = upd.get("notes")
            if notes and isinstance(notes, str):
                slides[idx]["notes"] = notes
            narration = upd.get("narrationScript")
            if narration and isinstance(narration, str):
                slides[idx]["librasScript"] = narration
            libras = upd.get("librasScript")
            if libras and isinstance(libras, str):
                slides[idx]["librasScript"] = libras
            if upd.get("elements") and isinstance(upd["elements"], list):
                existing_elements = slides[idx].get("elements", [])
                preserved = [e for e in existing_elements if e.get("type") not in ("html", "text")]
                header = [e for e in existing_elements if e.get("type") == "html" and e.get("y", 0) == 0 and e.get("height", 0) <= 60]
                new_html = _build_improved_elements(upd["elements"], generate_id_fn)
                slides[idx]["elements"] = header + new_html + preserved

    new_slides_added = 0
    for ns in sorted(result.get("newSlides", []), key=lambda x: x.get("afterIndex", 999), reverse=True):
        if not isinstance(ns, dict):
            continue
        after_idx = ns.get("afterIndex", len(slides) - 1)
        insert_at = min(after_idx + 1, len(slides))
        
        # Scenario slides are handled as placeholders - elements generated later
        is_scenario = ns.get("type") == "scenario"
        
        new_elements = _build_improved_elements(ns.get("elements", []) if isinstance(ns.get("elements"), list) and not is_scenario else [], generate_id_fn)
        ns_title = ns.get("title", "Novo Slide")
        if not isinstance(ns_title, str):
            ns_title = str(ns_title)
        new_slide = {
            "id": generate_id_fn(),
            "title": ns_title,
            "order": insert_at,
            "width": 1920,
            "height": 820,
            "background": ns.get("background", "#FFFFFF"),
            "elements": new_elements,
            "annotations": [],
            "transition": {"type": "fade", "duration": 0.5},
            "audio": [],
            "notes": "",
            "librasScript": ns.get("librasScript", ""),
            "duration": ns.get('duration',120) if any(e.get('assessmentConfig') or e.get('type')=='quiz' for e in new_elements) else 5.0,
        }
        if is_visual_project(context):
            new_slide['learningResource']={'sourceSlideId':slides[after_idx].get('id'),'type':ns.get('type','reinforcement'),'policy':'balanced-resources-v1'}
        # Attach scenario config for post-processing
        if is_scenario and ns.get("scenarioConfig"):
            new_slide["_scenarioConfig"] = ns["scenarioConfig"]
            new_slide["_scenarioTitle"] = ns_title
        
        slides.insert(insert_at, new_slide)
        new_slides_added += 1

    for i, s in enumerate(slides):
        s["order"] = i

    return new_slides_added


@router.post('/agent/courses/{project_id}/analysis-chat')
async def course_analysis_chat(project_id: str, data: CourseAnalysisChatRequest,
                               user: dict = Depends(require_agent_access)):
    project = await load_authorized_project(project_id, user)
    from services.gamma_course_analysis import fingerprint, is_visual_project
    from services.suggestion_semantics import normalize_analysis
    from services.course_analysis_chat import discuss
    key = f'course_analysis_visual_{fingerprint(project)}' if is_visual_project(project) else f'course_analysis_{project_id}'
    cached = await db.analysis_cache.find_one({'key': key}, {'result': 1})
    reading = await db.course_visual_analysis.find_one({'projectId': project_id, 'fingerprint': fingerprint(project)}, {'result': 1}) if is_visual_project(project) else None
    analysis = normalize_analysis((reading or {}).get('result') or (cached or {}).get('result') or {})
    if data.suggestions:
        # The currently displayed shortlist is discussion data only, never executable operations.
        count = len(project.get('course', {}).get('slides', []))
        analysis['improvements'] = [s.model_dump() for s in data.suggestions if s.slideIndex < count]
    try:
        return await discuss(project, analysis, data.message.strip(), [t.model_dump() for t in data.history])
    except Exception as exc:
        logger.warning('Course analysis chat failed (%s)', type(exc).__name__)
        raise HTTPException(502, 'Não foi possível responder agora. Confira a disponibilidade e os créditos de IA. O curso não foi alterado.') from exc


@router.post("/agent/courses/{project_id}/analyze")
async def agent_analyze_course(project_id: str, request: Request, user: dict = Depends(require_auth)):
    """Analyze an existing course and suggest improvements (async to avoid 504 timeout)."""
    project = await load_authorized_project(project_id, user)

    from services.gamma_course_analysis import is_visual_project, fingerprint
    gamma = is_visual_project(project)
    cache_key = f"course_analysis_visual_{await asyncio.to_thread(fingerprint, project)}" if gamma else f"course_analysis_{project_id}"
    cached = await db.analysis_cache.find_one({"key": cache_key}, {"_id": 0})
    if cached and 'sourceUpdatedAt' in cached and cached['sourceUpdatedAt'] != project.get('updatedAt'):
        cached = None  # Never reuse a result after the author edits the course.
    from services.course_analysis_jobs import interrupted, INTERRUPTED_MESSAGE
    deployment_revision = os.environ.get('RENDER_GIT_COMMIT', '')
    if request.query_params.get('status_only') == 'true':
        # Reconnection/polling is strictly read-only: never launch another paid
        # run, consume a result, clear an error, or touch project contents.
        if not cached:
            return {'status': 'not_started'}
        if cached.get('status') == 'done':
            from services.suggestion_semantics import normalize_analysis
            result = normalize_analysis(cached['result'])
            if gamma:
                from services.course_resource_balance import balanced_result
                result = balanced_result(result, project)
            return result
        if cached.get('status') == 'error':
            return {'status': 'error', 'error': cached.get('error', 'Erro na análise.')}
        if cached.get('status') == 'processing':
            if interrupted(cached, deployment_revision):
                return {'status': 'error', 'error': INTERRUPTED_MESSAGE}
            return {'status': 'processing', 'progress': cached.get('progress'), 'total': cached.get('total')}
        return {'status': 'not_started'}
    if request.query_params.get('cached_only')=='true':
        if not gamma:
            raise HTTPException(400,'Reequilíbrio disponível para análises visuais Gamma/PPT.')
        reading = await db.course_visual_analysis.find_one({'projectId':project_id,'fingerprint':fingerprint(project)})
        saved_result = reading.get('result') if reading else cached.get('result') if cached and cached.get('status')=='done' else None
        if not saved_result:
            raise HTTPException(409,'Não há análise salva para esta versão. Nenhuma leitura de IA foi iniciada; faça uma nova análise quando desejar.')
        from services.course_resource_balance import balanced_result
        return balanced_result(saved_result,project)

    # A worker publishes a heartbeat independently of slow provider calls.
    # Only an explicit author start/resume may replace an interrupted worker.
    if cached and cached.get("status") == "processing":
        if not interrupted(cached, deployment_revision):
            return {"status": "processing", "message": "Analise do curso em andamento..."}
        if request.query_params.get('resume_partial') != 'true':
            return {'status': 'error', 'error': INTERRUPTED_MESSAGE}

    # Keep completed results: a dropped response can be read again safely.
    if cached and cached.get("status") == "done":
        result = cached["result"]
        from services.suggestion_semantics import normalize_analysis
        result = normalize_analysis(result)
        if gamma:
            from services.course_resource_balance import balanced_result
            result = balanced_result(result,project)
        reading_status = result.get('visualAnalysis') or {}
        resume = (gamma and request.query_params.get('resume_partial') == 'true'
                  and reading_status.get('readSlides',0) < reading_status.get('totalSlides',0))
        if not resume:
            return result
        # Only an explicit author action resumes failed slides. Polling never
        # starts another paid run after an incomplete result.

    # If error, return error and clear cache
    if cached and cached.get("status") == "error":
        err = cached.get("error", "Erro desconhecido")
        await db.analysis_cache.delete_one({"key": cache_key})
        if request.query_params.get('resume_partial') != 'true':
            return {"status": "error", "error": err}

    # Fence progress/completion writes so an old worker cannot replace a newer run.
    run_id = str(uuid.uuid4())
    run_filter = {'key': cache_key, 'runId': run_id}
    await db.analysis_cache.update_one(
        {"key": cache_key},
        {"$set": {"key": cache_key, "status": "processing", "projectId": project_id, "runId": run_id,
                  "deploymentRevision": deployment_revision, "heartbeatAt": datetime.now(timezone.utc).isoformat(),
                  "sourceUpdatedAt": project.get('updatedAt'), "updatedAt": datetime.now(timezone.utc).isoformat()},
         "$unset": {"error": '', "progress": '', "total": ''}},
        upsert=True
    )

    session_id = project.get("agentSessionId") or str(uuid.uuid4())

    def _sync_analyze_course():
        import asyncio
        loop = asyncio.new_event_loop()
        stopped = threading.Event()
        def heartbeat():
            while not stopped.wait(15):
                try:
                    _get_bg_db().analysis_cache.update_one(run_filter,
                        {'$set': {'heartbeatAt': datetime.now(timezone.utc).isoformat()}})
                except Exception:
                    logger.warning('Could not persist course analysis heartbeat for %s', project_id)
        threading.Thread(target=heartbeat, daemon=True).start()
        try:
            from services.ai_agent import analyze_existing_course
            if gamma:
                from services.gamma_course_analysis import analyze
                async def report_progress(done, total):
                    await asyncio.to_thread(_get_bg_db().analysis_cache.update_one,
                        run_filter, {'$set':{'progress':done,'total':total}})
                analysis = loop.run_until_complete(analyze(project, _get_bg_db(), PROJECTS_DIR, report_progress))
            else:
                analysis = loop.run_until_complete(analyze_existing_course(session_id, project))
            from services.suggestion_semantics import normalize_analysis
            analysis = normalize_analysis(analysis)
            _bgdb = _get_bg_db()
            _bgdb.analysis_cache.update_one(
                run_filter,
                {"$set": {"status": "done", "result": analysis, "updatedAt": datetime.now(timezone.utc).isoformat()}}
            )
            logger.info(f"Course analysis complete for project {project_id}")
        except Exception as e:
            logger.error(f"Course analysis failed for project {project_id}: {e}")
            _bgdb = _get_bg_db()
            _bgdb.analysis_cache.update_one(
                run_filter,
                {"$set": {"status": "error", "error": str(e)[:500], "updatedAt": datetime.now(timezone.utc).isoformat()}}
            )
        finally:
            stopped.set()
            loop.close()

    import threading
    threading.Thread(target=_sync_analyze_course, daemon=True).start()
    return {"status": "processing", "message": "Analise do curso iniciada..."}


def _preview_new_slides(result):
    import html
    from services.preview_editing import editor_data
    output=[]
    for s in result.get('newSlides',[]):
        parts=[e.get('htmlContent') or e.get('content','') for e in s.get('elements',[]) if e.get('htmlContent') or e.get('content')]
        if s.get('type')=='scenario' and not parts:
            cfg=s.get('scenarioConfig') or {}
            parts=['<h2>Roteiro do cenário</h2><p>'+html.escape(str(cfg.get('theme','')))+'</p><pre>'+html.escape(str(cfg.get('objectives','')))+'</pre><p>A versão interativa completa é gerada somente após aplicação.</p>']
        native=next((e.get('quizConfig') for e in s.get('elements',[]) if e.get('type')=='quiz'),None)
        output.append({'afterIndex':s['afterIndex'],'title':s.get('title','Recurso'),'type':s.get('type'),
                       'html':parts,'content':[], 'editor':editor_data(s), 'nativeQuiz':{'config':native,'questions':s.get('nativeQuizQuestions',[])} if native else None})
    return output


@router.get('/agent/courses/{project_id}/previews/{preview_id}')
async def agent_preview_status(project_id:str,preview_id:str,user:dict=Depends(require_auth)):
    project=await load_authorized_project(project_id,user)
    from services.gamma_course_analysis import fingerprint
    saved=await db.improvement_previews.find_one({'id':preview_id,'projectId':project_id,'sourceFingerprint':fingerprint(project)},{'_id':0})
    if not saved:raise HTTPException(409,'A prévia expirou ou o curso mudou. O curso foi preservado.')
    if saved.get('imageStatus')=='processing' and saved.get('imageLease','')<datetime.now(timezone.utc).isoformat():
        await db.improvement_previews.update_one({'id':preview_id,'projectId':project_id},{'$set':{'imageStatus':'failed'},'$unset':{'imageLease':''}})
        saved['imageStatus']='failed'
    return {'previewId':preview_id,'comparisons':[],'updatedCount':0,'newCount':len(saved['aiResult'].get('newSlides',[])),
            'newSlides':_preview_new_slides(saved['aiResult']),'coverage':saved.get('coverage'),'imageStatus':saved.get('imageStatus')}


class PreviewTextEdit(BaseModel):
    afterIndex: int
    type: str
    revision: str
    questionId: Optional[str] = None
    changes: dict


@router.patch('/agent/courses/{project_id}/previews/{preview_id}/text')
async def agent_edit_preview_text(project_id:str,preview_id:str,data:PreviewTextEdit,user:dict=Depends(require_auth)):
    project=await load_authorized_project(project_id,user)
    from services.gamma_course_analysis import fingerprint
    from services.preview_editing import edit_result
    scope={'id':preview_id,'projectId':project_id,'sourceFingerprint':fingerprint(project)}
    saved=await db.improvement_previews.find_one(scope,{'_id':0})
    if not saved:raise HTTPException(409,'A prévia expirou ou o curso mudou. Nenhum conteúdo foi alterado.')
    if saved.get('imageStatus')=='processing':raise HTTPException(409,'Aguarde a geração das imagens antes de editar a prévia.')
    try:
        result=edit_result(saved['aiResult'],data.afterIndex,data.type,data.revision,data.changes,data.questionId)
    except LookupError as exc:raise HTTPException(409,str(exc))
    except ValueError as exc:raise HTTPException(400,str(exc))
    # Compare-and-swap prevents concurrent editors or image workers losing data.
    updated=await db.improvement_previews.update_one({**scope,'aiResult':saved['aiResult'],'imageStatus':{'$ne':'processing'}},
        {'$set':{'aiResult':result,'textEditedAt':datetime.now(timezone.utc).isoformat()}})
    if not updated.matched_count:raise HTTPException(409,'A prévia foi atualizada por outra operação. Reabra antes de salvar.')
    return {'previewId':preview_id,'comparisons':[],'updatedCount':0,'newCount':len(result.get('newSlides',[])),
            'newSlides':_preview_new_slides(result),'coverage':saved.get('coverage'),'imageStatus':saved.get('imageStatus')}


@router.post("/agent/courses/{project_id}/preview-improvements")
async def agent_preview_improvements(project_id: str, data: AgentImprovementsApply, user: dict = Depends(require_auth)):
    """Preview improvements without saving. Returns before/after slide data."""
    import copy
    project = await load_authorized_project(project_id, user)

    from services.gamma_course_analysis import is_visual_project, fingerprint
    if is_visual_project(project):
        from services.course_resource_balance import validate_selection
        try:
            validate_selection(project,data.improvements,data.selectedNewSlides)
        except ValueError as e:
            raise HTTPException(400,str(e))
        reading = await db.course_visual_analysis.find_one({'projectId':project_id,'fingerprint':fingerprint(project)})
        if not reading:
            raise HTTPException(409, 'Analise novamente os slides importados antes de preparar complementos; o curso foi preservado.')
        project['_gammaAnalysis'] = reading['result']
    session_id = project.get("agentSessionId") or str(uuid.uuid4())
    from services.ai_agent import apply_course_improvements
    from models import generate_id

    preview_coverage = None
    if is_visual_project(project) and not data.selectedNewSlides:
        from services.improvement_preview import complete_preview
        query={'projectId':project_id,'sourceFingerprint':fingerprint(project)}
        if data.previewId:query['id']=data.previewId
        previous=await db.improvement_previews.find_one(query,{'_id':0},sort=[('createdAt',-1)])
        if data.previewId and not previous:
            raise HTTPException(409,'A prévia mudou ou expirou. Nenhum recurso foi gerado novamente; revise a versão do curso.')
        if previous and previous.get('imageStatus')=='processing':
            return {'previewId':previous['id'],'comparisons':[],'updatedCount':0,'newCount':len(previous['aiResult'].get('newSlides',[])),
                    'newSlides':_preview_new_slides(previous['aiResult']),'coverage':previous.get('coverage'),'imageStatus':'processing'}
        async def generate_one(item):
            return await apply_course_improvements(str(uuid.uuid4()),project,[item],None)
        result,preview_coverage=await complete_preview(project,data.improvements,(previous or {}).get('aiResult'),generate_one)
    else:
        result = await apply_course_improvements(session_id, project, data.improvements, data.selectedNewSlides)

    original_slides = project.get("course", {}).get("slides", [])

    # Build preview of "after" slides without modifying originals
    after_slides = copy.deepcopy(original_slides)
    _apply_ai_result_to_slides(after_slides, result, generate_id, project)

    # Build before/after comparison for affected slides only
    affected_indices = set()
    for upd in result.get("updatedSlides", []):
        idx = upd.get("slideIndex")
        if idx is not None and 0 <= idx < len(original_slides):
            affected_indices.add(idx)

    def _strip_html(html_str: str) -> str:
        """Strip HTML tags and return plain text."""
        if not html_str:
            return ""
        clean = re.sub(r'<[^>]+>', ' ', html_str)
        clean = re.sub(r'&nbsp;', ' ', clean)
        clean = re.sub(r'&amp;', '&', clean)
        clean = re.sub(r'&lt;', '<', clean)
        clean = re.sub(r'&gt;', '>', clean)
        clean = re.sub(r'&#\d+;', '', clean)
        clean = re.sub(r'\s+', ' ', clean).strip()
        return clean

    def _extract_text(slide):
        texts = []
        for el in slide.get("elements", []):
            if el.get("type") not in ("html", "text"):
                continue
            c = el.get("htmlContent") or el.get("content") or ""
            if c and isinstance(c, str):
                plain = _strip_html(c)
                if plain:
                    texts.append(plain)
        return texts

    def _extract_html(slide):
        """Extract raw HTML content for visual rendering."""
        htmls = []
        for el in slide.get("elements", []):
            c = el.get("htmlContent") or el.get("content") or ""
            if c and isinstance(c, str):
                htmls.append(c)
        return htmls

    comparisons = []
    for idx in sorted(affected_indices):
        comparisons.append({
            "slideIndex": idx,
            "title": {
                "before": original_slides[idx].get("title", ""),
                "after": after_slides[idx].get("title", ""),
            },
            "contentBefore": _extract_text(original_slides[idx]),
            "contentAfter": _extract_text(after_slides[idx]),
            "htmlBefore": _extract_html(original_slides[idx]),
            "htmlAfter": _extract_html(after_slides[idx]),
        })

    # New slides preview
    new_slide_previews = []
    for ns in result.get("newSlides", []):
        html_parts=[e.get('htmlContent') or e.get('content','') for e in ns.get('elements',[]) if e.get('htmlContent') or e.get('content')]
        if ns.get('type')=='scenario' and ns.get('scenarioConfig') and not html_parts:
            import html as html_module
            config=ns['scenarioConfig']
            html_parts=['<h2>Roteiro do cenário</h2><p>'+html_module.escape(ns.get('title','Cenário'))+'</p><p>'+html_module.escape(str(config.get('theme','')))+'</p><pre style="white-space:pre-wrap">'+html_module.escape(str(config.get('objectives','')))+'</pre><p>A versão interativa completa é gerada somente se as mudanças forem aplicadas ao curso.</p>']
        new_slide_previews.append({
            "afterIndex": ns.get("afterIndex", 0),
            "title": ns.get("title", "Novo Slide"),
            "content": [_strip_html(e.get("htmlContent") or e.get("content", "")) for e in ns.get("elements", [])],
            "html": html_parts,
        })

    if is_visual_project(project):new_slide_previews=_preview_new_slides(result)
    # Cache the AI result for later apply
    preview_id = str(uuid.uuid4())
    await db.improvement_previews.insert_one({
        "id": preview_id,
        "projectId": project_id,
        "aiResult": result,
        "coverage": preview_coverage,
        "requestedImprovements": data.improvements,
        "sourceFingerprint": fingerprint(project) if is_visual_project(project) else None,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    })
    images=(preview_coverage or {}).get('images') or {}
    needs_images=images.get('ready',0)<images.get('total',0)
    if needs_images:
        from services.preview_assessment_images import start_images
        saved=await db.improvement_previews.find_one({'id':preview_id,'projectId':project_id},{'_id':0})
        await start_images(db,PROJECTS_DIR,project,saved)

    return {
        "previewId": preview_id,
        "comparisons": comparisons,
        "newSlides": new_slide_previews,
        "updatedCount": len(comparisons),
        "newCount": len(new_slide_previews),
        "coverage": preview_coverage,
        "imageStatus": 'processing' if needs_images else None,
    }


@router.post("/agent/courses/{project_id}/apply-improvements")
async def agent_apply_improvements(project_id: str, data: AgentImprovementsApply, user: dict = Depends(require_auth)):
    """Start background apply of improvements. Returns immediately with an
    applyJobId so the frontend can poll /apply-status without timing out at
    the proxy/Cloudflare layer (Gemini/Leonardo/scenario generation can take
    1-5 minutes total).

    Idempotency: if there's already a `processing` job for this project, we
    return THE SAME jobId — clicking "Apply" twice never starts duplicate
    work.

    Retryable-safe: the cached preview is ONLY deleted after the apply fully
    succeeds (inside the background task). If anything fails midway, the
    preview stays in MongoDB so the user can retry without re-generating
    the AI analysis.
    """
    project = await load_authorized_project(project_id, user)

    # Validate previewId now (so we fail-fast with 400 instead of running)
    from services.gamma_course_analysis import is_visual_project
    if is_visual_project(project):
        from services.course_resource_balance import validate_selection
        try:
            validate_selection(project,data.improvements,data.selectedNewSlides)
        except ValueError as e:
            raise HTTPException(400,str(e))
    if data.previewId:
        preview = await db.improvement_previews.find_one(
            {"id": data.previewId, "projectId": project_id},
            {"_id": 0, "id": 1, "aiResult": 1, "coverage": 1},
        )
        if not preview:
            raise HTTPException(400, "Preview expired or not found. Please preview again.")
        if is_visual_project(project) and not data.selectedNewSlides:
            from services.improvement_preview import coverage
            if not coverage(preview.get('aiResult') or {},data.improvements)['complete']:
                raise HTTPException(400,'A prévia está incompleta. Complete os recursos ausentes antes de aplicar; o curso foi preservado.')

    # Idempotency: reuse an in-flight job if user clicks twice
    existing = await db.apply_jobs.find_one(
        {"projectId": project_id, "status": "processing"},
        {"_id": 0, "id": 1, "startedAt": 1},
    )
    if existing:
        return {
            "status": "processing",
            "applyJobId": existing["id"],
            "message": "Aplicacao ja em andamento. Use applyJobId para acompanhar o progresso.",
            "startedAt": existing.get("startedAt"),
        }

    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    started_at = now.isoformat()
    await db.apply_jobs.insert_one({
        "id": job_id,
        "projectId": project_id,
        "userId": user.get("user_id"),
        "status": "processing",
        "progress": 0,
        "message": "Iniciando aplicacao das melhorias...",
        "startedAt": started_at,
        "createdAtDate": now,  # BSON Date for TTL index (auto-delete after 24h)
    })

    # Run the actual work in a background thread with its own event loop so it
    # doesn't compete with the main uvicorn loop AND so HTTP request lifetime
    # doesn't matter anymore.
    import threading as _threading
    user_snapshot = {
        "user_id": user.get("user_id"),
        "companyId": user.get("companyId"),
        "name": user.get("name", ""),
        "email": user.get("email", ""),
    }

    def _runner():
        try:
            os.nice(10)
        except Exception:
            pass
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(
                _run_apply_improvements_bg(project_id, job_id, user_snapshot, data)
            )
        except Exception as bg_err:
            logger.error(f"[apply-improvements bg] {project_id} thread crashed: {bg_err}", exc_info=True)
        finally:
            loop.close()

    _threading.Thread(target=_runner, daemon=True, name=f"apply-{job_id[:8]}").start()

    return {
        "status": "processing",
        "applyJobId": job_id,
        "message": "Melhorias sendo aplicadas em segundo plano.",
        "startedAt": started_at,
    }


@router.get("/agent/courses/{project_id}/apply-status/{job_id}")
async def agent_apply_status(project_id: str, job_id: str, user: dict = Depends(require_auth)):
    """Polling endpoint for the background apply task.

    Returns one of:
      - {"status":"processing","progress":N,"message":"..."}
      - {"status":"done", ...same fields the old apply returned...}
      - {"status":"error","error":"..."}
    """
    await load_authorized_project(project_id, user)
    job = await db.apply_jobs.find_one(
        {"id": job_id, "projectId": project_id},
        {"_id": 0, "createdAtDate": 0},  # exclude BSON Date (not JSON serializable)
    )
    if not job:
        raise HTTPException(404, "Apply job not found")
    return job


async def _run_apply_improvements_bg(project_id: str, job_id: str, user: dict, data):
    """Background worker for apply-improvements.

    Runs in its OWN event loop (started by a daemon thread), so we use a
    dedicated Motor client tied to that loop.
    """
    from motor.motor_asyncio import AsyncIOMotorClient
    local_client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    local_db = local_client[os.environ["DB_NAME"]]

    async def _set_status(**fields):
        try:
            await local_db.apply_jobs.update_one(
                {"id": job_id},
                {"$set": {**fields, "updatedAt": datetime.now(timezone.utc).isoformat()}},
            )
        except Exception as e:
            logger.warning(f"[apply bg {job_id}] status update failed: {e}")

    try:
        import copy
        import traceback
        from models import generate_id

        project = await local_db.projects.find_one({"id": project_id}, {"_id": 0})
        if not project:
            await _set_status(status="error", error="Project not found")
            return

        await _set_status(progress=5, message="Salvando snapshot para desfazer...")

        # Save snapshot for undo
        original_course = copy.deepcopy(project.get("course", {}))
        await local_db.course_snapshots.update_one(
            {"projectId": project_id},
            {"$set": {
                "projectId": project_id,
                "course": original_course,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            }},
            upsert=True,
        )

        await _set_status(progress=10, message="Carregando preview da IA...")

        # Use cached preview if available — leave it in DB until the very end
        if data.previewId:
            preview = await local_db.improvement_previews.find_one(
                {"id": data.previewId, "projectId": project_id},
                {"_id": 0},
            )
            if preview:
                from services.gamma_course_analysis import is_visual_project, fingerprint
                if is_visual_project(project) and preview.get('sourceFingerprint') != fingerprint(project):
                    await _set_status(status='error',error='O curso mudou após a prévia. Analise novamente; nenhum slide foi substituído.')
                    return
                result = preview["aiResult"]
            else:
                await _set_status(status="error", error="Preview expirou. Gere novamente.")
                return
        else:
            session_id = project.get("agentSessionId") or str(uuid.uuid4())
            from services.ai_agent import apply_course_improvements
            try:
                from services.gamma_course_analysis import is_visual_project, fingerprint
                if is_visual_project(project):
                    reading = await local_db.course_visual_analysis.find_one({'projectId':project_id,'fingerprint':fingerprint(project)})
                    if not reading:
                        raise ValueError('Analise novamente o curso importado antes de aplicar complementos.')
                    project['_gammaAnalysis'] = reading['result']
                result = await apply_course_improvements(
                    session_id, project, data.improvements, data.selectedNewSlides,
                )
            except Exception as e:
                logger.error(
                    f"[apply bg {job_id}] AI call failed: {e}\n{traceback.format_exc()}"
                )
                await _set_status(status="error", error=f"Falha ao chamar a IA: {str(e)[:180]}")
                return

        await _set_status(progress=20, message="Aplicando melhorias aos slides...")

        try:
            slides = project.get("course", {}).get("slides", [])
            original_slide_ids = {s.get('id') for s in slides}
            new_slides_added = _apply_ai_result_to_slides(slides, result, generate_id, project)
            for addition in result.get('newSlides',[]):
                if addition.get('type')=='quiz':
                    for question in addition.get('nativeQuizQuestions',[]):
                        if not re.fullmatch(r'quiz_[0-9a-f]{32}',str(question.get('id',''))):
                            raise ValueError('Identificador de questão tradicional inválido; o curso foi preservado.')
                        await local_db.questions.update_one({'id':question['id'],'projectId':project_id},
                            {'$setOnInsert':{**question,'projectId':project_id,'createdAt':datetime.now(timezone.utc).isoformat(),'updatedAt':datetime.now(timezone.utc).isoformat()}},upsert=True)
            course = project.get("course", {})
            course["slides"] = slides
            from services.gamma_course_analysis import is_visual_project
            guard = {'id':project_id}
            if is_visual_project(project): guard['updatedAt'] = project.get('updatedAt')
            revision = datetime.now(timezone.utc).isoformat()
            stored = await local_db.projects.update_one(
                guard,
                {"$set": {"course": course, "updatedAt": revision}},
            )
            if is_visual_project(project) and not stored.matched_count:
                raise ValueError('O curso foi editado durante a geração. As edições foram preservadas; gere uma nova prévia.')
        except Exception as e:
            logger.error(f"[apply bg {job_id}] apply to slides failed: {e}\n{traceback.format_exc()}")
            await _set_status(status="error", error=f"Falha ao aplicar melhorias: {str(e)[:180]}")
            return

        async def store_generated_course():
            nonlocal revision
            query = {'id':project_id}
            values = {'course':{**course,'slides':slides}}
            if is_visual_project(project):
                query['updatedAt'] = revision
                values['updatedAt'] = datetime.now(timezone.utc).isoformat()
            saved = await local_db.projects.update_one(query,{'$set':values})
            if is_visual_project(project):
                if not saved.matched_count:
                    raise ValueError('O curso foi editado durante a geração. As edições foram preservadas; revise os complementos já aplicados.')
                revision = values['updatedAt']

        # Never let media generators match an existing Gamma slide by a reused title.
        media_slides = [s for s in slides if s.get('id') not in original_slide_ids] if is_visual_project(project) else slides
        await _set_status(progress=35, message="Gerando cenarios interativos...")
        scenarios_generated = await _process_scenarios(local_db, project_id, result, media_slides, generate_id)
        await store_generated_course()

        await _set_status(progress=55, message="Gerando imagens premium (Leonardo AI)...")
        leonardo_images_generated = await _process_leonardo_images(local_db, project_id, result, media_slides, generate_id)
        if leonardo_images_generated > 0:
            await store_generated_course()

        await _set_status(progress=75, message="Gerando imagens economicas (Gemini)...")
        gemini_images_generated = await _process_gemini_images(local_db, project_id, result, media_slides, generate_id)
        if gemini_images_generated > 0:
            await store_generated_course()

        await _set_status(progress=82, message="Gerando imagens Krea AI (modelos selecionados)...")
        krea_images_generated = await _process_krea_images(local_db, project_id, result, media_slides, generate_id, user)
        if krea_images_generated > 0:
            await store_generated_course()

        await _set_status(progress=90, message="Disparando geracao de avatares...")
        avatar_scene_pending = _collect_avatar_scenes(result, media_slides)
        avatar_generation_started = False
        if avatar_scene_pending:
            await local_db.projects.update_one(
                {"id": project_id},
                {"$set": {"avatarScenePending": avatar_scene_pending}},
            )
            import threading
            threading.Thread(
                target=lambda: asyncio.run(_trigger_avatar_scene_generation(project_id, avatar_scene_pending)),
                daemon=True,
            ).start()
            avatar_generation_started = True

        # Delete the cached preview only AFTER everything succeeded
        if data.previewId:
            try:
                await local_db.improvement_previews.delete_one({"id": data.previewId})
            except Exception as _del_err:
                logger.warning(f"[apply bg {job_id}] preview cleanup failed: {_del_err}")

        await _set_status(
            status="done",
            progress=100,
            message="Melhorias aplicadas com sucesso!",
            updatedSlides=len(result.get("updatedSlides", [])),
            newSlides=new_slides_added,
            totalSlides=len(slides),
            canUndo=True,
            scenariosGenerated=scenarios_generated,
            leonardoImagesGenerated=leonardo_images_generated,
            geminiImagesGenerated=gemini_images_generated,
            kreaImagesGenerated=krea_images_generated,
            avatarScenesTriggered=len(avatar_scene_pending),
            avatarGenerationStarted=avatar_generation_started,
            finishedAt=datetime.now(timezone.utc).isoformat(),
        )
        logger.info(
            f"[apply bg {job_id}] DONE project {project_id}: "
            f"updated={len(result.get('updatedSlides', []))} new={new_slides_added} "
            f"scenarios={scenarios_generated} leonardo={leonardo_images_generated} "
            f"gemini={gemini_images_generated} krea={krea_images_generated} "
            f"avatars={len(avatar_scene_pending)}"
        )
    except Exception as e:
        import traceback as _tb
        logger.error(f"[apply bg {job_id}] unexpected error: {e}\n{_tb.format_exc()}")
        await _set_status(status="error", error=f"Erro inesperado: {str(e)[:180]}")
    finally:
        try:
            local_client.close()
        except Exception:
            pass


async def _process_scenarios(_db, project_id: str, result: dict, slides: list, generate_id):
    """Generate real scenarios for any scenario-type slides (uses provided db)."""
    scenarios_generated = 0
    for slide in slides:
        scenario_config = slide.pop("_scenarioConfig", None)
        scenario_title = slide.pop("_scenarioTitle", None)
        if not scenario_config:
            continue

        try:
            from services.scenario_service import generate_scenario_with_ai
            scenario_data = await generate_scenario_with_ai({
                "project_id": project_id,
                "theme": scenario_config.get("theme", scenario_title or "Cenário interativo"),
                "objectives": scenario_config.get("objectives", ""),
                "audience": scenario_config.get("audience", ""),
                "complexity": scenario_config.get("complexity", "intermediate"),
                "industry": scenario_config.get("industry", ""),
                "duration_minutes": scenario_config.get("duration_minutes", 10),
                "language": "pt-BR",
            })

            scenario_id = generate_id()
            now_str = datetime.now(timezone.utc).isoformat()
            scenario_doc = {
                "id": scenario_id,
                "project_id": project_id,
                "title": scenario_data.get("title", scenario_title or "Cenário"),
                "description": scenario_data.get("description", ""),
                "context": scenario_data.get("context", ""),
                "characters": scenario_data.get("characters", []),
                "learning_objectives": scenario_data.get("learning_objectives", []),
                "competencies_evaluated": scenario_data.get("competencies_evaluated", []),
                "nodes": scenario_data.get("nodes", []),
                "start_node_id": scenario_data["nodes"][0]["id"] if scenario_data.get("nodes") else None,
                "config": scenario_config,
                "created_at": now_str,
                "updated_at": now_str,
            }
            await _db.scenarios.insert_one(scenario_doc)
            scenario_doc.pop("_id", None)

            slide["elements"] = [{
                "id": generate_id(),
                "type": "scenario",
                "x": 0, "y": 0, "width": 1920, "height": 820,
                "content": scenario_id,
                "scenarioData": scenario_doc,
                "style": {}, "startTime": 0, "animations": [],
            }]
            slide["notes"] = f"Cenário interativo: {scenario_doc['title']}"
            slide["title"] = scenario_doc["title"]
            scenarios_generated += 1
            logger.info(
                f"Scenario generated for slide {slide['id']}: {scenario_doc['title']} "
                f"({len(scenario_data.get('nodes', []))} nodes)"
            )
        except Exception as e:
            logger.error(f"Failed to generate scenario for slide {slide.get('id')}: {e}")
            slide["notes"] = f"Cenário pendente (erro na geração): {str(e)}"
    return scenarios_generated


async def _process_leonardo_images(_db, project_id: str, result: dict, slides: list, generate_id):
    """Generate Leonardo premium images and apply them to slides."""
    leonardo_images_generated = 0
    leonardo_tasks = []
    for upd in result.get("updatedSlides", []):
        if not isinstance(upd, dict):
            continue
        leo_img = upd.get("_leonardoImage")
        if leo_img and isinstance(leo_img, dict):
            idx = upd.get("slideIndex")
            if idx is not None and 0 <= idx < len(slides):
                leonardo_tasks.append((idx, leo_img))
    for ns in result.get("newSlides", []):
        if not isinstance(ns, dict):
            continue
        leo_img = ns.get("_leonardoImage")
        if leo_img and isinstance(leo_img, dict):
            ns_title = ns.get("title", "")
            for si, s in enumerate(slides):
                if s.get("title") == ns_title:
                    leonardo_tasks.append((si, leo_img))
                    break

    if not leonardo_tasks:
        return 0

    from services.leonardo_ai import generate_and_wait, download_image_to_disk
    from services.asset_store import store_asset_async
    import uuid as _leo_uuid
    for slide_idx, leo_cfg in leonardo_tasks:
        try:
            leo_prompt = leo_cfg.get("prompt", "professional corporate training")
            leo_style = leo_cfg.get("style")
            leo_urls = await generate_and_wait(prompt=leo_prompt, width=1024, height=576, num_images=1, style=leo_style)
            if not leo_urls:
                continue
            fname = f"leonardo_{_leo_uuid.uuid4().hex[:10]}.png"
            assets_dir = PROJECTS_DIR / project_id / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            dest = str(assets_dir / fname)
            ok = await download_image_to_disk(leo_urls[0], dest)
            if ok:
                try:
                    if not await store_asset_async(_db, project_id, fname, dest):
                        logger.error(f"Leonardo image {fname} failed to persist in MongoDB")
                        ok = False
                except Exception as persist_err:
                    logger.error(f"Leonardo MongoDB persist error for {fname}: {persist_err}")
                    ok = False
            if ok:
                img_url = f"/api/projects/{project_id}/assets/{fname}"
                slide = slides[slide_idx]
                _attach_image_to_slide(slide, img_url, generate_id)
                leonardo_images_generated += 1
                logger.info(f"Leonardo premium image generated for slide {slide_idx}: {img_url}")
                try:
                    from routes.gallery import auto_save_to_gallery
                    await auto_save_to_gallery(
                        img_url, f"leonardo: {leo_prompt}", project_id, "", "", "",
                        db_override=_db,
                    )
                except Exception as gal_err:
                    logger.warning(f"Leonardo gallery auto-save failed (non-fatal): {gal_err}")
        except Exception as e:
            logger.error(f"Leonardo image generation failed for slide {slide_idx}: {e}")
    return leonardo_images_generated


async def _process_gemini_images(_db, project_id: str, result: dict, slides: list, generate_id):
    """Generate Gemini Nano Banana economy images and apply them to slides."""
    gemini_images_generated = 0
    gemini_tasks = []
    for upd in result.get("updatedSlides", []):
        if not isinstance(upd, dict):
            continue
        gem_img = upd.get("_geminiImage")
        if gem_img and isinstance(gem_img, dict):
            idx = upd.get("slideIndex")
            if idx is not None and 0 <= idx < len(slides):
                gemini_tasks.append((idx, gem_img))
    for ns in result.get("newSlides", []):
        if not isinstance(ns, dict):
            continue
        gem_img = ns.get("_geminiImage")
        if gem_img and isinstance(gem_img, dict):
            ns_title = ns.get("title", "")
            for si, s in enumerate(slides):
                if s.get("title") == ns_title:
                    gemini_tasks.append((si, gem_img))
                    break

    if not gemini_tasks:
        return 0

    from services.gemini_image import generate_simple_image
    from services.asset_store import store_asset_async
    import uuid as _gem_uuid
    for slide_idx, gem_cfg in gemini_tasks:
        try:
            gem_prompt = gem_cfg.get("prompt", "professional corporate training illustration")
            jpeg_bytes = await generate_simple_image(gem_prompt)
            if not jpeg_bytes:
                continue
            fname = f"gemini_{_gem_uuid.uuid4().hex[:10]}.jpg"
            assets_dir = PROJECTS_DIR / project_id / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            dest_path = assets_dir / fname
            dest_path.write_bytes(jpeg_bytes)
            try:
                if not await store_asset_async(_db, project_id, fname, str(dest_path)):
                    logger.error(f"Gemini image {fname} failed to persist in MongoDB")
                    continue
            except Exception as persist_err:
                logger.error(f"Gemini MongoDB persist error for {fname}: {persist_err}")
                continue

            img_url = f"/api/projects/{project_id}/assets/{fname}"
            slide = slides[slide_idx]
            _attach_image_to_slide(slide, img_url, generate_id)
            gemini_images_generated += 1
            logger.info(f"Gemini simple image generated for slide {slide_idx}: {img_url}")
            try:
                from routes.gallery import auto_save_to_gallery
                await auto_save_to_gallery(
                    img_url, f"gemini: {gem_prompt}", project_id, "", "", "",
                    db_override=_db,
                )
            except Exception as gal_err:
                logger.warning(f"Gemini gallery auto-save failed (non-fatal): {gal_err}")
        except Exception as e:
            logger.error(f"Gemini image generation failed for slide {slide_idx}: {e}")
    return gemini_images_generated


async def _process_krea_images(_db, project_id: str, result: dict, slides: list, generate_id, user: dict):
    """Generate Krea AI images (user-selected model) and apply them to slides.

    Looks for `_kreaImage: {prompt, modelId, width?, height?}` dicts on each
    updatedSlide / newSlide. Submits the job, polls until completed, downloads
    + persists to MongoDB + auto-saves to Image Gallery.
    """
    import asyncio as _asyncio_krea

    krea_images_generated = 0
    krea_tasks = []
    for upd in result.get("updatedSlides", []):
        if not isinstance(upd, dict):
            continue
        krea_img = upd.get("_kreaImage")
        if krea_img and isinstance(krea_img, dict):
            idx = upd.get("slideIndex")
            if idx is not None and 0 <= idx < len(slides):
                krea_tasks.append((idx, krea_img))
    for ns in result.get("newSlides", []):
        if not isinstance(ns, dict):
            continue
        krea_img = ns.get("_kreaImage")
        if krea_img and isinstance(krea_img, dict):
            ns_title = ns.get("title", "")
            for si, s in enumerate(slides):
                if s.get("title") == ns_title:
                    krea_tasks.append((si, krea_img))
                    break

    if not krea_tasks:
        return 0

    from services import krea_ai as _krea_svc
    from services.asset_store import store_asset_async
    import uuid as _krea_uuid

    if not _krea_svc.is_configured():
        logger.warning("Krea images requested but KREA_API_KEY not configured — skipping")
        return 0

    for slide_idx, krea_cfg in krea_tasks:
        try:
            krea_prompt = krea_cfg.get("prompt", "professional corporate training illustration")
            krea_model_id = krea_cfg.get("modelId") or "flux-1-dev"  # safe default
            krea_width = int(krea_cfg.get("width") or 1024)
            krea_height = int(krea_cfg.get("height") or 576)

            if not _krea_svc.get_model_meta(krea_model_id):
                logger.warning(f"Unknown Krea modelId '{krea_model_id}' — falling back to flux-1-dev")
                krea_model_id = "flux-1-dev"

            # Submit + poll (max ~3 minutes per image)
            job = await _krea_svc.submit_generation(
                model_id=krea_model_id,
                prompt=krea_prompt,
                width=krea_width,
                height=krea_height,
            )
            job_id = job.get("job_id")
            if not job_id:
                logger.error(f"Krea submit for slide {slide_idx} returned no job_id")
                continue

            # Track in MongoDB for visibility in admin tools (mirrors the regular Krea endpoint)
            try:
                await _db.krea_generations.insert_one({
                    "job_id": job_id,
                    "modelId": krea_model_id,
                    "prompt": krea_prompt,
                    "projectId": project_id,
                    "userId": user.get("user_id") or user.get("id"),
                    "companyId": user.get("companyId"),
                    "source": "agent_pipeline",
                    "status": job.get("status", "scheduled"),
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                })
            except Exception:
                pass

            # Poll up to 90 attempts × 2s = 3 min
            image_urls = []
            for _ in range(90):
                await _asyncio_krea.sleep(2.0)
                try:
                    data = await _krea_svc.get_job(job_id)
                except Exception as poll_err:
                    logger.warning(f"Krea poll error (slide {slide_idx}): {poll_err}")
                    continue
                status = data.get("status") or ""
                if status == "completed":
                    image_urls = (data.get("result") or {}).get("urls") or []
                    break
                if status in ("failed", "cancelled"):
                    logger.warning(f"Krea job {job_id} {status} for slide {slide_idx}")
                    break

            if not image_urls:
                logger.warning(f"Krea job {job_id} did not complete in time for slide {slide_idx}")
                continue

            # Download + persist
            image_bytes = await _krea_svc.download_image_bytes(image_urls[0])
            fname = f"krea_{_krea_uuid.uuid4().hex[:10]}.png"
            assets_dir = PROJECTS_DIR / project_id / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            dest_path = assets_dir / fname
            dest_path.write_bytes(image_bytes)
            try:
                if not await store_asset_async(_db, project_id, fname, str(dest_path)):
                    logger.error(f"Krea image {fname} failed to persist in MongoDB")
                    try:
                        dest_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    continue
            except Exception as persist_err:
                logger.error(f"Krea MongoDB persist error for {fname}: {persist_err}")
                continue

            img_url = f"/api/projects/{project_id}/assets/{fname}"
            slide = slides[slide_idx]
            _attach_image_to_slide(slide, img_url, generate_id)
            krea_images_generated += 1
            logger.info(f"Krea image generated for slide {slide_idx} ({krea_model_id}): {img_url}")

            # Auto-save into the Image Gallery
            try:
                from routes.gallery import auto_save_to_gallery
                await auto_save_to_gallery(
                    image_url=img_url,
                    keywords=f"krea {krea_model_id}: {krea_prompt}",
                    project_id=project_id,
                    project_name="",
                    user_id=user.get("user_id") or user.get("id") or "",
                    company_id=user.get("companyId") or "",
                    db_override=_db,
                )
            except Exception as gal_err:
                logger.warning(f"Krea gallery auto-save failed (non-fatal): {gal_err}")
        except Exception as e:
            logger.error(f"Krea image generation failed for slide {slide_idx}: {e}")
    return krea_images_generated


def _attach_image_to_slide(slide: dict, img_url: str, generate_id):
    """Update existing image element OR add a new one (two-column layout).

    Defensive: if the existing image element is malformed (missing id / position /
    size — common in PPT-imported slides), we *normalize* those fields so the
    frontend can safely select and resize the image. Before this guard, clicking
    the inserted image threw "Missing slideId or elementId" in ProjectContext.
    """
    # Slide dimensions — fallback to 1920x820 when the slide has them as None
    slide_w = slide.get("width") or 1920
    slide_h = slide.get("height") or 820
    # Default two-column image position (right side, 60% width, centered vertically)
    def_x = int(slide_w * 0.55)
    def_y = int(slide_h * 0.10)
    def_w = int(slide_w * 0.40)
    def_h = int(slide_h * 0.75)

    img_found = False
    for el in slide.get("elements", []):
        if el.get("type") == "image":
            el["src"] = img_url
            el["content"] = img_url
            # Normalize critical fields so the frontend can select/resize.
            if not el.get("id"):
                el["id"] = generate_id()
            if el.get("x") is None:
                el["x"] = def_x
            if el.get("y") is None:
                el["y"] = def_y
            if not el.get("width"):
                el["width"] = def_w
            if not el.get("height"):
                el["height"] = def_h
            if not isinstance(el.get("style"), dict):
                el["style"] = {"borderRadius": "12px"}
            img_found = True
            break
    if not img_found:
        slide.setdefault("elements", [])
        slide["elements"].append({
            "id": generate_id(), "type": "image",
            "x": def_x, "y": def_y, "width": def_w, "height": def_h,
            "src": img_url, "content": img_url,
            "style": {"borderRadius": "12px"}, "startTime": 0,
            "animations": [{"id": generate_id(), "type": "entrance", "effect": "fade",
                           "trigger": "withPrevious", "duration": 0.5, "delay": 0.3}],
        })
        for el in slide.get("elements", []):
            if el.get("type") in ("html", "text") and (el.get("width") or 0) > 1200:
                el["width"] = int(slide_w * 0.55) - 20
                el["x"] = 60


def _collect_avatar_scenes(result: dict, slides: list) -> list:
    """Collect avatar scene metadata from updatedSlides + newSlides."""
    scenes = []
    for ns in result.get("newSlides", []):
        if not isinstance(ns, dict):
            continue
        avatar_scene = ns.get("avatarScene")
        if avatar_scene and isinstance(avatar_scene, dict):
            ns_title = ns.get("title", "")
            target_slide_id = None
            for s in slides:
                if s.get("title") == ns_title:
                    target_slide_id = s.get("id")
                    break
            if not target_slide_id:
                after_idx = ns.get("afterIndex", 0)
                insert_at = min(after_idx + 1, len(slides) - 1)
                if 0 <= insert_at < len(slides):
                    target_slide_id = slides[insert_at].get("id")
            if target_slide_id:
                scenes.append({
                    "slideId": target_slide_id,
                    "slideTitle": ns.get("title", "Avatar Scene"),
                    "narrationScript": avatar_scene.get("narrationScript", ""),
                    "backgroundPrompt": avatar_scene.get("backgroundPrompt", ""),
                    "avatarPosition": avatar_scene.get("avatarPosition", "left"),
                    "avatarId": "",
                    "voiceId": "",
                    "bgStatus": "pending",
                    "audioStatus": "pending",
                    "heygenStatus": "pending",
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                })

    for upd in result.get("updatedSlides", []):
        if not isinstance(upd, dict):
            continue
        avatar_scene = upd.get("avatarScene")
        if avatar_scene and isinstance(avatar_scene, dict):
            idx = upd.get("slideIndex")
            if idx is not None and 0 <= idx < len(slides):
                target_slide_id = slides[idx].get("id")
                if target_slide_id:
                    scenes.append({
                        "slideId": target_slide_id,
                        "slideTitle": upd.get("title", f"Slide {idx + 1}"),
                        "narrationScript": avatar_scene.get("narrationScript", ""),
                        "backgroundPrompt": avatar_scene.get("backgroundPrompt", ""),
                        "avatarPosition": avatar_scene.get("avatarPosition", "left"),
                        "avatarId": "",
                        "voiceId": "",
                        "bgStatus": "pending",
                        "audioStatus": "pending",
                        "heygenStatus": "pending",
                        "createdAt": datetime.now(timezone.utc).isoformat(),
                    })
    return scenes


@router.post("/agent/courses/{project_id}/undo-improvements")
async def agent_undo_improvements(project_id: str, user: dict = Depends(require_auth)):
    """Undo the last applied improvements by restoring the saved snapshot."""
    await load_authorized_project(project_id, user)
    snapshot = await db.course_snapshots.find_one({"projectId": project_id}, {"_id": 0})
    if not snapshot:
        raise HTTPException(404, "Nenhum snapshot encontrado para desfazer.")

    await update_project(project_id, {"course": snapshot["course"]})
    await db.course_snapshots.delete_one({"projectId": project_id})

    slides = snapshot["course"].get("slides", [])
    return {
        "status": "ok",
        "message": "Melhorias desfeitas com sucesso.",
        "totalSlides": len(slides),
    }


# =============================================================================
# AVATAR SCENE SETTINGS & GENERATION
# =============================================================================

class AvatarSceneSettings(BaseModel):
    maxScenes: int = 3
    defaultAvatarId: Optional[str] = None
    defaultVoiceId: Optional[str] = None


@router.get("/agent/projects/{project_id}/avatar-settings")
async def get_avatar_settings(project_id: str, user: dict = Depends(require_auth)):
    """Get avatar scene settings for a project."""
    project = await load_authorized_project(project_id, user)
    settings = project.get("avatarSceneSettings", {"maxScenes": 3, "defaultAvatarId": None, "defaultVoiceId": None})
    return settings


@router.put("/agent/projects/{project_id}/avatar-settings")
async def update_avatar_settings(project_id: str, settings: AvatarSceneSettings, user: dict = Depends(require_auth)):
    """Update avatar scene settings for a project."""
    await load_authorized_project(project_id, user)
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {
            "avatarSceneSettings": settings.model_dump(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )
    return {"status": "ok", "settings": settings.model_dump()}


@router.get("/agent/projects/{project_id}/avatar-generation-status")
async def get_avatar_generation_status(project_id: str, user: dict = Depends(require_auth)):
    """Get status of avatar scene generation (background image and HeyGen video)."""
    project = await load_authorized_project(project_id, user)
    pending = project.get("avatarScenePending", [])
    if not pending:
        return {"status": "no_pending", "scenes": []}

    # Check HeyGen video status for any pending items
    for scene in pending:
        if scene.get("heygenVideoId") and scene.get("heygenStatus") == "processing":
            try:
                async with httpx.AsyncClient(timeout=30.0) as http_client:
                    resp = await heygen_v3_request(http_client, 'GET',
                        f"{HEYGEN_BASE_URL}/v1/video_status.get?video_id={scene['heygenVideoId']}",
                        headers=HEYGEN_HEADERS,
                    )
                    if resp.status_code == 200:
                        vdata = resp.json().get("data", {})
                        status = vdata.get("status", "")
                        if status == "completed":
                            video_url = vdata.get("video_url", "")
                            scene["heygenStatus"] = "completed"
                            scene["heygenVideoUrl"] = video_url
                            # Update the slide with the video element
                            await _apply_heygen_video_to_slide(
                                project_id, scene["slideId"], video_url,
                                scene.get("avatarPosition", "left")
                            )
                        elif status == "failed":
                            scene["heygenStatus"] = "failed"
                            scene["heygenError"] = vdata.get("error", {}).get("message", "Unknown error")
            except Exception as e:
                logger.warning(f"HeyGen status check failed: {e}")

    # Persist updated status
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"avatarScenePending": pending}}
    )

    all_done = all(
        scene.get("bgStatus") in ("completed", "failed", "skipped") and
        scene.get("audioStatus") in ("completed", "failed", "skipped") and
        scene.get("heygenStatus") in ("completed", "failed", "skipped", None, "")
        for scene in pending
    )

    return {
        "status": "completed" if all_done else "processing",
        "scenes": [{k: v for k, v in s.items() if k != "_id"} for s in pending],
    }


async def _apply_heygen_video_to_slide(project_id: str, slide_id: str, video_url: str, position: str):
    """Add HeyGen video element to a slide after generation completes."""
    from models import generate_id
    project = await db.projects.find_one({"id": project_id}, {"_id": 0, "course.slides": 1})
    if not project:
        return
    slides = project.get("course", {}).get("slides", [])
    for slide in slides:
        if slide.get("id") == slide_id:
            # Position the video element based on avatarPosition
            if position == "right":
                vx, vy, vw, vh = 1320, 120, 520, 520
            elif position == "center":
                vx, vy, vw, vh = 700, 100, 520, 520
            else:  # left
                vx, vy, vw, vh = 80, 120, 520, 520

            video_el = {
                "id": generate_id(),
                "type": "video",
                "x": vx, "y": vy,
                "width": vw, "height": vh,
                "src": video_url,
                "autoplay": True,
                "loop": False,
                "style": {},
                "startTime": 0,
                "animations": [],
            }
            slide.setdefault("elements", []).append(video_el)
            break

    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"course.slides": slides, "updatedAt": datetime.now(timezone.utc).isoformat()}}
    )
    logger.info(f"HeyGen video applied to slide {slide_id} in project {project_id}")


async def _trigger_avatar_scene_generation(project_id: str, scenes: list):
    """Background task: generate background images and HeyGen avatar videos (with native TTS) for avatar scenes."""
    _db = await _get_bg_motor_db()

    for scene in scenes:
        slide_id = scene.get("slideId", "")
        try:
            # 1. Generate background image via Gemini Nano Banana
            bg_prompt = scene.get("backgroundPrompt", "")
            bg_url = None
            if bg_prompt:
                try:
                    from emergentintegrations.llm.chat import LlmChat, UserMessage
                    emergent_key = os.environ.get("OPENAI_API_KEY", "").strip() or os.environ.get("EMERGENT_LLM_KEY", "").strip()
                    chat = LlmChat(
                        api_key=emergent_key,
                        session_id=f"avatar_bg_{uuid.uuid4().hex[:8]}",
                        system_message="You are an image generator.",
                    ).with_model("gemini", "gemini-3-pro-image-preview").with_params(modalities=["image", "text"])

                    full_prompt = f"Professional photorealistic background for educational video scene: {bg_prompt}. No text, no watermarks, high quality, cinematic lighting, suitable as video call background. 16:9 aspect ratio."
                    text_resp, images = await chat.send_message_multimodal_response(UserMessage(text=full_prompt))
                    if images and len(images) > 0:
                        img_bytes = base64.b64decode(images[0]['data'])
                        import hashlib
                        seed = hashlib.md5(bg_prompt.encode(), usedforsecurity=False).hexdigest()[:10]
                        fname = f"avatar_bg_{seed}.png"
                        fpath = os.path.join(str(PROJECTS_DIR), project_id, "assets", fname)
                        os.makedirs(os.path.dirname(fpath), exist_ok=True)
                        with open(fpath, "wb") as f:
                            f.write(img_bytes)
                        bg_url = f"/api/projects/{project_id}/assets/{fname}"

                        # Persist in MongoDB with retry
                        try:
                            from services.asset_store import store_asset_async
                            await store_asset_async(_db, project_id, fname, fpath)
                            logger.info(f"Avatar BG persisted to MongoDB: {project_id}/{fname}")
                        except Exception as persist_err:
                            logger.error(f"Failed to persist avatar BG in MongoDB (attempt 1): {persist_err}")
                            # Retry once
                            try:
                                import asyncio as _aio
                                await _aio.sleep(2)
                                await store_asset_async(_db, project_id, fname, fpath)
                                logger.info(f"Avatar BG persisted to MongoDB on retry: {project_id}/{fname}")
                            except Exception as retry_err:
                                logger.error(f"Failed to persist avatar BG in MongoDB (attempt 2): {retry_err}")

                        # Apply background to slide
                        await _db.projects.update_one(
                            {"id": project_id, "course.slides.id": slide_id},
                            {"$set": {"course.slides.$.backgroundImage": bg_url}}
                        )
                        scene["bgStatus"] = "completed"
                        scene["bgUrl"] = bg_url
                        logger.info(f"Avatar BG generated for slide {slide_id}: {bg_url}")
                    else:
                        scene["bgStatus"] = "failed"
                        scene["bgError"] = "No image generated"
                except Exception as e:
                    logger.error(f"Avatar BG generation failed for slide {slide_id}: {e}")
                    scene["bgStatus"] = "failed"
                    scene["bgError"] = str(e)[:200]
            else:
                scene["bgStatus"] = "skipped"

            # 2. Trigger HeyGen video generation (using HeyGen's native TTS, not ElevenLabs)
            narration_script = scene.get("narrationScript", "")
            avatar_id = scene.get("avatarId", "")
            if not avatar_id:
                proj = await _db.projects.find_one({"id": project_id}, {"_id": 0, "avatarSceneSettings": 1, "id": 1})
                avatar_id = (proj or {}).get("avatarSceneSettings", {}).get("defaultAvatarId", "")

            if narration_script and avatar_id and HEYGEN_API_KEY:
                scene["audioStatus"] = "skipped"  # No separate audio step — HeyGen handles TTS
                try:
                    # Get the HeyGen voice_id from scene or project settings
                    heygen_voice_id = scene.get("voiceId", "")
                    if not heygen_voice_id:
                        proj = await _db.projects.find_one({"id": project_id}, {"_id": 0, "avatarSceneSettings": 1})
                        heygen_voice_id = (proj or {}).get("avatarSceneSettings", {}).get("defaultVoiceId", "")

                    # If still no voice, fetch a PT-BR voice from HeyGen API
                    if not heygen_voice_id:
                        try:
                            async with httpx.AsyncClient(timeout=15.0) as vc:
                                vresp = await heygen_v3_request(vc, 'GET',
                                    f"{HEYGEN_BASE_URL}/v2/voices",
                                    headers=HEYGEN_HEADERS,
                                    catalog_cache=True,
                                )
                                if vresp.status_code == 200:
                                    all_voices = vresp.json().get("data", {}).get("voices", [])
                                    # Priority: pt-BR > any Portuguese > first available
                                    pt_br_voices = [v for v in all_voices if v.get('language', '').lower() == 'pt-br' or "brazil" in v.get("language", "").lower() or "brasil" in v.get("language", "").lower()]
                                    pt_voices = [v for v in all_voices if v.get('language', '').lower().startswith('pt') or "portuguese" in v.get("language", "").lower() or "português" in v.get("language", "").lower()]
                                    if pt_br_voices:
                                        heygen_voice_id = pt_br_voices[0].get("voice_id", "")
                                        logger.info(f"Auto-selected PT-BR HeyGen voice: {pt_br_voices[0].get('name', '')} ({heygen_voice_id})")
                                    elif pt_voices:
                                        heygen_voice_id = pt_voices[0].get("voice_id", "")
                                        logger.info(f"Auto-selected Portuguese HeyGen voice: {pt_voices[0].get('name', '')} ({heygen_voice_id})")
                                    elif all_voices:
                                        heygen_voice_id = all_voices[0].get("voice_id", "")
                                        logger.warning(f"No PT-BR voice found, using first available: {all_voices[0].get('name', '')} ({heygen_voice_id})")
                        except Exception as ve:
                            logger.warning(f"Failed to fetch HeyGen voices for fallback: {ve}")

                    if not heygen_voice_id:
                        scene["heygenStatus"] = "failed"
                        scene["heygenError"] = "Nenhuma voz HeyGen válida encontrada"
                        logger.error("No valid HeyGen voice found for avatar scene")
                        # Update pending status before continuing
                        await _db.projects.update_one(
                            {"id": project_id, "avatarScenePending.slideId": slide_id},
                            {"$set": {
                                "avatarScenePending.$.bgStatus": scene.get("bgStatus", "pending"),
                                "avatarScenePending.$.bgUrl": scene.get("bgUrl"),
                                "avatarScenePending.$.audioStatus": scene.get("audioStatus", "skipped"),
                                "avatarScenePending.$.heygenStatus": "failed",
                                "avatarScenePending.$.heygenError": scene.get("heygenError"),
                            }}
                        )
                        continue

                    logger.info(f"HeyGen using native TTS: voice_id={heygen_voice_id}")
                    used_transparent = False

                    async with httpx.AsyncClient(timeout=60.0) as http_client:
                        response = None

                        # Strategy 1: Try transparent WebM (v1/video.webm) — same as manual creation
                        webm_payload = {
                            "avatar_pose_id": avatar_id,
                            "avatar_style": "normal",
                            "input_text": narration_script[:5000],
                            "voice_id": heygen_voice_id,
                            "dimension": {"width": 1280, "height": 720},
                        }
                        logger.info(f"HeyGen trying WebM transparent: avatar={avatar_id}, voice_id={heygen_voice_id}")
                        try:
                            response = await heygen_v3_request(http_client, 'POST',
                                f"{HEYGEN_BASE_URL}/v1/video.webm",
                                headers=HEYGEN_HEADERS,
                                json=webm_payload,
                            )
                            if response.status_code == 200:
                                used_transparent = True
                                logger.info("HeyGen WebM transparent succeeded")
                            elif response.status_code in (400, 422):
                                logger.warning(f"WebM transparent failed ({response.status_code}): {response.text[:200]}")
                                response = None
                        except Exception as webm_err:
                            logger.warning(f"WebM request error: {webm_err}")
                            raise  # Unknown outcome: never submit a second paid video.

                        # Strategy 2: Fallback to standard v2 (same as manual creation flow)
                        if response is None:
                            fallback_payload = {
                                "video_inputs": [{
                                    "character": {
                                        "type": "avatar",
                                        "avatar_id": avatar_id,
                                        "avatar_style": "normal"
                                    },
                                    "voice": {
                                        "type": "text",
                                        "input_text": narration_script[:5000],
                                        "voice_id": heygen_voice_id,
                                    },
                                }],
                                "dimension": {"width": 1280, "height": 720},
                                "title": f"AvatarScene-{project_id[:8]}-{slide_id[:8]}"
                            }
                            logger.info(f"HeyGen fallback v2: avatar={avatar_id}, voice_id={heygen_voice_id}")
                            response = await heygen_v3_request(http_client, 'POST',
                                f"{HEYGEN_BASE_URL}/v2/video/generate",
                                headers=HEYGEN_HEADERS,
                                json=fallback_payload,
                            )

                        if response.status_code == 200:
                            data = response.json()
                            video_id = data.get("data", {}).get("video_id")
                            if video_id:
                                await _db.heygen_videos.insert_one({
                                    "video_id": video_id,
                                    "avatar_id": avatar_id,
                                    "voice_id": heygen_voice_id,
                                    "script": narration_script[:500],
                                    "title": f"AvatarScene-{slide_id[:8]}",
                                    "status": "processing",
                                    "transparent": used_transparent,
                                    "project_id": project_id,
                                    "slide_id": slide_id,
                                    "created_at": datetime.now(timezone.utc),
                                })
                                scene["heygenVideoId"] = video_id
                                scene["heygenStatus"] = "processing"
                                scene["transparent"] = used_transparent
                                logger.info(f"HeyGen avatar video triggered: {video_id} (transparent={used_transparent}) for slide {slide_id}")
                            else:
                                scene["heygenStatus"] = "failed"
                                scene["heygenError"] = "No video_id in response"
                        else:
                            resp_text = response.text[:300]
                            scene["heygenStatus"] = "failed"
                            scene["heygenError"] = resp_text
                            logger.error(f"HeyGen avatar generation failed ({response.status_code}): {resp_text}")
                except Exception as e:
                    scene["heygenStatus"] = "failed"
                    scene["heygenError"] = str(e)[:200]
                    logger.error(f"HeyGen avatar trigger error: {e}")
            else:
                scene["audioStatus"] = "skipped"
                scene["heygenStatus"] = "skipped" if not narration_script else "skipped_no_avatar"

            # Update pending status
            await _db.projects.update_one(
                {"id": project_id, "avatarScenePending.slideId": slide_id},
                {"$set": {
                    "avatarScenePending.$.bgStatus": scene.get("bgStatus", "pending"),
                    "avatarScenePending.$.bgUrl": scene.get("bgUrl"),
                    "avatarScenePending.$.audioStatus": scene.get("audioStatus", "pending"),
                    "avatarScenePending.$.audioUrl": scene.get("audioUrl"),
                    "avatarScenePending.$.heygenVideoId": scene.get("heygenVideoId"),
                    "avatarScenePending.$.heygenStatus": scene.get("heygenStatus", "pending"),
                }}
            )

        except Exception as e:
            logger.error(f"Avatar scene generation error for slide {slide_id}: {e}")



@router.post("/agent/sessions/{session_id}/add-scenario")
async def add_scenario_to_project(session_id: str, data: dict):
    """Add a scenario slide to an existing project via agent chat request."""
    session = await db.agent_sessions.find_one({"id": session_id})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    project_id = data.get("projectId") or session.get("projectId")
    if not project_id:
        raise HTTPException(status_code=400, detail="No project associated")

    theme = data.get("theme", "")
    objectives = data.get("objectives", "")
    audience = data.get("audience", "")

    # Use course config as defaults
    config = session.get("config", {})
    if not theme:
        theme = config.get("title", "Cenário interativo")
    if not objectives:
        objectives = config.get("objectives", "Praticar tomada de decisão")
    if not audience:
        audience = config.get("audience", "")

    # Generate scenario via AI
    from services.scenario_service import generate_scenario_with_ai
    try:
        scenario_data = await generate_scenario_with_ai({
            "project_id": project_id,
            "theme": theme,
            "objectives": objectives,
            "audience": audience,
            "complexity": "intermediate",
            "industry": "",
            "duration_minutes": 10,
            "language": "pt-BR",
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Falha na geração do cenário: {str(e)}")

    # Save scenario to DB
    from models import generate_id
    from datetime import datetime, timezone
    scenario_id = generate_id()
    now_str = datetime.now(timezone.utc).isoformat()

    scenario_doc = {
        "id": scenario_id,
        "project_id": project_id,
        "title": scenario_data.get("title", "Cenário"),
        "description": scenario_data.get("description", ""),
        "context": scenario_data.get("context", ""),
        "characters": scenario_data.get("characters", []),
        "learning_objectives": scenario_data.get("learning_objectives", []),
        "competencies_evaluated": scenario_data.get("competencies_evaluated", []),
        "nodes": scenario_data.get("nodes", []),
        "start_node_id": scenario_data["nodes"][0]["id"] if scenario_data.get("nodes") else None,
        "config": {"theme": theme, "objectives": objectives, "audience": audience},
        "created_at": now_str,
        "updated_at": now_str,
    }
    await db.scenarios.insert_one(scenario_doc)
    scenario_doc.pop("_id", None)

    # Create a new slide with the scenario
    project = await db.projects.find_one({"id": project_id})
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    slides = project.get("course", {}).get("slides", [])
    new_slide_id = generate_id()

    # Get background from last slide or use default
    last_bg = "#0f172a"
    if slides:
        last_bg = slides[-1].get("background", "#0f172a")

    new_slide = {
        "id": new_slide_id,
        "background": last_bg,
        "elements": [
            {
                "id": generate_id(), "type": "scenario",
                "x": 0, "y": 0, "width": 1920, "height": 820,
                "content": scenario_id,
                "scenarioData": scenario_doc,
                "style": {}, "startTime": 0, "animations": [],
            }
        ],
        "notes": f"Cenário interativo: {scenario_doc['title']}",
        "duration": 5.0,
    }

    slides.append(new_slide)
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"course.slides": slides, "updatedAt": datetime.now(timezone.utc).isoformat()}}
    )

    return {
        "success": True,
        "message": f"Cenário '{scenario_doc['title']}' adicionado ao curso!",
        "scenario": scenario_doc,
        "slideId": new_slide_id,
        "slideIndex": len(slides) - 1,
    }


# =============================================================================
# STORYBOARD APPROVAL WORKFLOW
# =============================================================================

@router.post("/agent/sessions/{session_id}/update-storyboard-text")
async def update_storyboard_text(session_id: str, data: dict, request: Request, user: dict = Depends(require_auth)):
    """Save inline text edits to the storyboard slides."""
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        await _owned_diagnostic_session(session_id,user)
        raise HTTPException(409,'O texto original é protegido. Revise títulos e módulos na Estrutura; para corrigir o material-base, reenvie o original.')

    edits = data.get("edits", {})
    # edits = { "0": { "title": "...", "elements": [{"index": 0, "content": "..."}], "narrationScript": "..." }, ... }
    storyboard = s.get("storyboard")
    if not storyboard or not storyboard.get("slides"):
        raise HTTPException(400, "No storyboard to edit")

    slides = storyboard["slides"]
    edited_count = 0
    for idx_str, changes in edits.items():
        idx = int(idx_str)
        if idx < 0 or idx >= len(slides):
            continue
        slide = slides[idx]
        if "title" in changes:
            slide["title"] = changes["title"]
            edited_count += 1
        if "narrationScript" in changes:
            slide["narrationScript"] = changes["narrationScript"]
            edited_count += 1
        if "elements" in changes:
            for el_edit in changes["elements"]:
                el_idx = el_edit.get("index", -1)
                if 0 <= el_idx < len(slide.get("elements", [])):
                    slide["elements"][el_idx]["content"] = el_edit["content"]
                    edited_count += 1

    storyboard["slides"] = slides
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "storyboard": storyboard,
            "lastEditedBy": user.get("user_id"),
            "lastEditedAt": datetime.now(timezone.utc).isoformat(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )
    return {"status": "ok", "editedFields": edited_count}


@router.post("/agent/sessions/{session_id}/storyboard-chat")
async def storyboard_chat(session_id: str, data: dict, request: Request, user: dict = Depends(require_auth)):
    """Conversational chat for the Storyboard review step.

    User sends a natural-language instruction ("reescreva a narracao do slide 3
    num tom mais informal", "adicione um slide entre 2 e 3 sobre exemplos
    praticos", "remova o slide final"). The LLM interprets, produces a set
    of structured edits, and the backend applies them atomically.

    Body: `{message: str, history: [{role, content}]}` — history optional.

    Returns: `{reply, edits, storyboard}` where:
      - reply: human-friendly confirmation/explanation
      - edits: structured diff description of what changed
      - storyboard: fresh storyboard post-edit (so frontend can re-render)
    """
    message = (data.get("message") or "").strip()
    if not message:
        raise HTTPException(400, "Mensagem vazia")

    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if (s.get('config') or {}).get('contentMode')=='didactic_structuring':
        await _owned_diagnostic_session(session_id,user)
        raise HTTPException(409,'Use a revisão da Estruturação Didática e seus orçamentos; o Chat não pode completar ou reescrever os blocos originais.')

    storyboard = s.get("storyboard")
    if not storyboard or not storyboard.get("slides"):
        raise HTTPException(400, "Session nao tem storyboard para editar")

    slides = storyboard["slides"]

    # Build a compact storyboard summary for the LLM (avoid sending huge HTML)
    slides_summary = []
    for i, sl in enumerate(slides):
        # Keep elements brief — the LLM only needs titles and textual content
        elements_brief = []
        for ei, el in enumerate((sl.get("elements") or [])[:8]):
            t = el.get("type", "")
            c = (el.get("content") or el.get("htmlContent") or "")[:250]
            elements_brief.append({"i": ei, "type": t, "content": c})
        slides_summary.append({
            "index": i,
            "title": sl.get("title", ""),
            "narrationScript": (sl.get("narrationScript") or "")[:600],
            "notes": (sl.get("notes") or "")[:200],
            "elements": elements_brief,
        })

    history = data.get("history") or []
    # Truncate history to last 6 turns so we don't blow the context
    history = history[-6:]

    # Build the LLM prompt — responses MUST be strict JSON
    system_prompt = """Voce e um assistente conversacional de edicao de Storyboard de curso e-learning.

O usuario te pede alteracoes em linguagem natural sobre um storyboard existente. Sua tarefa:
1. Interpretar a intencao (editar texto visivel, regerar narracao audio, adicionar/remover slides, reordenar).
2. Gerar uma RESPOSTA amigavel em portugues explicando o que vai fazer.
3. Gerar uma lista ESTRUTURADA de operacoes que o backend vai aplicar atomicamente.

## CONCEITOS — diferenca CRITICA
- **Texto do slide** (o que aparece NA TELA durante o curso): titulo + elementos textuais (`elements[].content`). Pedidos como "reescreva o slide", "resume o slide", "deixe o slide mais curto", "reformule o conteudo" se referem AQUI.
- **Narracao** (`narrationScript`): roteiro de audio falado por uma voz IA. So edita quando o usuario disser EXPLICITAMENTE "narracao", "audio", "voz", "fala", "roteiro de narracao" ou "tom de voz".
- Quando AMBIGUO, o padrao DEVE ser editar o TEXTO DO SLIDE (e' o que o aluno ve), nao a narracao.

## Tipos de operacao suportados
- `edit_title`: {index: int, title: str} — editar so o titulo
- `rewrite_slide`: {index: int, title?: str, elements: [{content: str}]} — REESCREVE TODO o texto visivel do slide. Use para "reescreva o slide N", "resume o slide", "deixe mais curto", "reformule". Voce DEVE preencher `elements` com os novos textos (1 ou 2 paragrafos no maximo).
- `edit_element`: {slideIndex: int, elementIndex: int, content: str} — editar UM elemento textual especifico (use quando o usuario pedir mudanca pontual, ex: "troque a palavra X por Y no slide 3").
- `edit_narration`: {index: int, narrationScript: str} — editar APENAS o roteiro de audio. Use SO se o usuario mencionou "narracao", "audio", "voz" ou "fala".
- `edit_notes`: {index: int, notes: str} — editar as notas do designer.
- `add_slide`: {insertAfter: int, title: str, narrationScript: str, notes: str, elements: [{type: "text", content: str}]}
- `delete_slide`: {index: int}
- `move_slide`: {fromIndex: int, toIndex: int}

## Regras
- Indices sao 0-based. Quando o usuario diz "slide 3", significa index=2.
- Se a instrucao for ambigua (ex: "melhore isso"), retorne ops=[] e peca esclarecimento no reply.
- NAO invente slides novos a menos que o usuario peca explicitamente.
- Para `rewrite_slide`: produza 1 ou 2 itens em `elements` (titulo da secao + paragrafo, OU paragrafo unico). NAO retorne mais de 2 elements — slides com muitos blocos viram densos demais.
- Para `edit_narration`: tom conversacional, 40-100 palavras, sem jargoes.
- Para `add_slide`, use `insertAfter: -1` para inserir no inicio.

## Exemplos de decisao

USUARIO: "reescreva o slide 2 de forma mais resumida"
→ INTENCAO: reescrever TEXTO DO SLIDE (nao mencionou narracao)
→ OP: `rewrite_slide` no index=1 com elements curtos.

USUARIO: "deixe a narracao do slide 3 mais informal"
→ INTENCAO: editar NARRACAO (mencionou explicitamente)
→ OP: `edit_narration` no index=2.

USUARIO: "no slide 5 troque a palavra 'execucao' por 'implementacao'"
→ INTENCAO: edicao pontual em um elemento textual
→ OP: `edit_element` no elementIndex correto.

USUARIO: "reescreva tudo do slide 4 e tambem a narracao"
→ INTENCAO: AMBOS
→ OPS: 2 ops — `rewrite_slide` + `edit_narration`.

## Formato de resposta (JSON estrito)
```json
{
  "reply": "Vou reescrever o texto do slide 2 de forma mais resumida.",
  "ops": [
    {"type": "rewrite_slide", "index": 1, "title": "Linha do Tempo do Hardware",
     "elements": [
       {"content": "Mineracao evoluiu de CPUs (2009) a ASICs (2013+). Cada geracao trouxe ganhos de hashrate de ate 100x."},
       {"content": "Para o minerador profissional, entender essa cronologia e fundamental para avaliar Time-to-ROI."}
     ]}
  ]
}
```
Se nao entender, retorne ops=[] e um reply pedindo esclarecimento.
"""

    user_prompt = f"""STORYBOARD ATUAL (resumo):
{json.dumps(slides_summary, ensure_ascii=False)[:8000]}

CONVERSA ANTERIOR:
{json.dumps(history, ensure_ascii=False) if history else '(primeira mensagem)'}

USUARIO: {message}"""

    # Call LLM
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
        emergent_key = os.environ.get("OPENAI_API_KEY", "").strip() or os.environ.get("EMERGENT_LLM_KEY", "").strip()
        chat = LlmChat(
            api_key=emergent_key,
            session_id=f"storyboard_chat_{session_id}_{uuid.uuid4().hex[:6]}",
            system_message=system_prompt,
        ).with_model("openai", os.environ.get("OPENAI_TEXT_MODEL", "gpt-4o"))
        raw = await chat.send_message(UserMessage(text=user_prompt))
    except Exception as e:
        logger.warning(f"Storyboard chat LLM error: {e}")
        try:
            from emergentintegrations.llm.chat import LlmChat, UserMessage
            emergent_key = os.environ.get("OPENAI_API_KEY", "").strip() or os.environ.get("EMERGENT_LLM_KEY", "").strip()
            chat = LlmChat(
                api_key=emergent_key,
                session_id=f"storyboard_chat_{session_id}_{uuid.uuid4().hex[:6]}",
                system_message=system_prompt,
            ).with_model("openai", "gpt-4o")
            raw = await chat.send_message(UserMessage(text=user_prompt))
        except Exception as e2:
            raise HTTPException(500, f"Erro no LLM: {str(e2)[:100]}")

    # Extract JSON from LLM response
    parsed = None
    m = re.search(r"```json\s*([\s\S]*?)```", raw)
    if m:
        try:
            parsed = json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass
    if parsed is None:
        try:
            parsed = json.loads(raw.strip())
        except json.JSONDecodeError:
            parsed = {"reply": raw[:500], "ops": []}

    reply = parsed.get("reply") or "Entendi sua solicitacao."
    ops = parsed.get("ops") or []

    # Apply ops atomically
    applied = []
    # Work on a mutable list to support inserts/deletes/reorders
    for op in ops:
        try:
            op_type = op.get("type")
            if op_type == "edit_title":
                idx = int(op["index"])
                if 0 <= idx < len(slides):
                    slides[idx]["title"] = str(op.get("title", ""))
                    applied.append({"type": op_type, "index": idx})
            elif op_type == "edit_narration":
                idx = int(op["index"])
                if 0 <= idx < len(slides):
                    slides[idx]["narrationScript"] = str(op.get("narrationScript", ""))
                    applied.append({"type": op_type, "index": idx})
            elif op_type == "edit_notes":
                idx = int(op["index"])
                if 0 <= idx < len(slides):
                    slides[idx]["notes"] = str(op.get("notes", ""))
                    applied.append({"type": op_type, "index": idx})
            elif op_type == "edit_element":
                s_idx = int(op["slideIndex"])
                e_idx = int(op["elementIndex"])
                if 0 <= s_idx < len(slides):
                    els = slides[s_idx].get("elements") or []
                    if 0 <= e_idx < len(els):
                        els[e_idx]["content"] = str(op.get("content", ""))
                        applied.append({"type": op_type, "slideIndex": s_idx, "elementIndex": e_idx})
            elif op_type == "rewrite_slide":
                # NEW (2026-05-15): rewrites the entire visible content of a
                # slide. This is what the user actually means 95% of the time
                # when they say "reescreva o slide N" — NOT just the narration.
                # Logic mirrors the density-suggestion apply flow:
                #  1. Find all textual elements (text/html/paragraph/title/heading).
                #  2. Replace the FIRST textual element with the new content
                #     (joined from the LLM's `elements` list), keeping its
                #     position and box.
                #  3. Drop the remaining textual elements so the new shorter
                #     prose doesn't compete with old leftovers.
                #  4. Optionally update the slide title if the LLM provided one.
                idx = int(op["index"])
                if 0 <= idx < len(slides):
                    new_title = op.get("title")
                    new_elements_raw = op.get("elements") or []
                    if new_title is not None and str(new_title).strip():
                        slides[idx]["title"] = str(new_title).strip()
                    # Compose the new textual content. If LLM gave multiple
                    # blocks, join them with double newlines so it reads as
                    # paragraphs. If empty, skip element rewrite.
                    new_content_parts = []
                    new_html_parts = []
                    def _esc(s):
                        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                    for blk in new_elements_raw[:3]:  # safety cap
                        c = (blk or {}).get("content")
                        if c and str(c).strip():
                            txt = str(c).strip()
                            new_content_parts.append(txt)
                            new_html_parts.append(
                                f'<p style="margin:0 0 .8em 0;font-size:26px;line-height:1.5">{_esc(txt)}</p>'
                            )
                    if new_content_parts:
                        plain_text = "\n\n".join(new_content_parts)
                        html_content = "".join(new_html_parts)
                        TEXTUAL_TYPES = {"text", "html", "paragraph", "title", "heading"}
                        els = list(slides[idx].get("elements") or [])
                        textual_indices = [
                            i for i, el in enumerate(els)
                            if (el.get("type") or "").lower() in TEXTUAL_TYPES
                            and not el.get("isBrandLogo")
                        ]
                        if textual_indices:
                            # Pick LARGEST textual element by area as the
                            # survivor (avoids squashing into a 50px header).
                            def _area(i):
                                e = els[i]
                                return (e.get("width") or 0) * (e.get("height") or 0)
                            survivor_idx = max(textual_indices, key=_area)
                            tgt = els[survivor_idx]
                            is_html_type = (tgt.get("type") or "").lower() == "html"
                            tgt["content"] = plain_text
                            if is_html_type or tgt.get("htmlContent"):
                                tgt["htmlContent"] = html_content
                            # Drop the OTHER textual elements
                            to_remove = set(textual_indices) - {survivor_idx}
                            els = [e for i, e in enumerate(els) if i not in to_remove]
                            slides[idx]["elements"] = els
                        else:
                            # No textual element existed — append a new one.
                            slides[idx].setdefault("elements", []).append({
                                "id": f"text-rewrite-{uuid.uuid4().hex[:8]}",
                                "type": "text",
                                "content": plain_text,
                                "htmlContent": html_content,
                                "x": 80, "y": 80, "width": 1760, "height": 600,
                                "style": {"fontSize": "28px", "color": "#0f172a"},
                            })
                        applied.append({"type": op_type, "index": idx})
            elif op_type == "add_slide":
                insert_after = int(op.get("insertAfter", len(slides) - 1))
                new_slide = {
                    "id": str(uuid.uuid4()),
                    "title": str(op.get("title", "Novo Slide")),
                    "narrationScript": str(op.get("narrationScript", "")),
                    "notes": str(op.get("notes", "")),
                    "elements": op.get("elements") or [],
                }
                # Normalize insert position
                pos = max(0, min(len(slides), insert_after + 1))
                slides.insert(pos, new_slide)
                applied.append({"type": op_type, "insertedAt": pos})
            elif op_type == "delete_slide":
                idx = int(op["index"])
                if 0 <= idx < len(slides):
                    slides.pop(idx)
                    applied.append({"type": op_type, "index": idx})
            elif op_type == "move_slide":
                f_idx = int(op["fromIndex"])
                t_idx = int(op["toIndex"])
                if 0 <= f_idx < len(slides) and 0 <= t_idx < len(slides):
                    moved = slides.pop(f_idx)
                    slides.insert(t_idx, moved)
                    applied.append({"type": op_type, "fromIndex": f_idx, "toIndex": t_idx})
        except (ValueError, TypeError, KeyError) as op_err:
            logger.warning(f"storyboard_chat: skipped malformed op {op}: {op_err}")
            continue

    # Persist if any op applied
    if applied:
        storyboard["slides"] = slides
        await db.agent_sessions.update_one(
            {"id": session_id},
            {"$set": {
                "storyboard": storyboard,
                "lastEditedBy": user.get("user_id"),
                "lastEditedAt": datetime.now(timezone.utc).isoformat(),
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }}
        )

    # Append to chat log for history continuity (capped at 50 entries per session)
    try:
        await db.agent_sessions.update_one(
            {"id": session_id},
            {"$push": {
                "storyboardChatLog": {
                    "$each": [
                        {"role": "user", "content": message, "at": datetime.now(timezone.utc).isoformat()},
                        {"role": "assistant", "content": reply, "ops": applied, "at": datetime.now(timezone.utc).isoformat()},
                    ],
                    "$slice": -50,
                }
            }}
        )
    except Exception:
        pass

    return {
        "reply": reply,
        "ops": applied,
        "opsProposed": len(ops),
        "storyboard": storyboard,
    }


@router.post("/agent/sessions/{session_id}/submit-for-approval")
async def submit_for_approval(session_id: str, request: Request, user: dict = Depends(require_auth)):
    """Submit storyboard for approval by Aprovador of a specific company."""
    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if s.get("step") not in ("storyboarded",):
        raise HTTPException(400, f"Session must be in 'storyboarded' step to submit for approval, current: {s.get('step')}")

    body = await request.json()
    target_company_id = body.get("targetCompanyId")
    if not target_company_id:
        raise HTTPException(400, "targetCompanyId is required - select a company to send for approval")

    # Verify company exists
    company = await db.companies.find_one({"id": target_company_id}, {"_id": 0, "name": 1, "id": 1})
    if not company:
        raise HTTPException(404, "Company not found")

    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "step": "pending_approval",
            "targetCompanyId": target_company_id,
            "targetCompanyName": company.get("name", ""),
            "submittedForApprovalBy": user.get("user_id"),
            "submittedForApprovalAt": datetime.now(timezone.utc).isoformat(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )

    # Send email notification to aprovadors of the target company
    try:
        from services.email_service import notify_approval_submitted
        import asyncio
        aprovadors = await db.users.find(
            {"companyId": target_company_id, "roles": {"$in": ["aprovador", "company_admin"]}},
            {"_id": 0, "email": 1}
        ).to_list(20)
        course_title = s.get("config", {}).get("title") or s.get("analysis", {}).get("title", "Sem titulo")
        author_name = user.get("name", "Usuario")
        for apr in aprovadors:
            if apr.get("email"):
                asyncio.create_task(notify_approval_submitted(apr["email"], author_name, course_title, session_id))
    except Exception as e:
        logger.warning(f"Failed to send approval notification: {e}")

    return {"status": "ok", "step": "pending_approval", "targetCompany": company.get("name", "")}


@router.post("/agent/sessions/{session_id}/approve-storyboard")
async def approve_storyboard_by_aprovador(session_id: str, request: Request, user: dict = Depends(require_auth)):
    """Aprovador approves the storyboard, marking it as 'approved'."""
    from routes.auth import has_any_role
    if not has_any_role(user, "aprovador", "super_admin", "company_admin"):
        raise HTTPException(403, "Apenas aprovadores podem aprovar storyboards")

    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if s.get("step") != "pending_approval":
        raise HTTPException(400, f"Session must be in 'pending_approval' step, current: {s.get('step')}")

    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "step": "approved",
            "approvedBy": user.get("user_id"),
            "approvedByName": user.get("name", ""),
            "approvedAt": datetime.now(timezone.utc).isoformat(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )

    # Notify author of approval
    try:
        from services.email_service import notify_approval_approved
        import asyncio
        author_id = s.get("submittedForApprovalBy") or s.get("userId")
        if author_id:
            author = await db.users.find_one({"user_id": author_id}, {"_id": 0, "email": 1})
            if author and author.get("email"):
                course_title = s.get("config", {}).get("title") or s.get("analysis", {}).get("title", "Sem titulo")
                asyncio.create_task(notify_approval_approved(author["email"], user.get("name", "Aprovador"), course_title))
    except Exception as e:
        logger.warning(f"Failed to send approval notification: {e}")

    return {"status": "ok", "step": "approved"}


@router.post("/agent/sessions/{session_id}/reject-storyboard")
async def reject_storyboard(session_id: str, data: dict, request: Request, user: dict = Depends(require_auth)):
    """Aprovador rejects the storyboard, sending it back for revision."""
    from routes.auth import has_any_role
    if not has_any_role(user, "aprovador", "super_admin", "company_admin"):
        raise HTTPException(403, "Apenas aprovadores podem rejeitar storyboards")

    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if s.get("step") != "pending_approval":
        raise HTTPException(400, "Session must be in 'pending_approval' step")

    reason = data.get("reason", "")
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "step": "storyboarded",
            "rejectedBy": user.get("user_id"),
            "rejectedByName": user.get("name", ""),
            "rejectedAt": datetime.now(timezone.utc).isoformat(),
            "rejectionReason": reason,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )

    # Notify author of rejection
    try:
        from services.email_service import notify_approval_rejected
        import asyncio
        author_id = s.get("submittedForApprovalBy") or s.get("userId")
        if author_id:
            author = await db.users.find_one({"user_id": author_id}, {"_id": 0, "email": 1})
            if author and author.get("email"):
                course_title = s.get("config", {}).get("title") or s.get("analysis", {}).get("title", "Sem titulo")
                asyncio.create_task(notify_approval_rejected(author["email"], user.get("name", "Aprovador"), course_title, reason))
    except Exception as e:
        logger.warning(f"Failed to send rejection notification: {e}")

    return {"status": "ok", "step": "storyboarded"}


@router.post("/agent/sessions/{session_id}/resume-from-approval")
async def resume_from_approval(session_id: str, request: Request, user: dict = Depends(require_auth)):
    """Super Admin resumes the course generation after approval."""
    if user.get("role") != "super_admin":
        raise HTTPException(403, "Apenas Super Admins podem retomar a geração")

    s = await db.agent_sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if s.get("step") != "approved":
        raise HTTPException(400, f"Session must be in 'approved' step, current: {s.get('step')}")

    # Move back to storyboarded so the Super Admin can proceed to media config
    await db.agent_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "step": "storyboarded",
            "resumedBy": user.get("user_id"),
            "resumedAt": datetime.now(timezone.utc).isoformat(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }}
    )
    return {"status": "ok", "step": "storyboarded"}
