"""Text-only edits to existing HQ readers. Never rebuild stories or activities."""
import base64
import copy
import hashlib
import html
import re

from bs4 import BeautifulSoup, NavigableString
from pydantic import BaseModel, ConfigDict, Field

SCREEN = re.compile(r'<section(?: hidden)? class="screen reading" data-stage="Entenda">.*?</section>', re.S)


class Row(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slideId: str = Field(min_length=1, max_length=128)
    elementId: str = Field(min_length=1, max_length=128)
    originalDigest: str = Field(pattern=r'^[a-f0-9]{64}$')
    reading: str = Field(min_length=1, max_length=28000)


class ReadingRevision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    projectId: str = Field(min_length=1, max_length=128)
    rows: list[Row] = Field(min_length=1, max_length=100)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def reading_span(document):
    if 'data-comic-reader="v4"' not in document:
        raise ValueError('O elemento não usa o leitor de HQ compatível.')
    matches = list(SCREEN.finditer(document))
    if not matches:
        raise ValueError('O slide não contém telas Entenda compatíveis.')
    start, end = matches[0].start(), matches[-1].end()
    if document[start:end] != ''.join(m.group(0) for m in matches):
        raise ValueError('As telas Entenda não estão em sequência.')
    return start, end


def validated_reading(markup):
    if not SCREEN.fullmatch(markup) and ''.join(SCREEN.findall(markup)) != markup:
        raise ValueError('A revisão deve conter somente telas Entenda.')
    soup = BeautifulSoup(markup, 'html.parser')
    titles, clean = [], []

    def render(node):
        if isinstance(node, NavigableString):
            return html.escape(str(node), quote=False)
        style = ' class="reading-insight"' if node.attrs else ''
        return '<'+node.name+style+'>'+''.join(render(child) for child in node.children)+'</'+node.name+'>'

    for screen in soup.children:
        if (screen.name != 'section'
                or screen.attrs != {'hidden':'','class':['screen','reading'],'data-stage':'Entenda'}):
            raise ValueError('Formato de tela Entenda inválido.')
        children = list(screen.children)
        if len(children) < 2 or children[0].name != 'h2':
            raise ValueError('Cada tela precisa de título e explicação.')
        for node in screen.find_all(True):
            if node.name not in ('h2','h3','p','ul','ol','li','strong'):
                raise ValueError('A revisão não pode incluir código, links ou elementos de mídia.')
            if node.attrs and not (node.name == 'p' and node.attrs == {'class':['reading-insight']}):
                raise ValueError('A revisão aceita somente textos e títulos.')
        if any(isinstance(node, NavigableString) for node in children):
            raise ValueError('O texto da revisão deve ficar dentro dos parágrafos.')
        title = children[0].get_text(' ', strip=True)
        if not title or re.search(r'(?:…|\.{3})\s*$', title):
            raise ValueError('A explicação deve usar um título completo.')
        titles.append(title)
        clean.append('<section hidden class="screen reading" data-stage="Entenda">'
                     + ''.join(render(node) for node in children) + '</section>')
    if not titles:
        raise ValueError('Nenhuma explicação foi incluída na revisão.')
    return ''.join(clean), titles


def revise(course, project_id, revision):
    """Build a complete proposal or fail without modifying any slide."""
    if revision.projectId != project_id:
        raise ValueError('Este arquivo de revisão pertence a outro curso.')
    if sum(len(r.reading) for r in revision.rows) > 450000:
        raise ValueError('O arquivo de revisão é grande demais.')
    updated = copy.deepcopy(course)
    slide_lookup = {slide['id']: (number, slide) for number, slide in enumerate(updated['slides'], 1)}
    seen, report = set(), []
    for row in revision.rows:
        key = row.slideId, row.elementId
        if key in seen or row.slideId not in slide_lookup:
            raise ValueError('Há um slide ausente ou repetido na revisão.')
        seen.add(key)
        number, slide = slide_lookup[row.slideId]
        elements = [element for element in slide.get('elements', []) if element.get('id') == row.elementId]
        if len(elements) != 1 or elements[0].get('type') != 'html':
            raise ValueError(f'O slide {number} não tem o elemento de HQ esperado.')
        element = elements[0]
        raw = element.get('htmlContent') or ''
        encoded = raw.startswith('__B64__:')
        if encoded:
            raw = base64.b64decode(raw[8:], validate=True).decode('utf-8')
        start, end = reading_span(raw)
        current = raw[start:end]
        replacement, titles = validated_reading(row.reading)
        changed = current != replacement
        if changed:
            if digest(current) != row.originalDigest:
                raise ValueError(f'A explicação do slide {number} mudou após a revisão. Nada foi aplicado.')
            document = raw[:start] + replacement + raw[end:]
            element['htmlContent'] = '__B64__:' + base64.b64encode(document.encode()).decode() if encoded else document
        report.append({'slide':number,'titles':titles,'changed':changed})
    return updated, report
