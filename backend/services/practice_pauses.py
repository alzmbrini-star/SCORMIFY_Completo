"""Opt-in, approval-bound low-stakes practice. No provider or media calls."""
import copy
import hashlib
import html
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi import HTTPException

ASSETS = Path(__file__).parent / 'export_assets'
UNSET = object()
PROTECTED = {'title', 'summary', 'conclusion', 'quiz', 'scenario', 'game', 'simulator', 'case_study', 'interactive_assessment'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def eligible(slide):
    return slide.get('type', 'content') == 'content' and not any(slide.get(k) for k in ('sourceImageOnly', 'didacticSourceBlocks', 'guidedActivity', 'assessmentActivity', 'quizQuestions', 'quizQuestionIds')) and not any(any(e.get(k) for k in ('assessmentConfig', 'quizConfig', 'scenarioData', 'gameConfig', 'videoQuizConfig', 'guidedActivity')) or e.get('type') in ('quiz', 'scenario', 'game', 'video', 'simulator') for e in slide.get('elements', []))


def validate(spec):
    if not isinstance(spec, dict) or set(spec) != {'kind', 'prompt', 'options', 'correct', 'feedback'}:
        raise ValueError('Cada pausa exige kind, prompt, options, correct e feedback.')
    if spec['kind'] not in ('choice', 'true_false', 'order'):
        raise ValueError('Use escolha, verdadeiro/falso ou ordenação.')
    for key, limit in (('prompt', 600), ('feedback', 1200)):
        if not isinstance(spec[key], str) or not 5 <= len(spec[key].strip()) <= limit:
            raise ValueError('Enunciado e feedback explicativo são obrigatórios e devem ser curtos.')
    opts = spec['options']
    if not isinstance(opts, list) or not 2 <= len(opts) <= 5 or any(not isinstance(o, str) or not o.strip() or len(o) > 250 for o in opts) or len(set(opts)) != len(opts):
        raise ValueError('Use de duas a cinco opções distintas, com até 250 caracteres.')
    answer = spec['correct']
    if spec['kind'] == 'order':
        if not isinstance(answer, list) or any(type(i) is not int for i in answer) or sorted(answer) != list(range(len(opts))):
            raise ValueError('A ordem correta deve conter todos os índices uma única vez.')
    elif type(answer) is not int or not 0 <= answer < len(opts) or (spec['kind'] == 'true_false' and len(opts) != 2):
        raise ValueError('Gabarito inválido.')
    return copy.deepcopy(spec)


def prompt(config):
    if config.get('practicePauses') is not True:
        return ''
    return '''\nPAUSAS PARA PRATICAR (não substituem quizzes, avaliações ou cenários): em cada slide type=content, além da explicação, retorne practicePause={"kind":"choice|true_false|order","prompt":"Pequena aplicação ou identificação de um conceito ensinado neste slide","options":["opção 0","opção 1","opção 2"],"correct":0,"feedback":"Explique por que o gabarito aplica o conceito e o erro comum; não apenas correto/incorreto"}. Para order, correct é a lista de índices na ordem certa, por exemplo [2,0,1]. Para true_false use duas opções. Varie os tipos conforme o conceito; não force ordenação onde não há sequência. Uma tarefa curta, sem prova formal, sem imagens ou fatos novos. Nenhuma pontuação oficial, script ou navegação automática. O autor revisará e confirmará antes de incluir. Não gere pausas em capas, sínteses ou atividades existentes.\n'''


def fingerprint(session):
    return digest({'storyboard': session.get('storyboard'), 'enabled': (session.get('config') or {}).get('practicePauses') is True})


def plan(storyboard, overrides=None):
    choices = {}
    if overrides is not None:
        if not isinstance(overrides, list) or len(overrides) > 20:
            raise ValueError('Revise até 20 pausas por curso.')
        for row in overrides:
            if not isinstance(row, dict) or set(row) != {'index', 'spec'} or type(row['index']) is not int or row['index'] in choices:
                raise ValueError('Índice de pausa inválido ou duplicado.')
            choices[row['index']] = row['spec']
    result = []
    for index, slide in enumerate(storyboard.get('slides', [])):
        if not eligible(slide):
            continue
        raw = choices.pop(index, None) if overrides is not None else slide.get('practicePause')
        if raw is None:
            continue
        spec = validate(raw)
        topic = str(slide.get('moduleName') or slide.get('title') or 'Assunto')[:160]
        result.append({'index': index, 'topic': topic, 'spec': spec})
    if choices or not result or len(result) > 20:
        raise ValueError('Prepare de uma a 20 pausas em slides conceituais compatíveis. Se o Storyboard antigo não tem sugestões, edite a proposta ou gere um novo Storyboard; não há chamada IA automática nesta revisão.')
    return result


def approved(session):
    if (session.get('config') or {}).get('practicePauses') is not True:
        return None
    proposal, approval = session.get('practicePauseProposal') or {}, session.get('practicePauseApproval') or {}
    if not proposal.get('id') or approval.get('proposalId') != proposal['id'] or approval.get('revision') != fingerprint(session) or proposal.get('revision') != approval.get('revision'):
        raise ValueError('Revise e confirme as Pausas para praticar no Storyboard antes de gerar o curso.')
    rows = plan(session['storyboard'], [{'index': r['index'], 'spec': r['spec']} for r in proposal['rows']])
    if rows != proposal['rows']:
        raise ValueError('A proposta de pausas mudou; revise novamente.')
    return copy.deepcopy(rows)


async def review(db, session, user, data):
    from routes.auth import has_any_role
    if not has_any_role(user, 'editor', 'company_admin', 'super_admin'):
        raise HTTPException(403, 'É necessária permissão de edição.')
    if session.get('projectId') or session.get('step') == 'generating_course':
        raise HTTPException(409, 'Pausas pelo Agente criam somente cursos novos; cursos existentes não são modificados.')
    if (session.get('config') or {}).get('practicePauses') is not True:
        raise HTTPException(400, 'Habilite Pausas para praticar na configuração.')
    owner = user.get('user_id') or user.get('id')
    if not owner:
        raise HTTPException(403, 'Usuário indisponível.')
    revision = fingerprint(session)
    match = {'id': session['id'], 'projectId': None, 'step': session.get('step'), 'storyboard': session.get('storyboard'), 'config': session.get('config')}
    now = datetime.now(timezone.utc)
    action = data.get('action')
    if action=='exclude':
        budget=session.get('generationBudgetApproval') or {}
        if (data.get('confirmExclude') is not True or session.get('step') not in ('storyboarded','media_configured')
                or budget.get('consumedAt') or budget.get('reservedMicroUsd') or budget.get('operationIds')
                or any((budget.get('ledgerCalls') or {}).values()) or any((budget.get('ledgerUnits') or {}).values())
                or session.get('generationPaidOperations')):
            raise HTTPException(409,'Retire Pausas somente antes da produção, com confirmação explícita e sem envios pagos.')
        match.update(generationBudgetApproval=session.get('generationBudgetApproval'),generationPaidOperations=session.get('generationPaidOperations'))
        updates={'config.practicePauses':False,'practicePauseExclusion':{'userId':owner,'at':now.isoformat(),
            'sourceRevision':revision,'preservedSlides':len((session.get('storyboard') or {}).get('slides') or [])}}
        if not (await db.agent_sessions.update_one(match,{'$set':updates})).matched_count:
            raise HTTPException(409,'O rascunho ou a produção mudou; nenhuma pausa foi retirada.')
        return {'excluded':True,'config':{**session['config'],'practicePauses':False},
            'preservedSlides':updates['practicePauseExclusion']['preservedSlides'],'aiCalls':0,'generated':False,
            'message':'Pausas retiradas desta geração. Slides, propostas salvas e rascunho completo preservados; sem geração ou cobrança.'}
    if action == 'prepare':
        try:
            rows = plan(session.get('storyboard') or {}, data.get('rows'))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        proposal = {'id': str(uuid.uuid4()), 'revision': revision, 'rows': rows, 'userId': owner, 'expiresAt': (now + timedelta(minutes=30)).isoformat()}
        updates = {'practicePauseProposal': proposal, 'practicePauseApproval': None}
        result = {**proposal, 'previews': [document({**r['spec'], 'id': 'preview-' + str(r['index']), 'topic': r['topic'], 'preview': True}) for r in rows], 'message': 'Prévia local pronta. Revise gabaritos e feedback; não houve chamada IA, mídias ou alteração de cursos.'}
    elif action in ('confirm', 'cancel'):
        p = session.get('practicePauseProposal') or {}
        if not p.get('id') or p.get('id') != data.get('proposalId') or p.get('userId') != owner or p.get('revision') != revision or p.get('expiresAt', '') < now.isoformat():
            raise HTTPException(409, 'A prévia mudou ou expirou. Prepare novamente.')
        if action == 'confirm' and data.get('confirm') is not True:
            raise HTTPException(400, 'Confirme explicitamente todas as pausas.')
        match['practicePauseProposal.id'] = p['id']
        updates = {'practicePauseApproval': {'proposalId': p['id'], 'revision': revision, 'userId': owner}} if action == 'confirm' else {'practicePauseProposal': None, 'practicePauseApproval': None}
        result = {'message': 'Pausas confirmadas para o novo curso; gerar o curso e aprovar custos continuam separados.' if action == 'confirm' else 'Prévia descartada; nenhum curso foi alterado.'}
    else:
        raise HTTPException(400, 'Prepare, confirme ou descarte a prévia.')
    if not (await db.agent_sessions.update_one(match, {'$set': updates})).matched_count:
        raise HTTPException(409, 'O rascunho mudou; prepare novamente.')
    return result


def document(spec):
    payload = json.dumps(spec, ensure_ascii=False).replace('<', '\\u003c')
    runtime = (ASSETS / 'practice-widget.js').read_text(encoding='utf-8')
    css = (ASSETS / 'practice-widget.css').read_text(encoding='utf-8')
    return '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>' + css + '</style></head><body><main id="practice-app"></main><script id="practice-data" type="application/json">' + payload + '</script><script>' + runtime + '</script></body></html>'


def apply(slides, source_indices, rows, course_key):
    if not rows:
        return slides
    by_index = {r['index']: r for r in rows}
    result, count = [], 0
    def activity(spec, title, ident, width, height):
        cfg = {**spec, 'id': ident, 'courseKey': course_key}
        return {'id': ident, 'title': title, 'order': 0, 'duration': 60, 'width': width, 'height': height, 'background': '#101c34', 'contentType': 'practice_pause', 'elements': [{'id': ident, 'type': 'html', 'x': 0, 'y': 0, 'width': width, 'height': height, 'htmlDisplayMode': 'page', 'startTime': 0, 'practicePause': cfg, 'htmlContent': document(cfg)}]}
    for slide in slides:
        result.append(copy.deepcopy(slide))
        row = by_index.get(source_indices.get(slide.get('id')))
        if row is None:
            continue
        ident = 'practice-' + digest(row)[:20]
        spec = {**validate(row['spec']), 'topic': row['topic'], 'sourceSlideId': slide['id']}
        result.append(activity(spec, 'Pausa para praticar · ' + row['topic'], ident, slide.get('width', 1920), slide.get('height', 820)))
        count += 1
    if count != len(rows):
        raise ValueError('Nem todas as pausas aprovadas correspondem aos slides; nada deve ser publicado.')
    result.append(activity({'kind': 'summary'}, 'Meu desempenho nas Pausas para praticar', 'practice-summary', result[-1].get('width', 1920), result[-1].get('height', 820)))
    for i, slide in enumerate(result):
        slide['order'] = i
    return result


def course_plan(course):
    rows = [copy.deepcopy(e['practicePause']) for s in course.get('slides', []) for e in s.get('elements', []) if isinstance(e.get('practicePause'), dict)]
    if not rows:
        return None
    if len(rows) > 21 or len({r.get('id') for r in rows}) != len(rows) or len({r.get('courseKey') for r in rows}) != 1:
        raise ValueError('Plano de pausas inválido.')
    for row in rows:
        if row.get('kind') != 'summary':
            validate({k: row[k] for k in ('kind', 'prompt', 'options', 'correct', 'feedback')})
    return {'version': 1, 'key': str(rows[0]['courseKey']), 'revision': digest(rows)[:20], 'rows': rows}


def install_host(page, course, prepared=UNSET):
    # A precomputed None means there are no pauses. Never iterate a disk spool.
    plan = course_plan(course) if prepared is UNSET else prepared
    if not plan:
        return page
    payload = json.dumps(plan, ensure_ascii=False).replace('<', '\\u003c')
    runtime = (ASSETS / 'practice-host.js').read_text(encoding='utf-8')
    return page.replace('</head>', '<script id="practice-plan" type="application/json">' + payload + '</script><script>' + runtime + '</script></head>', 1)
