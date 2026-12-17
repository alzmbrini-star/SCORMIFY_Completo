"""Local, ID-bound salvage. Never completes a slide or dispatches a provider."""
import copy
import json
from services.comic_course import digest


def inspect_partial(response, source, config):
    if not isinstance(response, str) or len(response.encode('utf-8')) > 2 * 1024 * 1024:
        raise ValueError('Resposta ausente ou acima do limite de recuperação.')
    text = response.strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[-1].rsplit('```', 1)[0].strip()
    # No regex repair, truncation repair, positional guessing or fabricated fields.
    raw, end = json.JSONDecoder().raw_decode(text)
    if text[end:].strip() or not isinstance(raw, dict) or not isinstance(raw.get('slides'), list):
        raise ValueError('A recuperação exige um único JSON íntegro com slides.')
    rows = raw['slides']
    expected = [s.get('id') for s in source]
    if not expected or not all(isinstance(i, str) and i for i in expected) or len(set(expected)) != len(expected):
        raise ValueError('A estrutura precisa de IDs únicos para recuperar sem adivinhar vínculos.')
    if not all(isinstance(s, dict) and isinstance(s.get('id'), str) for s in rows):
        raise ValueError('Cada slide recebido precisa do seu ID original.')
    received = [s['id'] for s in rows]
    if len(set(received)) != len(received) or not set(received).issubset(expected):
        raise ValueError('IDs duplicados ou alheios à estrutura; recuperação bloqueada.')
    from services.storyboard_inventory import validate_saved
    from services.comic_course import inspect_saved_response
    from services.teaching_copy import lesson_html, visible_teaching_text
    by_id = {s['id']: s for s in rows}
    report, valid = [], []
    for target in source:
        item = by_id.get(target['id'])
        row = {'id': target['id'], 'title': target.get('title', ''), 'type': target.get('type'), 'status': 'missing'}
        if item is not None:
            row.update(status='review', received=copy.deepcopy(item),
                       text=visible_teaching_text(lesson_html(item))[:12000])
            try:
                if item.get('type') != target.get('type'):
                    raise ValueError('Tipo recebido difere da estrutura; não será corrigido automaticamente.')
                validate_saved([copy.deepcopy(item)], [target], config.get('adaptiveAssessments') is True, config)
                if config.get('visualCourseMode') == 'comic_course':
                    review = inspect_saved_response(json.dumps({'slides': [item]}), [target], config)[0]
                    if not review['valid']:
                        raise ValueError(review['issue'])
                # Rich activities require their separate complexity/review pipeline.
                if target.get('type') not in ('title', 'content', 'summary', 'scenario', 'quiz'):
                    raise ValueError('Recurso interativo exige a revisão de qualidade própria; original preservado.')
                if target.get('type') == 'scenario':
                    # The generation contract also stores these fields on its
                    # scenario element. Read that existing shape without moving
                    # fields, inventing values or merging conflicting versions.
                    specs = [item] + [e for e in item.get('elements', []) if isinstance(e, dict) and e.get('type') == 'scenario']
                    fields = ('scenarioTheme', 'scenarioObjectives', 'scenarioAudience')
                    complete = [s for s in specs if all(isinstance(s.get(k), str) and s[k].strip() for k in fields)]
                    if not complete:
                        raise ValueError('Cenário recebido sem tema, objetivos ou público completos.')
                    if any(any(s.get(k) not in (None, '', complete[0][k]) for k in fields) for s in specs):
                        raise ValueError('Metadados de cenário conflitantes; revise sem substituir a resposta.')
                row['status'] = 'valid'
                valid.append(copy.deepcopy(item))
            except (ValueError, TypeError, KeyError) as exc:
                row['issue'] = str(exc)[:1500]
        report.append(row)
    return {'version': 1, 'sourceDigest': digest(response), 'sourceIds': expected,
            'slides': valid, 'rows': report, 'recoveredSlides': len(valid),
            'missingSlides': sum(r['status'] == 'missing' for r in report),
            'reviewSlides': sum(r['status'] == 'review' for r in report)}


def confirmed_recovery(candidate, source, config, fingerprint):
    saved = candidate.get('partialRecovery') or {}
    if not saved:
        return None
    current = inspect_partial(candidate.get('response'), source, config)
    if (saved.get('fingerprint') != fingerprint or saved.get('snapshot') != current
            or saved.get('previewId') != digest({'fingerprint': fingerprint, 'snapshot': current})):
        raise ValueError('A recuperação parcial não corresponde à resposta e à estrutura atuais.')
    return current
