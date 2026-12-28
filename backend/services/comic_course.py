"""Opt-in comic lessons. Pure validation/rendering: no provider or course writes."""
import copy
import hashlib
import html
import json
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Character(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    role: str = Field(min_length=1, max_length=160)
    appearance: str = Field(min_length=1, max_length=300)


class Options(BaseModel):
    model_config = ConfigDict(extra='forbid')
    context: str = Field(default='', max_length=1500)
    characters: list[Character] = Field(default_factory=lambda: [
        Character(name='Lucas', role='Pessoa que aprende com o desafio', appearance='Adulto, cabelo castanho curto, camisa azul'),
        Character(name='Dani', role='Colega que participa das decisões', appearance='Adulta, cabelo castanho preso, blusa mostarda')], min_length=2, max_length=6)

    @model_validator(mode='after')
    def unique_names(self):
        if len({p.name.casefold() for p in self.characters}) != len(self.characters):
            raise ValueError('HQ: use nomes distintos para os personagens.')
        return self


class Dialogue(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    speaker: str = Field(min_length=1, max_length=60)
    text: str = Field(min_length=1, max_length=360)
    kind: Literal['speech', 'thought'] = 'speech'


class Panel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    scene: str = Field(min_length=5, max_length=600)
    caption: str = Field(min_length=1, max_length=240)
    dialogues: list[Dialogue] = Field(min_length=1, max_length=3)
    imageCharacters: list[str] | None = Field(default=None, min_length=1, max_length=3)


class Choice(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=240)
    feedback: str = Field(min_length=1, max_length=500)


class Interaction(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    prompt: str = Field(min_length=5, max_length=400)
    choices: list[Choice] = Field(min_length=2, max_length=4)
    correct: int = Field(ge=0, le=3, strict=True)


class Lesson(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    panels: list[Panel] = Field(min_length=2, max_length=3)
    takeaway: str = Field(min_length=10, max_length=700)
    interaction: Interaction


def enabled(config):
    return config.get('visualCourseMode') == 'comic_course'


def options(config):
    value = Options.model_validate(config.get('comicOptions') or {})
    names = [p.name.casefold() for p in value.characters]
    if len(set(names)) != len(names):
        raise ValueError('HQ: use nomes distintos para os personagens.')
    return value


def validate(value, config):
    lesson = Lesson.model_validate(value)
    names = {p.name for p in options(config).characters}
    for panel in lesson.panels:
        if any(d.speaker not in names for d in panel.dialogues):
            raise ValueError('HQ: o nome em cada diálogo deve pertencer ao elenco aprovado.')
        if panel.imageCharacters is not None:
            selected = set(panel.imageCharacters)
            if (len(selected) != len(panel.imageCharacters) or not selected <= names
                    or not {d.speaker for d in panel.dialogues} <= selected):
                raise ValueError('HQ: selecione integrantes distintos do elenco e inclua quem fala no quadro.')
    if lesson.interaction.correct >= len(lesson.interaction.choices):
        raise ValueError('HQ: resposta correta fora das opções.')
    result = lesson.model_dump()
    for panel in result['panels']:
        if panel['imageCharacters'] is None:
            del panel['imageCharacters']
    return result


def _speaker_issues(slide, expected, names):
    if expected.get('type') != 'content' or not expected.get('id') or slide.get('id') != expected['id']:
        return []
    try:
        lesson = Lesson.model_validate(slide.get('comicLesson'))
    except ValueError:
        return []
    # The body of the dialogue and all other fields are read-only evidence.
    return [{'slideId': expected['id'], 'panel': pi, 'line': di, 'originalSpeaker': dialogue.speaker,
             'text': dialogue.text}
            for pi, panel in enumerate(lesson.panels) for di, dialogue in enumerate(panel.dialogues)
            if dialogue.speaker not in names]


def teaching_html(slide, config):
    """Count only validated, learner-visible teaching; never artwork/prompts/answers."""
    from services.teaching_copy import lesson_html, validate_lesson, visible_teaching_text
    raw = lesson_html(slide)
    if not enabled(config) or slide.get('type') != 'content':
        validate_lesson(slide)
        return raw
    spec = validate(slide.get('comicLesson'), config)
    words = lambda text: re.findall(r'\b[\wÀ-ÿ]+\b', visible_teaching_text(text))
    # Dialogues cannot disguise a missing explanation. Require instructional prose
    # in the ordinary copy or in the synthesis, not merely a long visual prompt.
    if max(len(words(raw)), len(words(spec['takeaway']))) < 12:
        raise ValueError('HQ: falta uma explicação conceitual desenvolvida no texto ou na síntese; falas e descrições visuais não substituem o ensino.')
    copy = [spec['takeaway']]
    for panel in spec['panels']:
        copy.append(panel['caption'])
        copy.extend(line['text'] for line in panel['dialogues'])
    return raw + '\n<p>' + html.escape('\n'.join(copy)) + '</p>'


def inspect_saved_response(response, source, config):
    """Private, read-only evidence for an owned HQ batch; no generated HTML executes."""
    from services.storyboard_batches import decode_batch
    from services.teaching_copy import lesson_html, visible_teaching_text
    names = [p.name for p in options(config).characters] if enabled(config) else []
    rows = []
    for item, expected in zip(decode_batch(response, source)['slides'], source):
        slide = dict(item, type=expected.get('type', item.get('type')))
        raw = visible_teaching_text(lesson_html(slide))
        row = {'id':expected.get('id'),'title': str(expected.get('title', ''))[:300], 'type': slide.get('type'),
               'missingComicLesson':slide.get('type')=='content' and slide.get('comicLesson') is None,
               'text': raw[:12000], 'ordinaryWords': len(raw.split())}
        try:
            visible = visible_teaching_text(teaching_html(slide, config))
            row['teachingWords'] = len(visible.split())
            if slide.get('type') == 'content':
                row['comicLesson'] = validate(slide.get('comicLesson'), config)
                if expected.get('sourceRequired') and row['teachingWords'] < 30:
                    raise ValueError('HQ: o conteúdo da fonte ainda precisa de explicação e exemplo desenvolvidos.')
            row['valid'] = True
        except ValueError as exc:
            row.update(valid=False, issue=str(exc)[:1500])
            issues = _speaker_issues(slide, expected, names) if names else []
            if issues:
                row.update(speakerIssues=issues, speakerOptions=names)
        rows.append(row)
    return rows


def candidate_response(saved):
    """Read a confirmed author completion, but never overwrite the received response."""
    original = saved.get('response')
    repair = saved.get('comicRepair') or {}
    if (repair.get('version') == 1 and repair.get('sourceDigest') == digest(original)
            and repair.get('sourceIds') == saved.get('sourceIds') and isinstance(repair.get('response'), str)):
        return repair['response']
    return original


def complete_missing_response(original, source, config, lessons):
    """Author-written missing HQ fields only; all received prose/questions stay exact."""
    from services.storyboard_batches import decode_batch
    from services.teaching_copy import visible_teaching_text
    parsed = decode_batch(original, source)
    missing = {s.get('id') for s,t in zip(parsed['slides'],source)
               if t.get('type')=='content' and s.get('comicLesson') is None}
    if not missing or not isinstance(lessons,dict) or set(lessons)!=missing or None in missing:
        raise ValueError('Complete somente os campos HQ ausentes, por ID; não substitua quadros já recebidos.')
    for slide, expected in zip(parsed['slides'],source):
        if expected.get('type')=='content':
            if slide['id'] in missing:slide['comicLesson']=validate(lessons[slide['id']],config)
            text=teaching_html(dict(slide,type='content'),config)
            if expected.get('sourceRequired') and len(visible_teaching_text(text).split())<30:
                raise ValueError('O conteúdo da fonte ainda precisa de explicação desenvolvida.')
    return json.dumps(parsed,ensure_ascii=False)


def correct_saved_speakers(original, source, config, fixes):
    """Derive a separate response, changing only invalid speaker fields selected by the owner."""
    from services.storyboard_batches import decode_batch
    parsed = decode_batch(original, source, preserve_envelope=True)
    names = {p.name for p in options(config).characters}
    by_id = {slide.get('id'): slide for slide in parsed['slides']}
    issues = {(issue['slideId'], issue['panel'], issue['line']): issue
              for expected in source for issue in _speaker_issues(by_id.get(expected.get('id'), {}), expected, names)}
    if not issues or not isinstance(fixes, list) or len(fixes) != len(issues):
        raise ValueError('Indique um nome do elenco para cada fala inválida e não edite falas válidas.')
    changes = []
    seen = set()
    for fix in fixes:
        if (not isinstance(fix, dict) or set(fix) != {'slideId', 'panel', 'line', 'speaker'}
                or not isinstance(fix['slideId'], str) or type(fix['panel']) is not int or type(fix['line']) is not int
                or not isinstance(fix['speaker'], str) or fix['speaker'] not in names):
            raise ValueError('Selecione somente os nomes exatos do elenco para os endereços da prévia.')
        key = (fix['slideId'], fix['panel'], fix['line'])
        if key in seen or key not in issues:
            raise ValueError('Uma fala foi repetida ou não corresponde ao nome inválido salvo.')
        seen.add(key)
        by_id[key[0]]['comicLesson']['panels'][key[1]]['dialogues'][key[2]]['speaker'] = fix['speaker']
        changes.append({**issues[key], 'speaker': fix['speaker']})
    return json.dumps(parsed, ensure_ascii=False), changes


def instructions(config):
    if not enabled(config):
        return ''
    return '\nCURSO EM QUADRINHOS — contrato adicional prioritário para slides type=content:\n' + json.dumps(options(config).model_dump(), ensure_ascii=False) + '''
Mantenha os IDs, quantidade e tipos da estrutura. Preserve conceitos e ressalvas da fonte.
Apenas slides content recebem comicLesson; quizzes, avaliações, cenários e demais recursos
continuam independentes e não são convertidos. Personagens fictícios recorrentes e continuidade
do desafio, não fatos inventados apresentados como regras reais. A HQ ensina, não apenas conversa.
Além de elements de texto didático e narrationScript completos, inclua comicLesson no JSON:
{"panels":[{"scene":"descrição visual do primeiro quadro","caption":"contexto breve",
"dialogues":[{"speaker":"NOME EXATO DO ELENCO","text":"fala curta","kind":"speech"}]},
{"scene":"continuação visual do segundo quadro","caption":"continuidade breve",
"dialogues":[{"speaker":"NOME EXATO DO ELENCO","text":"resposta que desenvolve a ideia","kind":"speech"}]}],
"takeaway":"Síntese conceitual ensinada, não orientação ao professor",
"interaction":{"prompt":"Decisão aplicada ao conceito ensinado?",
"choices":[{"text":"Alternativa","feedback":"Explicação desta escolha"},
{"text":"Outra alternativa","feedback":"Explicação desta escolha"}],"correct":0}}
Use 2 ou 3 quadros e 1 a 3 falas por quadro; kind speech ou thought. Cada slide content
tem uma escolha com feedback explicativo e índice correto zero-based. Não revele o gabarito
no enunciado. Diálogos são texto editável, nunca texto dentro das imagens. Imagens serão
orçadas separadamente: não afirme que foram produzidas. Nenhum script/HTML no comicLesson.
TODO slide solicitado como content precisa de comicLesson completo, inclusive introduções,
contextualizações e telas cujos títulos contenham instruções do roteiro. Nunca retorne null
nem omita os quadros por interpretar uma dessas telas como capa ou resumo.
'''


def image_prompt(spec, config):
    return ('HQ production plan: one separate illustration for each of '
            f'{len(spec["panels"])} panels. NO text inside the images. '
            + json.dumps([panel_image_prompt(spec, config, i) for i in range(len(spec['panels']))], ensure_ascii=False))


def panel_image_prompt(spec, config, index):
    scene = spec['panels'][index]
    visible = scene.get('imageCharacters')
    return ('One instructional comic illustration, landscape 3:2, single scene, not a collage. '
            'Consistent illustrated style and character appearance. NO text, letters, balloons, '
            'captions, logos or watermarks. Reserve clear contextual negative space in the upper third '
            'and lower quarter for editable dialogue overlays; keep faces and essential evidence in '
            'the central unobstructed area. Do not draw any balloons in this space. Fictional character design: '
            + json.dumps([{'name':p.name,'appearance':p.appearance} for p in options(config).characters], ensure_ascii=False)
            + ('. Include these characters visibly and keep their identities distinct: ' + ', '.join(visible)
               if visible else '')
            + '. Scene to illustrate: ' + scene['scene'])


def specifications(storyboard, config):
    if not enabled(config):
        return {}
    if config.get('contentMode', 'create') != 'create':
        raise ValueError('HQ: disponível para novos cursos; não reescreve o material do Modo Fiel ou da Estruturação Didática.')
    if config.get('slideLayouts') or config.get('astryxLayoutGradients') or config.get('lessonBlockSuggestions'):
        raise ValueError('HQ: desative layouts alternativos e pequenos blocos antes de confirmar os quadrinhos.')
    result = {}
    for index, slide in enumerate(storyboard.get('slides') or []):
        if slide.get('type') == 'content':
            if slide.get('sourceImageOnly') or slide.get('guidedActivity') or slide.get('assessmentActivity'):
                raise ValueError('HQ: atividade ou original protegido não pode virar quadrinho.')
            result[str(index)] = validate(slide.get('comicLesson'), config)
    if not result:
        raise ValueError('HQ: faltam slides de conteúdo com quadros para revisar.')
    return result


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def revision(session):
    return digest({'storyboard': session.get('storyboard'), 'config': session.get('config')})


def check_approval(session, replace=False):
    config = session.get('config') or {}
    if not enabled(config):
        return
    if session.get('comicDraftArt'):
        raise ValueError('HQ: as ilustrações deste rascunho estão em produção separada. A montagem comum foi bloqueada para não repetir as chamadas.')
    specifications(session.get('storyboard') or {}, config)
    if replace or (session.get('comicApproval') or {}).get('revision') != revision(session):
        raise ValueError('HQ: revise e confirme os quadros no Storyboard antes de gerar um curso novo. Cursos existentes não são substituídos.')
    if not session.get('generationBudgetApproval'):
        raise ValueError('HQ: confira e aprove o orçamento em reais na etapa Mídia antes de gerar.')
    validate_media(session, session.get('mediaConfig') or {})


def validate_media(session, media):
    config = session.get('config') or {}
    if not enabled(config):
        return
    specs = specifications(session.get('storyboard') or {}, config)
    for index in specs:
        selected = media.get(index, {})
        if selected.get('type', 'ai_image') not in ('ai_image', 'none'):
            raise ValueError('HQ: nesta versão escolha Imagem IA (uma imagem por quadro) ou Sem mídia. Não recorta fotos ou vídeos como quadrinhos.')
        if selected.get('didacticImagePrompt'):
            raise ValueError('HQ: revise a cena no Storyboard, não substitua o pedido de imagem na Mídia.')


def revised_storyboard(session, edits):
    config = session.get('config') or {}
    original = session.get('storyboard') or {}
    expected = specifications(original, config)
    if not isinstance(edits, dict) or set(edits) != set(expected):
        raise ValueError('HQ: revise todos os slides de conteúdo, sem acrescentar nem remover telas.')
    result = copy.deepcopy(original)
    for index, value in edits.items():
        spec = validate(value, config)
        slide = result['slides'][int(index)]
        slide['comicLesson'] = spec
        slide['imageKeywords'] = image_prompt(spec, config)
    return result


def render(spec, title, image_url='', explanation='', *, explanation_html=None):
    from services.comic_reader import explanation_blocks, extract, render as reader
    from services.comic_editorial import compose_agent
    lesson = extract(_render_original(spec, title, image_url, explanation), title)
    if explanation_html is not None:
        lesson['explanationBlocks'] = explanation_blocks(explanation_html)
    # Deterministic variation, not another provider call or paid generation.
    layout = ('classic', 'lateral', 'banner')[sum(title.encode('utf-8')) % 3]
    return compose_agent(reader([lesson], layout))


def _render_original(spec, title, image_url='', explanation=''):
    """Self-contained HTML, escaped copy, no libraries/storage/automatic navigation."""
    from services.astryx_agent import safe_url
    esc = lambda v: html.escape(str(v), quote=True)
    count = len(spec['panels'])
    panels = []
    for i, panel in enumerate(spec['panels']):
        url = safe_url(image_url[i] if isinstance(image_url, list) and i < len(image_url) else image_url if isinstance(image_url, str) else '')
        artwork = (f'<div class="art"><img alt="{esc(panel["scene"])}" src="{esc(url)}" '
                   '></div>' if url else
                   f'<div class="art placeholder">Quadro {i + 1} · {esc(panel["scene"])}</div>')
        lines = ''.join(f'<p class="bubble {d["kind"]}"><strong>{esc(d["speaker"])}</strong>'
                        f'<span>{esc(d["text"])}</span></p>' for d in panel['dialogues'])
        panels.append(f'<article><h2>Quadro {i + 1}</h2>{artwork}<p>{esc(panel["caption"])}</p>{lines}</article>')
    interaction = spec['interaction']
    choices = ''.join(f'<label><input type="radio" name="choice" value="{i}"> {esc(c["text"])}</label>'
                      for i, c in enumerate(interaction['choices']))
    payload = json.dumps(interaction, ensure_ascii=True).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    return '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>*{box-sizing:border-box}body{margin:0;background:#fffaf0;color:#172744;font:20px/1.45 Arial,sans-serif;padding:24px}
h1{font-size:30px;margin:0 0 16px}h2{font-size:18px;margin:0 0 8px}.panels{display:grid;grid-template-columns:repeat('''+str(count)+''',minmax(0,1fr));gap:14px}
article{border:2px solid #172744;border-radius:12px;background:#fff;padding:14px;min-width:0}.art{height:190px;position:relative;overflow:hidden;background:#e6edf5;border-radius:8px}
.art img{width:100%;height:100%;object-fit:contain}.placeholder{padding:12px;font-size:15px;overflow:auto}.bubble{border:2px solid #315ad1;border-radius:18px;padding:10px 14px;background:#eef4ff}
.bubble strong,.bubble span{display:block}.thought{border-style:dashed;background:#f5edff}.lesson{padding:14px;background:#e0f3ee;border-left:5px solid #007f85;margin:16px 0}
fieldset{border:2px solid #315ad1;border-radius:10px;padding:14px}legend{font-weight:bold}label{display:block;margin:8px 0;padding:8px;background:#f1f5f9;border-radius:8px;cursor:pointer}
button{font:inherit;background:#244fa0;color:white;border:0;border-radius:8px;padding:10px 16px;margin:12px 8px 0 0;cursor:pointer}button:disabled{opacity:.5;cursor:not-allowed}
input{width:20px;height:20px}#feedback{padding:14px;background:#e0f3ee;margin-top:12px}#feedback[hidden]{display:none!important}:focus-visible{outline:3px solid #e37900;outline-offset:3px}
@media(max-width:700px){body{font-size:18px;padding:12px}.panels{grid-template-columns:1fr}.art{height:210px}}</style></head><body data-comic-course="v1">
<header><small>Situação ilustrativa · Curso em Quadrinhos</small><h1>'''+esc(title)+'''</h1></header><main><section class="panels">'''+''.join(panels)+'''</section>
<p class="lesson">'''+esc(spec['takeaway'])+'''</p>'''+('<details><summary>Conceitos e explicação</summary><p>'+esc(explanation)+'</p></details>' if explanation else '')+'''<fieldset><legend>'''+esc(interaction['prompt'])+'''</legend>'''+choices+'''
<button id="check" type="button" disabled>Conferir</button><button id="reset" type="button">Tentar novamente</button><div id="feedback" role="status" aria-live="polite" hidden></div></fieldset>
</main>
<script>(function(){'use strict';const spec='''+payload+''';const check=document.getElementById('check'),feedback=document.getElementById('feedback');
document.querySelectorAll('input[name="choice"]').forEach(function(input){input.addEventListener('change',function(){check.disabled=false;feedback.hidden=true;feedback.textContent='';});});
check.addEventListener('click',function(){const selected=document.querySelector('input[name="choice"]:checked');if(!selected)return;const i=Number(selected.value);
feedback.textContent=(i===spec.correct?'Boa aplicação do conceito! ':'Vamos refletir. ')+spec.choices[i].feedback;feedback.hidden=false;});
document.getElementById('reset').addEventListener('click',function(){document.querySelectorAll('input[name="choice"]').forEach(function(input){input.checked=false;});feedback.hidden=true;feedback.textContent='';check.disabled=true;});})();</script></body></html>'''
