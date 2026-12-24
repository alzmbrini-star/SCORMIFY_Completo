"""Preview and plan a CSS-only edit to saved Astryx slides. No generation."""
import base64
import copy
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from services import astryx_gradients as style
from services.slide_layouts import eligible, render_layout_preview, token, unpack


class EditorGradientRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    gradient: style.Gradient | Literal['suggested', 'original'] = 'suggested'
    intensity: style.GradientIntensity = 'soft'
    slideIds: list[str] = Field(default_factory=list, max_length=500)
    previewIndex: int = Field(default=0, ge=0, le=499)
    fingerprint: str = ''
    confirm: bool = Field(default=False, strict=True)


_LESSON = re.compile(r'<main\b[^>]*\bdata-astryx-lesson\s*=', re.I)
_ILLUSTRATED_JOURNEY = re.compile(r'<main\b[^>]*\bid=["\']emp-journey-slide["\']', re.I)


def revision(project, data):
    # Invalidate previous reviews: a saved bulk request can now cover more slides.
    return token(project, f'editor-gradient:v2:{style.DARK_MODEL}:{data.gradient}:{data.intensity}', data.slideIds)


def _html_layer(slide):
    return next(((index, element) for index, element in enumerate(slide.get('elements') or [])
                 if element.get('type') == 'html'), None)


def _content_path(slide_index, layer_index):
    return f'course.slides.{slide_index}.elements.{layer_index}.htmlContent'


def _saved_document(slide):
    ok, reason = eligible(slide, allow_separate_astryx_images=True)
    if not ok:
        return None, reason
    layer = _html_layer(slide)
    if layer is not None and all(e.get('type') == 'image' for i, e in enumerate(slide['elements']) if i != layer[0]):
        index, element = layer
        raw, encoded = unpack(element.get('htmlContent') or '')
        if _LESSON.search(raw) and '</head>' in raw:
            message = ('Só fundo, contraste e cartões existentes; imagens em camadas separadas e animações preservadas.'
                       if len(slide['elements']) > 1 else
                       'Só fundo, contraste e cartões existentes; mantém a composição.')
            return (index, raw, encoded), message
    return None, 'Disponível somente em lições Astryx editáveis. Nenhum slide é convertido.'


def plan(project, data):
    slides = (project.get('course') or {}).get('slides') or []
    ids = set(data.slideIds)
    if len(ids) != len(data.slideIds) or ids - {s.get('id') for s in slides}:
        raise ValueError('Seleção de slides inválida.')
    changes, rows, candidates = {}, [], []
    for i, slide in enumerate(slides):
        if ids and slide.get('id') not in ids:
            continue
        document, reason = _saved_document(slide)
        row = {'id': slide.get('id'), 'slide': i + 1, 'title': slide.get('title') or 'Slide',
               'eligible': document is not None, 'reason': reason}
        rows.append(row)
        if document is None:
            continue
        layer_index, raw, encoded = document
        layout = (slide.get('presentationLayout') or {}).get('resolved')
        illustrated = bool(_ILLUSTRATED_JOURNEY.search(raw))
        inferred = 'astryx-journey' if illustrated else layout
        if not inferred and slide.get('contentType', slide.get('type')) in ('title', 'cover'):
            inferred = 'astryx-editorial'
        gradient = style.suggested(inferred) if data.gradient == 'suggested' else data.gradient
        revised = (style.clear(raw) if gradient == 'original' else
                   style.decorate(raw, gradient, data.intensity, None if illustrated else layout, editor=True))
        row.update(gradient=gradient, intensity=data.intensity, changed=revised != raw)
        if revised != raw:
            changes[_content_path(i, layer_index)] = (
                '__B64__:' + base64.b64encode(revised.encode()).decode() if encoded else revised)
        candidates.append(i)
    return changes, rows, candidates


def preview(project, data, backend_url):
    changes, rows, candidates = plan(project, data)
    index = min(data.previewIndex, max(0, len(candidates) - 1))
    html = ''
    if candidates:
        i = candidates[index]
        slide = copy.deepcopy(project['course']['slides'][i])
        layer_index, element = _html_layer(slide)
        path = _content_path(i, layer_index)
        if path in changes:
            element['htmlContent'] = changes[path]
        html = render_layout_preview(slide, 'Prévia do degradê Astryx', backend_url)
    return {'rows': rows, 'eligible': len(candidates), 'changed': len(changes), 'previewIndex': index,
            'fingerprint': revision(project, data), 'html': html}
