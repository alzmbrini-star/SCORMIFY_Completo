"""Apply an editorial grid to a controlled comic reader without rebuilding markup."""
import base64
from functools import lru_cache
from pathlib import Path
import re
from typing import Literal

from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT = 'editorial'
AGENT_BLEED = 'agent-bleed'
PROFILES = {
    DEFAULT: 'Assimétrico automático',
    'whole-subjects': 'Dois quadros · imagem inteira, sem cortar personagens',
    'full-bleed': 'Dois quadros · arte até as bordas',
    'opening-reply': 'Dois quadros · fala no alto e réplica abaixo',
    'panorama-left': 'Três quadros · fechamento panorâmico à esquerda',
    'panorama-crop': 'Três quadros · panorâmica com recorte da lembrança',
}
_BODY = re.compile(r'<body\b[^>]*\bdata-comic-reader="v4"[^>]*>')
_FRAMING = re.compile(r' data-comic-framing="[^"]+"')
_READER_STYLE = re.compile(r'<style id="comic-reader-v4">[\s\S]*?</style>')
_EDITORIAL_STYLE = re.compile(r'<style id="comic-editorial-v1">[\s\S]*?</style>')
_AGENT_STYLE = '<style id="comic-safe-bleed-style">'
_AGENT_RUNTIME = '<script id="comic-safe-bleed-runtime">'


class PanelCrop(BaseModel):
    model_config = ConfigDict(extra='forbid')
    top: int = Field(default=0, ge=0, le=35, strict=True)
    right: int = Field(default=0, ge=0, le=20, strict=True)
    bottom: int = Field(default=0, ge=0, le=35, strict=True)
    left: int = Field(default=0, ge=0, le=20, strict=True)
    focusX: int = Field(default=50, ge=0, le=100, strict=True)
    focusY: int = Field(default=50, ge=0, le=100, strict=True)

    @model_validator(mode='after')
    def preserve_enough_area(self):
        if self.top + self.bottom > 55 or self.left + self.right > 35:
            raise ValueError('O recorte precisa manter uma área suficiente da imagem original.')
        return self


class Choice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slideId: str = Field(min_length=1, max_length=200)
    profile: Literal['editorial', 'opening-reply', 'panorama-left', 'panorama-crop', 'whole-subjects', 'full-bleed']
    panels: list[PanelCrop] | None = Field(default=None, min_length=2, max_length=2)
    leftWeight: int | None = Field(default=None, ge=42, le=58, strict=True)
    frameHeight: int | None = Field(default=None, ge=36, le=46, strict=True)

    @model_validator(mode='after')
    def scope_crop(self):
        if self.profile != 'full-bleed' and any(x is not None for x in (self.panels, self.leftWeight, self.frameHeight)):
            raise ValueError('O recorte por quadro é exclusivo do layout de borda a borda.')
        return self


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    rows: list[Choice] = Field(min_length=1, max_length=50)


@lru_cache(maxsize=1)
def stylesheet():
    return Path(__file__).with_name('comic_editorial.css').read_text(encoding='utf-8')


@lru_cache(maxsize=2)
def _agent_asset(suffix):
    return Path(__file__).with_name(f'comic_safe_bleed.{suffix}').read_text(encoding='utf-8')


def compose_agent(document):
    """Default to edge-filled frames only when assembling a new comic."""
    return compose(document, AGENT_BLEED)


