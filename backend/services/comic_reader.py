"""Deterministic, offline comic reader. No provider, asset writes or storage."""
import base64
import copy
import hashlib
import html
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup


def fingerprint(course):
    return hashlib.sha256(json.dumps(course, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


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
            'takeaway': takeaway.get_text(' ', strip=True) if takeaway else ''}


def _chunks(text, limit=85):
    words = text.split()
    return [' '.join(words[i:i+limit]) for i in range(0, len(words), limit)]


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
                # Captions/prose still appear in their complete reading stages.
                panels[-1]['dialogues'].extend(panel['dialogues'])
                panels[-1]['scene'] += ' · '+panel['scene']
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
            image = '<img tabindex="0" role="button" aria-label="Ampliar cena inteira" src="'+esc(src)+'" alt="'+esc(panel['scene'])+'">' if safe else '<p>'+esc(panel['scene'])+'</p>'
            anchor = panel.get('balloonAnchor') or 'bottom'
            if anchor not in ('top','bottom'): anchor='top'
            art.append('<article class="scene" data-balloon-anchor="'+anchor+'"><div class="dialogues">'+lines+'</div><div class="art">'+image+'</div></article>')
        sections.append('<section class="screen story" data-stage="História"><div class="comic '+layout+' count-'+str(len(art))+'">'+''.join(art)+'</div></section>')
    for lesson in lessons:
        # Retain captions and prose without repeating the illustrations when
        # advancing to explanatory screens. No generated summary replaces it.
        paragraphs = [lesson.get('takeaway', ''), lesson.get('explanation', '')]
        paragraphs += [p.get('caption', '') for p in lesson['panels']]
        for chunk in _chunks('\n\n'.join(p for p in paragraphs if p)):
            sections.append('<section class="screen reading" data-stage="Entenda"><h2>'+esc(lesson['title'])+'</h2><p>'+esc(chunk)+'</p></section>')
    questions = []
    for index, lesson in enumerate(lessons):
        question = lesson['question']
        questions.append(question)
        choices = ''.join('<label><input type="radio" name="q'+str(index)+'" value="'+str(i)+'"><span>'+esc(c['text'])+'</span></label>' for i,c in enumerate(question['choices']))
        ident = '' if index == 0 else '-'+str(index)
        sections.append('<section class="screen practice" data-stage="Pratique" data-question="'+str(index)+'"><fieldset><legend>'+esc(question['prompt'])+'</legend>'+choices+'</fieldset><div class="actions"><button id="check'+ident+'" type="button" disabled class="check">Conferir</button><button id="reset'+ident+'" type="button" class="reset">Tentar novamente</button></div><div id="feedback'+ident+'" role="status" aria-live="polite" hidden class="feedback"></div></section>')
    data = json.dumps(questions, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    css = Path(__file__).with_name('comic_reader.css').read_text(encoding='utf-8')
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
