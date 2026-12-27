"""Approved HQ frames only, staged privately without creating a course."""
import asyncio
import copy
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING

from bs4 import BeautifulSoup

from services import comic_course as comic, comic_portraits as portraits
from services.agent_generation_budget import PaidPlan
from services.agent_remaining_cost import money

FIELD = 'comicDraftArt'
_PARAGRAPH = re.compile(r'<p\b[^>]*>[\s\S]*?</p\s*>', re.I)


def check_draft(session):
    if (session.get('step') != 'storyboarded' or session.get('projectId') or session.get('pilot')
            or session.get('generationPaidOperations') or (session.get('generationBudgetApproval') or {}).get('consumedAt')):
        raise ValueError('Somente rascunho de HQ sem curso vinculado ou produção anterior.')
    if not comic.enabled(session.get('config') or {}):
        raise ValueError('Somente rascunhos em Curso em Quadrinhos.')


def remove_cover_credit(slide, text):
    if slide.get('type') != 'title' or not text.startswith('Autores: '):
        raise ValueError('A remoção só pode atingir a linha de créditos identificada na capa.')
    removed = 0

    def paragraph(match):
        nonlocal removed
        content = BeautifulSoup(match[0], 'html.parser').get_text(' ', strip=True)
        if ' '.join(content.split()) != text:
            return match[0]
        removed += 1
        return ''

    for element in slide.get('elements') or []:
        if element.get('type') != 'text':
            continue
        content = element.get('content')
        if isinstance(content, str):
            element['content'] = _PARAGRAPH.sub(paragraph, content)
    if removed != 1:
        raise ValueError('A linha de créditos não foi localizada de forma única. Nada foi alterado.')


def plan(session, exchange, expected_count, ceiling):
    rate = portraits.panel_rate(os.environ)
    fx = money(exchange.get('rate')) if exchange.get('available') else None
    ceiling = money(ceiling)
    if not rate or not fx or not ceiling:
        raise ValueError('Tarifa, câmbio ou teto indisponível. Nenhuma imagem pode ser enviada.')
    config = session['config']
    specifications = comic.specifications(session['storyboard'], config)
    bound = portraits.bindings(session)
    jobs = []
    for index, spec in specifications.items():
        slide = session['storyboard']['slides'][int(index)]
        if not slide.get('id'):
            raise ValueError('Slide sem ID estável; revise antes de continuar.')
        for pi, panel in enumerate(spec['panels']):
            names = portraits.panel_names(panel, bound)
            explicitly_selected = panel.get('imageCharacters')
            if not names or (explicitly_selected and set(names) != set(explicitly_selected)):
                raise ValueError('Há um quadro sem todas as caricaturas aprovadas e vinculadas.')
            prompt = comic.panel_image_prompt(spec, config, pi)
            if len(prompt) > 3800:
                raise ValueError('Descrição do quadro fora do orçamento de entrada. Nada será enviado.')
            jobs.append({'id': comic.digest({'sessionId': session['id'], 'slideId': slide['id'], 'panel': pi}),
                         'slide': int(index) + 1, 'panel': pi + 1, 'names': names, 'prompt': prompt})
    if len(jobs) != expected_count or len({j['id'] for j in jobs}) != len(jobs):
        raise ValueError('Os quadros não correspondem à quantidade autorizada.')
    reserve = (Decimal(str(rate['unitUsd'])) * len(jobs) * fx).quantize(Decimal('.01'), rounding=ROUND_CEILING)
    if reserve > ceiling:
        raise ValueError('Orçamento atualizado acima do teto. Nenhum quadro foi enviado.')
    # Do not depend on when a given worker downloaded the same official rate.
    official = {k: exchange.get(k) for k in ('rate', 'asOfDate', 'source')}
    quote = {'items': [{'kind': portraits.PANEL_KIND, 'quantity': len(jobs)}],
             'pricing': {portraits.PANEL_KIND: rate}, 'exchange': official,
             'estimatedBrl': float(reserve)}
    fingerprint = comic.digest({'revision': comic.revision(session), 'portraitBindings': bound,
                               'jobs': jobs, 'quote': quote, 'ceilingBrl': float(ceiling)})
    return {'fingerprint': fingerprint, 'quote': quote, 'ceilingBrl': float(ceiling), 'jobs': jobs}


def revise(session, patch, exchange):
    check_draft(session)
    if session.get(FIELD):
        raise ValueError('Este rascunho já tem um plano separado. Nada será sobrescrito.')
    storyboard = copy.deepcopy(session['storyboard'])
    slides = storyboard.get('slides') or []
    if len(slides) != patch['expectedSlides']:
        raise ValueError('A quantidade de slides mudou; confira o rascunho.')
    remove_cover_credit(slides[0], patch['coverCredit'])
    changed = set()
    for row in patch['questions']:
        index = row['slide'] - 1
        if index in changed or not 0 <= index < len(slides) or slides[index].get('type') != 'content':
            raise ValueError('Mudança de pergunta duplicada ou fora de um slide de HQ.')
        slides[index]['comicLesson']['interaction'] = row['interaction']
        changed.add(index)
    panels = set()
    for row in patch['references']:
        index, pi = row['slide']-1, row['panel']-1
        if ((index, pi) in panels or not 0 <= index < len(slides)
                or slides[index].get('type') != 'content'):
            raise ValueError('Referência duplicada ou fora de um slide de HQ.')
        frames = slides[index]['comicLesson']['panels']
        if not 0 <= pi < len(frames):
            raise ValueError('Quadro inexistente.')
        frames[pi]['imageCharacters'] = row['characters']
        panels.add((index, pi))
    if not changed or not panels:
        raise ValueError('Informe as perguntas e referências a revisar.')
    amended = {**session, 'storyboard': storyboard}
    prepared = plan(amended, exchange, patch['expectedPanels'], patch['ceilingBrl'])
    token = comic.digest({'priorRevision': comic.revision(session), 'plan': prepared['fingerprint'], 'owner': session['userId']})
    summary = {'previewId': token, 'slides': len(slides), 'panels': len(prepared['jobs']),
               'questionSlides': sorted(i+1 for i in changed), 'referencePanels': len(panels),
               'estimatedBrl': prepared['quote']['estimatedBrl'], 'coverCreditRemoved': True, 'generated': False}
    return storyboard, prepared, summary


