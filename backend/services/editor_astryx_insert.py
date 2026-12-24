"""Deterministic Astryx slide authoring from plain text, never from user HTML."""
import hashlib
import html
import json
import math
from typing import Annotated, Literal
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from models import Slide
from services.astryx_agent import TEMPLATE, build_elements
from services.astryx_appearance import normalize
from services.slide_layouts import render_layout_preview, transform


class AstryxMilestone(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=360)


Point = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class AstryxInsertRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    template: Literal['cover', 'explanation', 'steps', 'comparison', 'timeline', 'case', 'checklist', 'summary'] = 'explanation'
    title: str = Field(min_length=1, max_length=160)
    topic: str = Field(default='', max_length=80)
    body: str = Field(default='', max_length=3600)
    leftTitle: str = Field(default='', max_length=100)
    leftText: str = Field(default='', max_length=900)
    rightTitle: str = Field(default='', max_length=100)
    rightText: str = Field(default='', max_length=900)
    stepOne: str = Field(default='', max_length=400)
    stepTwo: str = Field(default='', max_length=400)
    stepThree: str = Field(default='', max_length=400)
    milestones: list[AstryxMilestone] = Field(default_factory=list, max_length=6)
    caseSituation: str = Field(default='', max_length=420)
    caseAction: str = Field(default='', max_length=420)
    caseLearning: str = Field(default='', max_length=420)
    points: list[Point] = Field(default_factory=list, max_length=8)
    keyMessage: str = Field(default='', max_length=320)
    theme: Literal['course', 'light', 'dark', 'midnight'] = 'course'
    requestId: UUID
    fingerprint: str = Field(default='', max_length=64)
    confirm: bool = Field(default=False, strict=True)

    @model_validator(mode='after')
    def require_model_content(self):
        if self.template in ('cover', 'explanation') and not self.body:
            raise ValueError('Preencha a apresentação ou a explicação do slide.')
        if self.template == 'steps' and not all((self.stepOne, self.stepTwo, self.stepThree)):
            raise ValueError('Preencha os três passos.')
        if self.template == 'comparison' and not all((self.leftTitle, self.leftText, self.rightTitle, self.rightText)):
            raise ValueError('Preencha o título e a explicação de cada cartão.')
        if self.template == 'timeline' and len(self.milestones) < 2:
            raise ValueError('Preencha pelo menos dois marcos na linha do tempo.')
        if self.template == 'case' and not all((self.caseSituation, self.caseAction, self.caseLearning)):
            raise ValueError('Preencha a situação, a ação e o aprendizado do caso.')
        if self.template == 'checklist' and len(self.points) < 2:
            raise ValueError('Preencha de dois a oito itens no checklist.')
        if self.template == 'summary' and not 2 <= len(self.points) <= 5:
            raise ValueError('Preencha de dois a cinco pontos-chave no resumo.')
        return self


