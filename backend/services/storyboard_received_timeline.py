"""Recover supported complete steps from a previously received HQ timeline."""
import html
import re

from services.comic_course import enabled
from services.storyboard_batches import decode_batch
from services.teaching_copy import lesson_html, visible_teaching_text

_STAGE = re.compile(r'(?<!\w)Etapa\s+(\d+)\s*:\s*', re.IGNORECASE)
_DECISION_STAGES = (
    ('🔍', 'Identificação do problema'),
    ('⚙', 'Geração de alternativas'),
    ('📊', 'Avaliação de alternativas'),
    ('✔', 'Tomada da decisão'),
    ('🚀', 'Implementação da decisão'),
)
_DECISION_MARKER = re.compile('[🔍⚙📊✔🚀][\ufe0e\ufe0f]?')


def _decision_timeline(plain, title):
    """Known icon-and-heading layout: both headings and explanations come from the reply."""
    if title != 'Tomada de Decisão: Procedimentos':
        return None
    marks = list(_DECISION_MARKER.finditer(plain))
    if ([m[0][0] for m in marks] != [icon for icon, _ in _DECISION_STAGES]
            or plain[:marks[0].start()].strip() not in {'', title}):
        return None
    steps = []
    for i, mark in enumerate(marks):
        end = marks[i+1].start() if i+1 < len(marks) else len(plain)
        step = plain[mark.start():end].strip()
        heading = re.match(re.escape(mark[0]) + r'\s*' + re.escape(_DECISION_STAGES[i][1]) + r'(?:\s*[:\-–])?(?=\s)', step, re.I)
        if not heading:
            return None
        text = step[heading.end():].strip()
        if (not 6 <= len(text.split()) <= 100 or text[-1:] not in '.!?'
                or re.search(r'\[IMG:|lorem ipsum|\.\.\.|…|[<>\U0001f300-\U0001faff\u2600-\u27bf]', text, re.I)):
            return None
        steps.append({'label': heading[0], 'text': text})
    if len({step['text'].casefold() for step in steps}) != 5:
        return None
    return steps


def inspect_timeline(response, source, config):
    if (not enabled(config) or source.get('type') != 'timeline' or not source.get('id')
            or not source.get('title') or not isinstance(response, str) or len(response) > 200000):
        raise ValueError('A recuperação exige uma única linha do tempo de HQ identificada.')
    slide = decode_batch(response, [source])['slides'][0]
    if any(slide.get(k) != source.get(k) for k in ('id', 'type', 'title')):
        raise ValueError('A linha do tempo recebida não corresponde ao ID, tipo e título solicitados.')
    if slide.get('quizQuestions') or slide.get('assessmentActivity') or slide.get('guidedActivity'):
        raise ValueError('Há outra interação no slide; a recuperação não a substitui.')
    if any(not isinstance(e, dict) or e.get('type') not in {'text', 'html'} for e in slide.get('elements') or []):
        raise ValueError('Há outra camada neste slide; nada foi convertido.')
    plain = visible_teaching_text(lesson_html(slide))
    decision = _decision_timeline(plain, source['title'])
    if decision:
        return {'title': source['title'], 'format': 'cinco etapas recebidas com ícones', 'timeline': decision,
                'readOnly': True, 'generated': False, 'applied': False}
    boundaries = list(_STAGE.finditer(plain))
    if ([item[1] for item in boundaries] != ['1', '2', '3']
            or plain[:boundaries[0].start()].strip() not in {'', source['title']}):
        raise ValueError('A resposta não contém exatamente três etapas numeradas, na ordem original.')
    items = []
    for i, marker in enumerate(boundaries):
        end = boundaries[i+1].start() if i+1 < len(boundaries) else len(plain)
        text = plain[marker.end():end].strip()
        if len(text.split()) < 8 or re.search(r'\[IMG:|lorem ipsum|\.\.\.|…', text, re.I):
            raise ValueError('Uma etapa está incompleta ou contém instrução de produção.')
        items.append({'label': f'Etapa {i+1}', 'text': text})
    if len({item['text'].casefold() for item in items}) != 3:
        raise ValueError('As três etapas precisam ser distintas.')
    return {'title': source['title'], 'format': 'três etapas numeradas', 'timeline': items,
            'readOnly': True, 'generated': False, 'applied': False}