def stamp():
    return datetime.now(timezone.utc).isoformat()


async def apply(db, session, patch, exchange, preview_id):
    storyboard, plan_data, summary = revise(session, patch, exchange)
    if summary['previewId'] != preview_id:
        raise ValueError('A prévia ou o orçamento mudou. Nada foi salvo.')
    meta = {'id': uuid.uuid4().hex, 'status': 'prepared', 'fingerprint': plan_data['fingerprint'],
            'sourceRevision': comic.revision({**session, 'storyboard': storyboard}),
            'panels': summary['panels'], 'ceilingBrl': plan_data['ceilingBrl'],
            'estimatedBrl': summary['estimatedBrl'], 'updatedAt': stamp()}
    updated = await db.agent_sessions.update_one(
        {'id': session['id'], 'userId': session['userId'], 'projectId': None, 'step': 'storyboarded',
         'storyboard': session['storyboard'], 'config': session['config'], 'comicPortraits': session['comicPortraits'],
         'generationPaidOperations': session.get('generationPaidOperations'),
         'generationBudgetApproval': session.get('generationBudgetApproval'), FIELD: {'$exists': False}},
        {'$set': {'storyboard': storyboard, FIELD: meta}})
    if updated.matched_count != 1:
        raise ValueError('O rascunho mudou. Nenhum plano foi registrado.')
    return {**summary, 'saved': True, 'planId': meta['id']}


async def start(db, session, exchange, plan_id):
    check_draft(session)
    meta = session.get(FIELD) or {}
    if meta.get('id') != plan_id or meta.get('status') != 'prepared':
        raise ValueError('O plano não está disponível para um primeiro envio. Não será repetido.')
    prepared = plan(session, exchange, meta['panels'], meta['ceilingBrl'])
    if prepared['fingerprint'] != meta['fingerprint']:
        raise ValueError('A fonte, as referências ou o orçamento mudou. Nenhum quadro foi enviado.')
    if await db.agent_comic_draft_frames.find_one({'sessionId': session['id'], 'ownerId': session['userId']}, {'_id': 1}):
        raise ValueError('Já existe um envio para este rascunho. Não será repetido.')
    references = await portraits.load_bindings(db.agent_comic_portraits, session)
    changed = await db.agent_sessions.update_one(
        {'id': session['id'], 'userId': session['userId'], 'projectId': None, 'step': 'storyboarded',
         FIELD: meta, 'storyboard': session['storyboard'], 'config': session['config'],
         'comicPortraits': session['comicPortraits'], 'generationPaidOperations': session.get('generationPaidOperations'),
         'generationBudgetApproval': session.get('generationBudgetApproval')},
        {'$set': {FIELD+'.status': 'running', FIELD+'.updatedAt': stamp()}})
    if changed.matched_count != 1:
        raise ValueError('O plano já começou ou mudou. Não será repetido.')
    return prepared, references


async def render(db, session, prepared, references):
    identity = {'sessionId': session['id'], 'ownerId': session['userId'], 'planId': session[FIELD]['id']}
    guard = {'id': identity['sessionId'], 'userId': identity['ownerId'], 'projectId': None,
             FIELD+'.id': identity['planId'], FIELD+'.status': 'running'}
    frames = db.agent_comic_draft_frames
    operation = None

    def record(event):
        if event.get('kind') != portraits.PANEL_KIND or event.get('operation') != operation or not operation:
            raise ValueError('Envio sem reserva do quadro.')

    allowance = PaidPlan(prepared, record)
    state = 'blocked'
    try:
        for job in prepared['jobs']:
            active = await db.agent_sessions.find_one(guard, {'config': 1, 'storyboard': 1, 'comicPortraits': 1})
            if (not active or comic.revision(active) != comic.revision(session)
                    or active.get('comicPortraits') != session.get('comicPortraits')):
                raise ValueError('O rascunho mudou durante a produção.')
            operation = job['id']
            row = {'_id': operation, **identity, 'slide': job['slide'], 'panel': job['panel']}
            # Unique key is tied to the logical frame, not a random job ID. A
            # timed-out or ambiguous reserved request must never be sent again.
            await frames.insert_one({**row, 'status': 'reserved', 'sentAt': stamp()})
            try:
                data = await asyncio.wait_for(portraits.render_panel(
                    job['prompt'], job['names'], references, allowance, operation), timeout=160)
                if not data or len(data) > 12_000_000:
                    raise ValueError('Quadro acima do limite de armazenamento.')
                saved = await frames.update_one({**row, 'status': 'reserved'}, {'$set': {'data': data, 'status': 'ready'}})
                if saved.matched_count != 1:
                    raise ValueError('Resultado do quadro não confirmado.')
            except Exception:
                await frames.update_one({**row, 'status': 'reserved'}, {'$set': {'status': 'unconfirmed'}})
                break
            await db.agent_sessions.update_one(guard, {'$set': {FIELD+'.updatedAt': stamp()}})
        else:
            state = 'complete'
    except Exception:
        # Generic status only; provider bodies may contain private references.
        state = 'blocked'
    finally:
        await db.agent_sessions.update_one(guard, {'$set': {FIELD+'.status': state, FIELD+'.updatedAt': stamp()}})
