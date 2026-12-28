"""Apply an editorial grid to a controlled comic reader without rebuilding markup."""
import base64
from functools import lru_cache
from pathlib import Path
import re
from typing import Literal

from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field

DEFAULT = 'editorial'
PROFILES = {
    DEFAULT: 'Assimétrico automático',
    'whole-subjects': 'Dois quadros · imagem inteira, sem cortar personagens',
    'opening-reply': 'Dois quadros · fala no alto e réplica abaixo',
    'panorama-left': 'Três quadros · fechamento panorâmico à esquerda',
    'panorama-crop': 'Três quadros · panorâmica com recorte da lembrança',
}
_BODY = re.compile(r'<body\b[^>]*\bdata-comic-reader="v4"[^>]*>')
_FRAMING = re.compile(r' data-comic-framing="[^"]+"')
_READER_STYLE = re.compile(r'<style id="comic-reader-v4">[\s\S]*?</style>')
_EDITORIAL_STYLE = re.compile(r'<style id="comic-editorial-v1">[\s\S]*?</style>')


class Choice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slideId: str = Field(min_length=1, max_length=200)
    profile: Literal['editorial', 'opening-reply', 'panorama-left', 'panorama-crop', 'whole-subjects']


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    rows: list[Choice] = Field(min_length=1, max_length=50)


@lru_cache(maxsize=1)
def stylesheet():
    return Path(__file__).with_name('comic_editorial.css').read_text(encoding='utf-8')


def compose(document, profile=DEFAULT):
    """Only add/replace an allowlisted body attribute and a known stylesheet."""
    if profile not in PROFILES:
        raise ValueError('Composição desconhecida.')
    if document.startswith('__B64__:'):
        decoded = base64.b64decode(document[8:], validate=True).decode()
        result = compose(decoded, profile)
        return document if result == decoded else '__B64__:' + base64.b64encode(result.encode()).decode('ascii')
    if not _BODY.search(document) or not _READER_STYLE.search(document):
        raise ValueError('Este slide não usa o leitor HQ compatível.')
    document = _BODY.sub(lambda m: _FRAMING.sub('', m[0][:-1]) + f' data-comic-framing="{profile}">', document, count=1)
    snippet = '<style id="comic-editorial-v1">' + stylesheet() + '</style>'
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
    chosen = {choice.slideId: choice.profile for choice in selection.rows}
    if len(chosen) != len(selection.rows):
        raise ValueError('O mesmo slide foi selecionado duas vezes.')
    changes, result = {}, []
    for row in options(course, only=chosen):
        profile = chosen[row['id']]
        if profile not in {option['id'] for option in row['profiles']}:
            raise ValueError(f'O enquadramento não é compatível com o slide {row["slide"]}.')
        index = row['slide'] - 1
        original = course['slides'][index]['elements'][0]['htmlContent']
        after = compose(original, profile)
        if after != original:
            changes[f'course.slides.{index}.elements.0.htmlContent'] = after
        result.append({**row, 'profile': profile, 'html': after, 'changed': after != original})
    if len(result) != len(chosen):
        raise ValueError('A seleção contém um slide removido ou não compatível.')
    return changes, result