def render_timeline(title, items):
    """Fixed navigation, plain escaped teaching text, no provider executable content."""
    selected = ' aria-current="step"'
    buttons = '\n'.join(
        f'<button type="button" data-step="{i}" aria-controls="step-{i}"'
        f'{selected if not i else ""}>Etapa {i+1}</button>'
        for i in range(len(items))
    )
    panels = ''.join(
        f'<article id="step-{i}"{" hidden" if i else ""}><h2>{html.escape(item["label"])}</h2>'
        f'<p>{html.escape(item["text"])}</p>'
        + (f'<p class="application"><strong>No atendimento:</strong> {html.escape(item["example"])}</p>' if item.get('example') else '')
        + '</article>'
        for i, item in enumerate(items)
    )
    return '''<!doctype html><html lang="pt-BR" data-received-timeline="v1"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:0;background:linear-gradient(135deg,#f5fafb,#dceef0);color:#12323b;font:clamp(18px,2.05vw,34px)/1.5 system-ui,sans-serif}
main{max-width:1600px;margin:auto;padding:clamp(20px,4vw,75px)}h1{line-height:1.15;font-size:clamp(34px,4vw,65px);margin:.25em 0 .65em}
.kicker{font-size:.65em;font-weight:800;color:#006060;letter-spacing:.13em;text-transform:uppercase}
nav,footer{display:flex;gap:.6em;align-items:center;flex-wrap:wrap}button{font:inherit;font-weight:650;color:#134752;background:white;border:1px solid #467d86;border-radius:.6em;padding:.5em .8em;cursor:pointer}
button[aria-current="step"]{background:#0f525b;color:white}button:disabled{opacity:.5;cursor:default}button:focus-visible{outline:3px solid #824712;outline-offset:4px}
article{margin:1.1em 0;background:white;border:1px solid #aac9ce;border-radius:.8em;border-inline-start:6px solid #087569;padding:1em 1.3em;overflow-wrap:anywhere}
article h2{font-size:1.18em;margin:0 0 .4em;color:#0f525b}article p{margin:0;max-width:74ch}
__STAGE_STYLE__output{min-width:6em;text-align:center}
</style></head><body><main><span class="kicker">Sequência de aprendizagem</span>
<h1>__TITLE__</h1>
<nav aria-label="Ir para uma etapa">
__BUTTONS__
</nav>__PANELS__
<footer><button type="button" id="previous" disabled>← Anterior</button>
<output id="progress" aria-live="polite">1 de __COUNT__</output><button type="button" id="next">Próximo →</button></footer>
</main><script>
(()=>{const steps=[...document.querySelectorAll('[data-step]')],previous=document.getElementById('previous'),
next=document.getElementById('next'),progress=document.getElementById('progress');let active=0;
function show(i){if(i<0||i>=steps.length)return;active=i;steps.forEach((button,index)=>{
document.getElementById(button.getAttribute('aria-controls')).hidden=index!==i;
if(index===i)button.setAttribute('aria-current','step');else button.removeAttribute('aria-current');});
previous.disabled=i===0;next.disabled=i===steps.length-1;progress.textContent=(i+1)+' de '+steps.length;}
steps.forEach((button,i)=>button.addEventListener('click',()=>show(i)));
previous.addEventListener('click',()=>show(active-1));next.addEventListener('click',()=>show(active+1));})();
</script></body></html>'''.replace('__STAGE_STYLE__', 'article .application{margin-block-start:.8em;background:#e7f4f1;border-radius:.5em;padding:.6em .75em}\n' if any(
        item.get('example') for item in items) else '', 1).replace('__COUNT__', str(len(items)), 1).replace('__BUTTONS__', buttons, 1).replace(
        '__PANELS__', panels, 1).replace('__TITLE__', html.escape(title), 1)
