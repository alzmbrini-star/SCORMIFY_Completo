"""Describe a malformed but verified received timeline, with no writes or executable preview."""
import json
import re

from services.storyboard_received_timeline import _STAGE
from services.teaching_copy import lesson_html, visible_teaching_text

_FENCE = re.compile(r'^\s*```(?:json|html|markdown|text)?[ \t]*\r?\n([\s\S]+?)\r?\n[ \t]*```\s*$', re.I | re.M)


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError('Campos duplicados')
        result[k] = v
    return result


def _timeline_steps(text, title, *, strict_title=False):
    stages = list(_STAGE.finditer(text))
    if not 3 <= len(stages) <= 12 or [m[1] for m in stages] != [str(i+1) for i in range(len(stages))]:
        return None
    heading = text[:stages[0].start()].strip()
    if heading != title and (strict_title or heading):
        return None
    items = []
    for i, m in enumerate(stages):
        end = stages[i+1].start() if i+1 < len(stages) else len(text)
        step = text[m.end():end].strip()
        if (not 8 <= len(step.split()) or len(step) > 2000
                or re.search(r'\[IMG:|lorem ipsum|\.\.\.|…|[{}<>]', step, re.I)
                or step[-1:] not in '.!?'):
            return None
        items.append({'label': f'Etapa {i+1}', 'text': step})
    return items if len({s['text'].casefold() for s in items}) == len(items) else None


def diagnose_timeline(receipt, source):
    """Expose only bounded metadata and uniquely attributable, complete, inert teaching prose."""
    result = {'title': source['title'], 'readOnly': True, 'aiCalls': 0, 'recoverable': False,
              'format': 'indeterminado', 'length': len(receipt)}
    if not receipt.strip():
        return {**result, 'format': 'resposta vazia', 'issue': 'Não há texto didático na resposta salva.'}
    if len(receipt) > 200000:
        return {**result, 'issue': 'Resposta acima do limite da consulta; a íntegra continua preservada.'}
    text = receipt.strip().lstrip('\ufeff').strip()
    fenced = False
    fences = list(_FENCE.finditer(text))
    if len(fences) == 1:
        match = fences[0]
        surrounding = (text[:match.start()] + text[match.end():]).strip()
        if len(surrounding) <= 300 and not re.search(r'[`{}<>]|\bEtapa\s+\d', surrounding, re.I):
            text, fenced = match[1].strip(), True
    if '```' in text:
        return {**result, 'format': 'bloco de código incompleto ou ambíguo',
                'issue': 'Não há um único bloco fechado que possa ser conferido sem completar o original.'}
    try:
        raw = json.loads(text, object_pairs_hook=_unique)
    except json.JSONDecodeError as exc:
        result['jsonLocation'] = {'line': exc.lineno, 'column': exc.colno}
    except (ValueError, RecursionError):
        return {**result, 'format': 'JSON ambíguo', 'issue': 'A resposta contém campos duplicados ou estrutura não segura para leitura.'}
    else:
        result['format'] = 'JSON em bloco delimitado' if fenced else 'JSON'
        if isinstance(raw, dict) and 'slides' in raw:
            rows = raw['slides']
            raw = rows[0] if isinstance(rows, list) and len(rows) == 1 else None
        elif isinstance(raw, dict) and 'slide' in raw:
            raw = raw['slide']
        elif isinstance(raw, list):
            raw = raw[0] if len(raw) == 1 else None
        if (not isinstance(raw, dict) or any(raw.get(k)!=source.get(k) for k in ('id','title','type'))
                or any(raw.get(k) for k in ('quizQuestions', 'assessmentActivity', 'guidedActivity'))
                or not isinstance(raw.get('elements'), list)
                or any(not isinstance(e, dict) or e.get('type') not in {'text','html'} for e in raw['elements'])):
            return {**result, 'issue': 'O JSON não identifica um único slide correspondente, com somente texto didático.'}
        steps = _timeline_steps(visible_teaching_text(lesson_html(raw)), source['title'])
        return _finish(result, steps)
    if re.match(r'(?i)(?:<!doctype\s+html\b|<html\b)', text):
        result['format'] = 'HTML enviado no lugar do JSON'
        if not re.search(r'</html\s*>\s*$', text, re.I):
            return {**result, 'issue': 'O documento HTML não está fechado; não será completado por inferência.'}
        from bs4 import BeautifulSoup
        body = BeautifulSoup(text, 'html.parser').body
        steps = _timeline_steps(visible_teaching_text(str(body)), source['title'], strict_title=True) if body else None
        return _finish(result, steps)
    if text.startswith(('{','[')):
        return {**result, 'format': 'JSON inválido',
                'issue': 'A sintaxe do JSON está incompleta ou inválida; não é seguro extrair etapas por adivinhação.'}
    result['format'] = 'texto ou Markdown fora do JSON'
    lines = text.splitlines()
    if lines:
        lines[0] = re.sub(r'^#{1,6}\s+', '', lines[0])
    plain = re.sub(r'\s+', ' ', re.sub(r'(?:\*\*|__|^#{1,6}[ \t]+)', '', '\n'.join(lines), flags=re.M)).strip()
    return _finish(result, _timeline_steps(plain, source['title'], strict_title=True))


def _finish(result, steps):
    if not steps:
        return {**result, 'issue': 'Não foi possível identificar etapas completas e numeradas do slide correto, sem inferir conteúdo.'}
    return {**result, 'recoverable': True, 'preview': steps}
