"""Deterministic, offline comic reader. No provider, asset writes or storage."""
import base64
import copy
import hashlib
import html
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup, Comment, NavigableString
from services.course_display_layout import TWO_PANEL_RULE


def fingerprint(course):
    return hashlib.sha256(json.dumps(course, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def explanation_blocks(markup):
    """Read authored prose as text, retaining headings, paragraphs and lists."""
    from services.teaching_copy import clean_image_instructions

    root = BeautifulSoup(clean_image_instructions(markup), 'html.parser')
    for node in reversed(root.select('summary,script,style,template,noscript,pre,code,button,fieldset,[hidden]')):
        node.decompose()
    for br in root.select('br'):
        br.replace_with('\n')
    blocks = []

    def add(kind, value):
        for line in value.splitlines():
            text = re.sub(r'\s+([.,;:!?…])', r'\1', ' '.join(line.split()))
            if text:
                blocks.append((kind, text))

    def walk(node, list_kind=None):
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            add('p', str(node))
        elif node.name in ('ul', 'ol'):
            for child in node.children:
                walk(child, node.name)
        elif node.name == 'li':
            add(list_kind or 'ul', node.get_text(' ', strip=False))
        elif re.fullmatch(r'h[1-6]', node.name or ''):
            add('heading', node.get_text(' ', strip=False))
        elif node.name in ('p', 'blockquote'):
            add('p', node.get_text(' ', strip=False))
        else:
            inline = []
            for child in node.children:
                if isinstance(child, Comment):
                    continue
                if isinstance(child, NavigableString):
                    inline.append(str(child))
                elif child.name in ('span', 'strong', 'em', 'b', 'i', 'a', 'mark', 'small'):
                    inline.append(child.get_text(' ', strip=False))
                else:
                    add('p', ''.join(inline))
                    inline.clear()
                    walk(child)
            add('p', ''.join(inline))

    walk(root)
    return blocks


def extract(document, title=''):
    if document.startswith('__B64__:'):
        document = base64.b64decode(document[8:], validate=True).decode('utf-8')
    if not re.search(r'data-comic-course=["\']v[13]["\']', document):
        raise ValueError('Bloco não é uma HQ compatível.')
    if 'data-comic-reader=' in document:
        raise ValueError('Este bloco já usa o leitor novo.')
    soup = BeautifulSoup(document, 'html.parser')
    match = re.search(r'const spec\s*=\s*', document)
    if not match:
        raise ValueError('Pergunta original não identificada; bloco preservado.')
    question, _ = json.JSONDecoder().raw_decode(document[match.end():])
    if (not isinstance(question, dict) or not isinstance(question.get('choices'), list)
            or type(question.get('correct')) is not int
            or not 0 <= question['correct'] < len(question['choices'])):
        raise ValueError('Pergunta original incompatível; bloco preservado.')
    panels = []
    for node in soup.select('.panels > article'):
        image = node.select_one('img')
        caption = node.select_one('.comic-caption')
        if not caption:
            caption = next((p for p in node.find_all('p', recursive=False) if 'bubble' not in p.get('class', [])), None)
        panels.append({'src': image.get('src', '') if image else '',
                       'scene': image.get('alt', '') if image else node.get_text(' ', strip=True),
                       'caption': caption.get_text(' ', strip=True) if caption else '',
                       'dialogues': [{'speaker': b.select_one('strong').get_text(' ', strip=True),
                                      'text': b.select_one('span').get_text(' ', strip=True)}
                                     for b in node.select('.bubble') if b.select_one('strong') and b.select_one('span')]})
    if not 2 <= len(panels) <= 3:
        raise ValueError('Quantidade de cenas incompatível; bloco preservado.')
    explanation = soup.select_one('details')
    if explanation:
        explanation = copy.copy(explanation)
        for remove in explanation.select('summary,script,style,button,fieldset'):
            remove.decompose()
    takeaway = soup.select_one('.lesson')
    return {'title': title or (soup.h1.get_text(' ', strip=True) if soup.h1 else 'História'),
            'panels': panels, 'question': question,
            'explanation': explanation.get_text(' ', strip=True) if explanation else '',
            'explanationBlocks': explanation_blocks(str(explanation)) if explanation else [],
            'takeaway': takeaway.get_text(' ', strip=True) if takeaway else ''}


def _sentences(text):
    # Prefer a larger reading card when no sentence boundary is known.
    pieces = re.split(r'(?<=[.!?…])\s+(?=[A-ZÀ-Ü“"])', text)
    result = []
    for part in pieces:
        if result and re.search(r'(?:\b(?:ex|sr|sra|dr|dra|prof|etc)|\b[A-Z])\.$', result[-1], re.I):
            result[-1] += ' ' + part
        else:
            result.append(part)
    return result


def _reading_sections(lesson, limit=105):
    esc = lambda value: html.escape(str(value), quote=True)
    def complete_title(text):
        # A title truncated upstream is not made whole by removing its ellipsis.
        return 'Entenda o conceito' if not text.strip() or re.search(r'(?:…|\.{3})\s*$', text) else text

    blocks = lesson.get('explanationBlocks') or [('p', lesson.get('explanation', ''))]
    terms = lambda value: ' '.join(re.findall(r'\w+', value.casefold()))
    takeaway = lesson.get('takeaway', '').strip()
    if terms(takeaway) in {terms(s) for _, text in blocks for s in _sentences(text)}:
        takeaway = ''
    pages, page, words = [], [], 0

    def flush():
        nonlocal words
        if page:
            pages.append(page.copy())
            page.clear()
        words = 0

    for kind, text in [*blocks, ('takeaway', takeaway)]:
        if not text.strip():
            continue
        pieces = _sentences(text) if kind == 'p' and len(text.split()) > limit else [text]
        for index, part in enumerate(pieces):
            size = len(part.split())
            if words + size > limit and page and page[-1][0] != 'heading':
                flush()
            if index and page and page[-1][0] == 'p':
                page[-1] = ('p', page[-1][1] + ' ' + part)
            else:
                page.append((kind, part))
            words += size
    flush()
    active_title = complete_title(lesson['title'])
    for page in pages:
        if page[0][0] == 'heading' and len(page) > 1:
            _, heading = page.pop(0)
            active_title = complete_title(heading)
        title = active_title
        body, list_kind = [], None
        for kind, text in page:
            if list_kind and kind != list_kind:
                body.append('</'+list_kind+'>')
                list_kind = None
            if kind in ('ul', 'ol'):
                if not list_kind:
                    list_kind = kind
                    body.append('<'+kind+'>')
                body.append('<li>'+esc(text)+'</li>')
            elif kind == 'heading':
                if terms(text) != terms(active_title):
                    body.append('<h3>'+esc(text)+'</h3>')
                active_title = complete_title(text)
            elif kind == 'takeaway':
                body.append('<p class="reading-insight"><strong>Ideia-chave:</strong> '+esc(text)+'</p>')
            else:
                body.append('<p>'+esc(text)+'</p>')
        if list_kind:
            body.append('</'+list_kind+'>')
        yield '<section class="screen reading" data-stage="Entenda"><h2>'+esc(title)+'</h2>'+''.join(body)+'</section>'


def render(lessons, layout='classic'):
    """All source dialogue/captions/prose and questions survive, escaped as text."""
    if layout not in ('classic', 'lateral', 'banner'):
        raise ValueError('Composição inválida.')
    esc = lambda text: html.escape(str(text), quote=True)
    sections = []
    panels = []
    for lesson in lessons:
        for source_panel in lesson['panels']:
            panel = copy.deepcopy(source_panel)
            if panels and panel['src'] and panels[-1]['src'] == panel['src']:
                # Reused artwork is shown once, with every original utterance.
                # Keep captions associated with the scene, not the prose.
                panels[-1]['dialogues'].extend(panel['dialogues'])
                panels[-1]['scene'] += ' · '+panel['scene']
                panels[-1]['caption'] = ' · '.join(dict.fromkeys(
                    part for part in (panels[-1].get('caption'), panel.get('caption')) if part))
            else:
                panels.append(panel)
    for start in range(0, len(panels), 4):
        art = []
        for panel in panels[start:start+4]:
            # Editable HTML balloons overlay the art, not a separate caption
            # strip. The lower anchor avoids the usual upper-face area.
            lines = ''.join('<p class="bubble"><small>'+esc(d['speaker'])+'</small>'+esc(d['text'])+'</p>' for d in panel['dialogues'])
            src = panel['src']
            safe = bool(re.match(r'^(?:https?://|/api/|assets/|data:image/(?:png|jpeg|jpg|webp);base64,)', src, re.I))
            caption = panel.get('caption', '').strip()
            label = 'Ampliar cena inteira' + (': '+caption if caption else '')
            image = '<img tabindex="0" role="button" aria-label="'+esc(label)+'" src="'+esc(src)+'" alt="'+esc(panel['scene'])+'">' if safe else '<p>'+esc(panel['scene'])+'</p>'
            anchor = panel.get('balloonAnchor') or 'bottom'
            if anchor not in ('top','bottom'): anchor='top'
            art.append('<article class="scene" data-balloon-anchor="'+anchor+'"><div class="dialogues">'+lines+'</div><div class="art">'+image+'</div></article>')
        sections.append('<section class="screen story" data-stage="História"><div class="comic '+layout+' count-'+str(len(art))+'">'+''.join(art)+'</div></section>')
    for lesson in lessons:
        sections.extend(_reading_sections(lesson))
    questions = []
    for index, lesson in enumerate(lessons):
        question = lesson['question']
        questions.append(question)
        choices = ''.join('<label><input type="radio" name="q'+str(index)+'" value="'+str(i)+'"><span>'+esc(c['text'])+'</span></label>' for i,c in enumerate(question['choices']))
        ident = '' if index == 0 else '-'+str(index)
        sections.append('<section class="screen practice" data-stage="Pratique" data-question="'+str(index)+'"><fieldset><legend>'+esc(question['prompt'])+'</legend>'+choices+'</fieldset><div class="actions"><button id="check'+ident+'" type="button" disabled class="check">Conferir</button><button id="reset'+ident+'" type="button" class="reset">Tentar novamente</button></div><div id="feedback'+ident+'" role="status" aria-live="polite" hidden class="feedback"></div></section>')
    data = json.dumps(questions, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    css = Path(__file__).with_name('comic_reader.css').read_text(encoding='utf-8') + '\n' + TWO_PANEL_RULE
    script = Path(__file__).with_name('comic_reader.js').read_text(encoding='utf-8')
    sections = [section if i == 0 else section.replace('<section ', '<section hidden ',1) for i,section in enumerate(sections)]
    return ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(lessons[0]['title'])+'</title><style id="comic-reader-v4">'+css+'</style></head>'
            '<body data-comic-course="v3" data-comic-reader="v4" data-comic-image-profile="light-v1"><header><strong>Uma história, uma ideia, uma decisão</strong><span id="stage"></span></header><main id="reading">'+''.join(sections)+'</main>'
            '<footer><button type="button" id="previous">← Voltar</button><span id="position" aria-live="polite"></span><button type="button" id="next">Continuar leitura →</button></footer><dialog id="art-dialog" aria-label="Cena completa"><div class="full-art"></div><button id="close-art" type="button">Voltar à história</button></dialog><script>const questions='+data+';'+script+'</script></body></html>')


def plan(course):
    """Only plain, consecutive HQ elements can be regrouped. Other resources exact."""
    original = course.get('slides') or []
    result, rows, pending = [], [], []
    serial = 0
    ids = {s.get('id') for s in original}
    # Any native navigation/reference to a slide ID prevents regrouping. The
    # single-source reader remains available without breaking those references.
    def links(value):
        if isinstance(value, dict):
            for key,item in value.items():
                if key in ('htmlContent','title','notes','narrationScript','librasScript'): continue
                if re.search(r'target|path|next|prev|slide.*id',key,re.I):
                    yield json.dumps(item,ensure_ascii=False)
                else: yield from links(item)
        elif isinstance(value,list):
            for item in value: yield from links(item)
    references = ' '.join(links(course))
    can_group = not any(i and json.dumps(i,ensure_ascii=False) in references for i in ids)

    def flush():
        nonlocal serial
        if not pending: return
        serial += 1
        first = copy.deepcopy(pending[0][1])
        records = [x[2] for x in pending]
        first['elements'][0]['htmlContent'] = render(records, ('classic','lateral','banner')[(serial-1)%3])
        first['elements'][0]['comicCourseVersion'] = 4
        # Only converted HQ pages receive the approved widescreen canvas.
        # Protected activities and their existing geometry remain exact.
        first.update(width=1920,height=1080)
        first['elements'][0].update(x=0,y=0,width=1920,height=1080,htmlDisplayMode='page')
        first['comicReaderSources'] = [{'id':s['id'], 'title':s.get('title',''), 'originalSlide':n} for n,s,_ in pending]
        for key in ('notes','narrationScript','librasScript'):
            values = [s.get(key,'') for _,s,_ in pending if s.get(key)]
            if values: first[key] = '\n\n'.join(values)
        result.append(first)
        rows.append({'slide':len(result), 'title':first.get('title',''), 'sources':[n for n,_,_ in pending], 'html':first['elements'][0]['htmlContent']})
        pending.clear()

    for number, slide in enumerate(original, 1):
        elements = slide.get('elements') or []
        compatible = len(elements) == 1 and elements[0].get('type') == 'html'
        # Native sound, entrance/exit actions, guided paths and arbitrary slide
        # behavior are protected instead of being reinterpreted or discarded.
        behavior = any(value for key,value in slide.items() if re.search(r'audio|animation|interaction|action|video|annotations',key,re.I))
        behavior = behavior or any(value for key,value in (elements[0] if elements else {}).items() if re.search(r'animation|interaction|action',key,re.I))
        lesson = None
        if compatible and not behavior:
            try: lesson = extract(elements[0].get('htmlContent') or '', slide.get('title',''))
            except (ValueError, KeyError, TypeError): pass
        if not lesson:
            flush(); result.append(copy.deepcopy(slide)); continue
        if pending and any(pending[0][1].get(key) != slide.get(key) for key in ('moduleId','moduleTitle','moduleName','sectionId','chapterId','transition')):
            flush()
        pending.append((number, slide, lesson))
        if len(pending) >= (2 if can_group else 1): flush()
    flush()
    updated = copy.deepcopy(course)
    updated['slides'] = result
    return updated, rows