def _signature(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _course(project):
    course = project.get('course')
    if not isinstance(course, dict) or not isinstance(course.get('slides', []), list):
        raise HTTPException(422, 'O curso não está pronto para receber slides. Abra uma versão válida no Editor.')
    return course


def _content_signature(data):
    value = data.model_dump(mode='json', exclude={'fingerprint', 'confirm'})
    # Preserve the approval and idempotency receipts of the four original models.
    for field in ('milestones', 'caseSituation', 'caseAction', 'caseLearning', 'points', 'keyMessage'):
        if not value[field]:
            del value[field]
    return _signature(value)


def _source_signature(project, data):
    # Bind preview to position, dimensions, current theme and saved course revision.
    course = _course(project)
    slides = course.get('slides', [])
    return _signature(['astryx-insert-v1', project['id'], project.get('companyId'), project.get('updatedAt'),
                       _content_signature(data), [(s.get('id'), s.get('order')) for s in slides],
                       _dimensions(course), (course.get('metadata') or {}).get('astryxAppearance')])


def _slide_id(project, data):
    return str(uuid5(NAMESPACE_URL, f"scormify:astryx:insert:{project['id']}:{data.requestId}"))


def _dimensions(course):
    first = (course.get('slides') or [{}])[0]
    def dimension(value, fallback):
        try:
            number = float(value)
            if math.isfinite(number) and 240 <= number <= 8192:
                return round(number)
        except (TypeError, ValueError, OverflowError):
            pass
        return fallback
    return dimension(first.get('width') or course.get('width'), 1920), dimension(first.get('height') or course.get('height'), 820)


_NEW_TEMPLATE_CSS = {
    'timeline': '''
  S .ax-copy>ol{border-inline-start:2px solid var(--ax-border);padding-inline-start:clamp(20px,3vw,44px);margin-inline-start:.5em}
  S .ax-copy>ol>li{padding:clamp(10px,1.35vw,22px);margin:0 0 .62em;background:var(--ax-surface);border:1px solid var(--ax-border);border-radius:.55em}
  S .ax-copy>ol>li::marker{color:var(--ax-accent);font-weight:750}
  S .ax-copy>ol>li>strong{display:block;font-size:.85em;letter-spacing:.035em;color:var(--ax-accent)}
  S .ax-copy>ol>li>p{margin:.18em 0 0}
''',
    'case': '''
  S .ax-copy{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(10px,1.6vw,24px)}
  S .ax-copy>div{padding:clamp(12px,1.75vw,26px);background:var(--ax-surface);border:1px solid var(--ax-border);border-radius:.65em}
  S .ax-copy>div:first-child{grid-column:1/-1;border-inline-start:.3em solid var(--ax-accent)}
  S .ax-copy>div>h3{margin:0 0 .4em;font-size:1.12em}
  S .ax-copy>div>p{margin:0}
  @media(max-width:740px){S .ax-copy{grid-template-columns:minmax(0,1fr)}}
''',
    'checklist': '''
  S .ax-copy>ul{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(9px,1.3vw,20px);padding:0;margin:0;list-style-position:inside}
  S .ax-copy>ul>li{padding:.65em .8em;margin:0;border:1px solid var(--ax-border);border-radius:.55em;background:var(--ax-surface)}
  S .ax-copy>ul>li::marker{content:"✓  ";color:var(--ax-accent);font-weight:750}
  @media(max-width:740px){S .ax-copy>ul{grid-template-columns:minmax(0,1fr)}}
''',
    'summary': '''
  S .ax-copy>blockquote{margin:0 0 .7em;padding:.6em .8em;background:var(--ax-surface);color:var(--ax-ink);font-weight:650;border-radius:.35em}
  S .ax-copy>ol{padding-inline-start:clamp(22px,3vw,42px);margin:.3em 0 0}
  S .ax-copy>ol>li{margin:0;padding:.5em .3em;border-block-end:1px solid var(--ax-border)}
  S .ax-copy>ol>li::marker{color:var(--ax-accent);font-weight:750}
''',
}


def _style_new_template(document, template):
    # The selector and declarations are fixed and local to this generated slide.
    raw = _NEW_TEMPLATE_CSS.get(template)
    if raw is None:
        return document
    selector = f'.ax-agent .ax-page[data-astryx-insert-template="{template}"]'
    css = raw.replace('S .ax-copy', selector + ' .ax-copy')
    css += selector + ' .ax-reading{overflow-wrap:anywhere}'
    return (document.replace('data-astryx-lesson="1"', f'data-astryx-lesson="1" data-astryx-insert-template="{template}"', 1)
            .replace('</head>', f'<style id="astryx-insert-model-v1">{css}</style></head>', 1))


def build_slide(project, data):
    course = _course(project)
    slides = course.get('slides', [])
    width, height = _dimensions(course)
    inherited = (course.get('metadata') or {}).get('astryxAppearance') or {}
    try:
        appearance = normalize(inherited)
    except ValueError:
        appearance = normalize()  # an older or malformed legacy theme stays untouched
    if data.theme != 'course':
        appearance['theme'] = data.theme

    escape = html.escape
    text = ''.join(f'<p>{escape(line.strip())}</p>' for line in data.body.splitlines() if line.strip())
    if data.template == 'steps':
        text += '<ol>' + ''.join(f'<li>{escape(value)}</li>' for value in (data.stepOne, data.stepTwo, data.stepThree)) + '</ol>'
    if data.template == 'comparison':
        text = ''.join(f'<blockquote><strong>{escape(title)}</strong><p>{escape(body)}</p></blockquote>'
                        for title, body in ((data.leftTitle, data.leftText), (data.rightTitle, data.rightText)))
    if data.template == 'timeline':
        text = '<ol>' + ''.join(f'<li><strong>{escape(m.label)}</strong><p>{escape(m.text)}</p></li>'
                              for m in data.milestones) + '</ol>'
    if data.template == 'case':
        text = ''.join(f'<div><h3>{label}</h3><p>{escape(value)}</p></div>' for label, value in (
            ('Situação', data.caseSituation), ('Como agir', data.caseAction), ('O que aprender', data.caseLearning)))
    if data.template in ('checklist', 'summary'):
        tag = 'ul' if data.template == 'checklist' else 'ol'
        intro = f'<blockquote>{escape(data.keyMessage)}</blockquote>' if data.template == 'summary' and data.keyMessage else ''
        text = intro + f'<{tag}>' + ''.join(f'<li>{escape(value)}</li>' for value in data.points) + f'</{tag}>'
    source = {'title': data.title, 'type': 'content', 'elements': [{'type': 'text', 'content': text}]}
    cover = data.template == 'cover'
    elements = build_elements(source, {**TEMPLATE['palette'], 'astryxAppearance': appearance}, module=data.topic,
                              course_title=data.title if cover else None)
    if not elements:
        raise HTTPException(422, 'Não foi possível montar este modelo. Revise os textos.')
    elements[0].update(id=f'{_slide_id(project, data)}-astryx', width=width, height=height)
    elements[0]['htmlContent'] = _style_new_template(elements[0]['htmlContent'], data.template)
    order = max([len(slides) - 1, *(s.get('order') for s in slides if type(s.get('order')) is int)]) + 1
    slide = Slide(id=_slide_id(project, data), title=data.title, order=order, width=width, height=height,
                  contentType='title' if cover else 'content', elements=elements).model_dump()
    layout = {'cover': 'astryx-editorial', 'steps': 'astryx-diagram', 'comparison': 'astryx-comparison'}.get(data.template)
    if layout:
        slide, ok, _ = transform(slide, layout)
        if not ok:
            raise HTTPException(422, 'O texto não corresponde à estrutura do modelo. Revise os campos.')
    return slide


def preview(project, data, origin):
    new = build_slide(project, data)
    return {'title': new['title'], 'position': len(_course(project).get('slides', [])) + 1,
            'fingerprint': _source_signature(project, data),
            'html': render_layout_preview(new, 'Prévia do slide Astryx', origin)}


def _existing(project, data):
    for i, slide in enumerate(_course(project).get('slides', [])):
        if slide.get('id') == _slide_id(project, data):
            if slide.get('astryxInsertReceipt') != _signature([data.fingerprint, _content_signature(data)]):
                raise HTTPException(409, 'Esta confirmação já foi usada. Abra uma nova prévia para inserir outro slide.')
            return {'slide': slide, 'position': i + 1, 'alreadyInserted': True, 'updatedAt': project.get('updatedAt')}
    return None


async def insert(database, project, data, stamp, load_again):
    if not data.confirm or not data.fingerprint:
        raise HTTPException(409, 'Prepare a prévia e confirme a inserção.')
    if saved := _existing(project, data):
        return saved
    if data.fingerprint != _source_signature(project, data):
        raise HTTPException(409, 'O curso ou a proposta mudou. Prepare uma nova prévia.')
    import asyncio
    new = await asyncio.to_thread(build_slide, project, data)
    new['astryxInsertReceipt'] = _signature([data.fingerprint, _content_signature(data)])
    slides = _course(project).get('slides', [])
    count = len(slides)
    guard = {'id': project['id'], 'companyId': project.get('companyId'), 'updatedAt': project.get('updatedAt'),
             'course.slides.id': {'$ne': new['id']}, f'course.slides.{count}': {'$exists': False}}
    if count:
        guard[f'course.slides.{count - 1}.id'] = slides[-1].get('id')
    # Append, never replace the course, rewrite slide numbers, or touch assets.
    result = await database.projects.update_one(guard, {'$push': {'course.slides': new}, '$set': {'updatedAt': stamp}})
    if not result.matched_count:
        if saved := _existing(await load_again(), data):
            return saved
        raise HTTPException(409, 'O curso mudou durante a confirmação. Nenhum slide foi inserido; prepare uma nova prévia.')
    return {'slide': new, 'position': count + 1, 'alreadyInserted': False, 'updatedAt': stamp}