def compose(document, profile=DEFAULT, panels=None, *, left_weight=None, frame_height=None):
    """Only add/replace an allowlisted body attribute and a known stylesheet."""
    if profile not in PROFILES and profile != AGENT_BLEED:
        raise ValueError('Composição desconhecida.')
    if document.startswith('__B64__:'):
        decoded = base64.b64decode(document[8:], validate=True).decode()
        result = compose(decoded, profile, panels, left_weight=left_weight, frame_height=frame_height)
        return document if result == decoded else '__B64__:' + base64.b64encode(result.encode()).decode('ascii')
    if not _BODY.search(document) or not _READER_STYLE.search(document):
        raise ValueError('Este slide não usa o leitor HQ compatível.')
    document = _BODY.sub(lambda m: _FRAMING.sub('', m[0][:-1]) + f' data-comic-framing="{profile}">', document, count=1)
    if profile == AGENT_BLEED and _AGENT_RUNTIME not in document:
        document = document.replace('</head>', _AGENT_STYLE + _agent_asset('css') + '</style></head>', 1)
        document = document.replace('</body>', _AGENT_RUNTIME + _agent_asset('js') + '</script></body>', 1)
    css = stylesheet()
    if profile == 'full-bleed' and (left_weight is not None or frame_height is not None):
        left = 54 if left_weight is None else left_weight
        height = 45 if frame_height is None else frame_height
        if type(left) is not int or type(height) is not int or not (42 <= left <= 58 and 36 <= height <= 46):
            raise ValueError('As proporções do quadro estão fora do intervalo permitido.')
        css += ('\n@media(min-width:851px){body[data-comic-framing="full-bleed"] .comic.count-2'
                f'{{grid-template-columns:minmax(0,{left}fr) minmax(0,{100-left}fr);height:min(100%,{height}vw)}}'+'}')
    if profile == 'full-bleed' and panels:
        # Only bounded numbers reach CSS. Never persist arbitrary imported styles.
        for n, panel in enumerate(panels, 1):
            inset = f'{panel.top}% {panel.right}% {panel.bottom}% {panel.left}%'
            css += (f'\nbody[data-comic-framing="full-bleed"] .comic.count-2>.scene:nth-child({n})>.art img'
                    f'{{object-view-box:inset({inset});object-position:{panel.focusX}% {panel.focusY}%}}')
    snippet = '<style id="comic-editorial-v1">' + css + '</style>'
    if _EDITORIAL_STYLE.search(document):
        return _EDITORIAL_STYLE.sub(lambda _: snippet, document, count=1)
    return _READER_STYLE.sub(lambda m: m[0] + snippet, document, count=1)


def compatibility(document):
    """Skip arbitrary HTML, grouped stories and pictures missing from the slide."""
    if not isinstance(document, str) or not document:
        return None
    if document.startswith('__B64__:'):
        try:
            document = base64.b64decode(document[8:], validate=True).decode()
        except (ValueError, UnicodeError):
            return None
    match = _BODY.search(document)
    if not match or not _READER_STYLE.search(document):
        return None
    root = BeautifulSoup(document, 'html.parser')
    stories = root.select('main#reading > .screen.story > .comic')
    if len(stories) != 1:
        return None
    scenes = stories[0].find_all('article', recursive=False, class_='scene')
    if len(scenes) not in (2, 3) or any(not scene.select_one('.art img[src]') for scene in scenes):
        return None
    lines = [scene.select('.dialogues > .bubble') for scene in scenes]
    available = [DEFAULT]
    if len(scenes) == 2:
        available.append('whole-subjects')
        if all(1 <= len(panel) <= 2 and all(len(b.get_text(strip=True)) <= 135 for b in panel) for panel in lines):
            available.append('full-bleed')
    if list(map(len, lines)) == [1, 2] and all(len(b.get_text(strip=True)) <= 112 for panel in lines for b in panel):
        available.append('opening-reply')
    if list(map(len, lines)) == [1, 1, 1] and all(len(b.get_text(strip=True)) <= 140 for panel in lines for b in panel):
        available.extend(('panorama-left', 'panorama-crop'))
    current = _FRAMING.search(match[0])
    return {'panels': len(scenes), 'profiles': [{'id': k, 'label': PROFILES[k]} for k in available],
            'current': current[0].split('"')[1] if current else None}


def options(course, only=None):
    for index, slide in enumerate(course.get('slides') or []):
        if only is not None and slide.get('id') not in only:
            continue
        elements = slide.get('elements') or []
        if not slide.get('id') or len(elements) != 1 or elements[0].get('type') != 'html':
            continue
        if details := compatibility(elements[0].get('htmlContent')):
            yield {'id': slide['id'], 'slide': index + 1, 'title': slide.get('title') or f'Slide {index + 1}', **details}


def placements(course, selection):
    chosen = {choice.slideId: choice for choice in selection.rows}
    if len(chosen) != len(selection.rows):
        raise ValueError('O mesmo slide foi selecionado duas vezes.')
    changes, result = {}, []
    for row in options(course, only=chosen):
        choice = chosen[row['id']]
        profile = choice.profile
        if profile not in {option['id'] for option in row['profiles']}:
            raise ValueError(f'O enquadramento não é compatível com o slide {row["slide"]}.')
        index = row['slide'] - 1
        original = course['slides'][index]['elements'][0]['htmlContent']
        after = compose(original, profile, choice.panels, left_weight=choice.leftWeight, frame_height=choice.frameHeight)
        if after != original:
            changes[f'course.slides.{index}.elements.0.htmlContent'] = after
        result.append({**row, 'profile': profile, 'html': after, 'changed': after != original})
    if len(result) != len(chosen):
        raise ValueError('A seleção contém um slide removido ou não compatível.')
    return changes, result
