"""Confirmed source-bound flashcards and expired-run closure. No providers."""
import copy
import json
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from services.comic_course import digest
from services.resource_layouts import validate_layout, render_layout
from services.storyboard_partial_diagnostic import inspect
from services.storyboard_partial_run import normalized
from services.storyboard_inventory import planned_batches, validate_saved
from services.storyboard_jobs import input_fingerprint, run_is_live


async def fresh(database, session, report):
    current = await database.agent_sessions.find_one({'id': session['id'], 'userId': session['userId']})
    run = await database.agent_storyboard_runs.find_one({'_id': session['id']}) or {}
    if (not current or not current.get('pilot') or current.get('projectId') or current.get('storyboard')
        or current.get('step') not in ('structured', 'storyboarding')
        or current.get('partialStoryboardApproval') != session.get('partialStoryboardApproval')
        or input_fingerprint(current.get('contentText', ''), current.get('structure') or {}, current.get('config') or {}) != report['fingerprint']
        or run.get('runId') != report['run']['runId'] or run.get('fingerprint') != report['fingerprint']
        or run_is_live(run)):
        raise ValueError('Piloto alterado ou execução ativa; nada será substituído ou reiniciado.')
    return current, run


async def preview(database, session, batch, layout):
    report = await inspect(database, session)
    if report['run']['active']:
        raise ValueError('Execução ativa; aguarde sem aplicar correções.')
    await fresh(database, session, report)
    row = next((r for r in report['rows'] if r['batch'] == batch), None)
    if not row or row['status'] != 'received' or row.get('issue'):
        raise ValueError('Consulte um lote recebido, íntegro e ainda não promovido.')
    review = row.get('review') or {}
    entries = review.get('rows') or []
    if len(row['sourceIds']) != 1 or len(entries) != 1 or entries[0].get('type') != 'flashcard':
        raise ValueError('Somente o recurso flashcard isolado pode ser corrigido aqui.')
    original = entries[0].get('received')
    if not original or original.get('type') != 'flashcard' or original.get('id') != row['sourceIds'][0]:
        raise ValueError('ID ou tipo recebido incompatível; preserve a resposta original.')
    if len(json.dumps(layout, ensure_ascii=False)) > 20000:
        raise ValueError('Composição acima do limite de revisão.')
    clean = validate_layout(layout)
    if clean['kind'] != 'cards' or clean['title'] != original.get('title') or len(clean['items']) != 6:
        raise ValueError('Confirme exatamente seis cartões, com o mesmo título do recurso.')
    if len({c['front'] for c in clean['items']}) != 6:
        raise ValueError('As seis frentes precisam ser distintas.')
    elements = original.get('elements') or []
    if len(elements) != 1 or elements[0].get('type') != 'html':
        raise ValueError('Recurso composto ou protegido exige revisão separada.')
    raw = elements[0].get('htmlContent') or ''
    if not isinstance(raw, str) or len(raw) > 100000:
        raise ValueError('HTML recebido fora do limite seguro de inspeção.')
    soup = BeautifulSoup(raw, 'html.parser')
    front, back = soup.select('.front'), soup.select('.back')
    if len(front) != 1 or len(back) != 1 or clean['items'][0] != {
        'front': front[0].get_text(' ', strip=True), 'back': back[0].get_text(' ', strip=True)}:
        raise ValueError('O primeiro cartão precisa conservar integralmente a frente e o verso recebidos.')
    _, batches = planned_batches(normalized(session))
    taught = [s for group in batches[:batch - 1] for s in group if s.get('type') == 'content']
    provenance = []
    for card in clean['items'][1:]:
        source = next((s for s in taught if card['back'] in (s.get('sourceExcerpt') or '')), None)
        if not source or card['back'] not in session.get('contentText', ''):
            raise ValueError('Cada verso adicional precisa de trecho literal da fonte já contemplada antes deste recurso.')
        provenance.append({'slideId': source['id'], 'sourceRefs': source.get('sourceRefs', []), 'exactExcerpt': card['back']})
    corrected = copy.deepcopy(original)
    corrected.update(resourceLayout=clean, elements=[{'type': 'html', 'htmlContent': render_layout(clean)}])
    validate_saved([copy.deepcopy(corrected)], batches[batch - 1], session['config'].get('adaptiveAssessments') is True, session['config'])
    value = {'diagnosticRevision': report['revision'], 'fingerprint': report['fingerprint'], 'runId': report['run']['runId'],
             'batch': batch, 'key': row['key'], 'sourceIds': row['sourceIds'], 'responseDigest': row['responseDigest'],
             'savedSlides': report['savedSlides'], 'originalSlide': original, 'correctedSlide': corrected,
             'provenance': provenance, 'warning': 'O cartão recebido é preservado, não uma validação factual de exemplos ausentes na fonte.',
             'aiCalls': 0, 'applied': False, 'generated': False}
    value['revision'] = digest(value)
    return value


async def apply(database, session, batch, layout, revision, confirm):
    value = await preview(database, session, batch, layout)
    if not confirm or value['revision'] != revision:
        raise ValueError('Confira e confirme a proposta atual antes de salvar os seis cartões.')
    current, run = await fresh(database, session, {'fingerprint': value['fingerprint'], 'run': {'runId': value['runId']}})
    ident = value['key'] + ':approved-flashcards:' + revision
    proof = dict(sessionId=session['id'], ownerId=session['userId'], approvalId=session['partialStoryboardApproval']['id'],
                 fingerprint=value['fingerprint'], proposal=value, createdAt=datetime.now(timezone.utc).isoformat())
    await database.agent_storyboard_batches.update_one({'_id': ident}, {'$setOnInsert': proof}, upsert=True)
    stored = await database.agent_storyboard_batches.find_one({'_id': ident})
    if not stored or stored.get('proposal') != value:
        raise ValueError('Proposta existente diferente; nenhum registro foi sobrescrito.')
    await database.agent_storyboard_batches.update_one({'_id': value['key']}, {'$setOnInsert': {
        'sessionId': session['id'], 'cacheKey': run['cacheKey'], 'batch': batch, 'sourceIds': value['sourceIds'],
        'slides': [copy.deepcopy(value['correctedSlide'])], 'recoveredFrom': ident,
        'createdAt': datetime.now(timezone.utc).isoformat()}}, upsert=True)
    checkpoint = await database.agent_storyboard_batches.find_one({'_id': value['key'], 'sessionId': session['id']})
    if not checkpoint or checkpoint.get('slides') != [value['correctedSlide']]:
        raise ValueError('Checkpoint anterior preservado; não houve sobrescrita.')
    return {'applied': True, 'correctedResourceSlides': 1, 'cards': 6, 'preservedSlides': value['savedSlides'],
            'savedSlides': value['savedSlides'] + 1, 'aiCalls': 0, 'generated': False}


async def close_expired(database, session, revision, confirm):
    report = await inspect(database, session)
    if not confirm or report['revision'] != revision:
        raise ValueError('Confira e confirme o diagnóstico atual antes de encerrar o estado expirado.')
    current, run = await fresh(database, session, report)
    if run.get('phase') == 'expired_closed_without_generation':
        return {'closed': True, 'alreadyClosed': True, 'aiCalls': 0, 'generated': False}
    if run.get('status') != 'running' or current.get('storyboardRunId') != run['runId']:
        raise ValueError('Somente o estado running expirado do mesmo runId pode ser encerrado aqui.')
    ident = digest({'session': session['id'], 'run': run['runId'], 'revision': revision}) + ':expired-closure'
    stamp = datetime.now(timezone.utc)
    await database.agent_storyboard_batches.update_one({'_id': ident}, {'$setOnInsert': {
        'sessionId': session['id'], 'ownerId': session['userId'], 'fingerprint': report['fingerprint'],
        'runId': run['runId'], 'originalRun': copy.deepcopy(run), 'diagnosticRevision': revision,
        'approvalId': session['partialStoryboardApproval']['id'], 'createdAt': stamp.isoformat()}}, upsert=True)
    result = await database.agent_storyboard_runs.update_one({'_id': session['id'], 'runId': run['runId'],
        'fingerprint': run['fingerprint'], 'status': 'running', 'leaseUntil': run.get('leaseUntil')}, {'$set': {
        'status': 'interrupted', 'phase': 'expired_closed_without_generation', 'closedAt': stamp,
        'closureProofId': ident, 'updatedAt': stamp}})
    if result.matched_count != 1:
        raise ValueError('A execução mudou; nenhum estado novo foi substituído.')
    changed = await database.agent_sessions.update_one({'id': session['id'], 'userId': session['userId'],
        'storyboardRunId': run['runId'], 'structure': current['structure'], 'config': current['config'],
        'projectId': current.get('projectId'), 'storyboard': current.get('storyboard'),
        'partialStoryboardApproval': current['partialStoryboardApproval'], 'step': {'$in': ['structured', 'storyboarding']}}, {'$set': {
        'step': 'structured', 'storyboardProgress': None, 'updatedAt': stamp.isoformat(),
        'error': 'Execução expirada encerrada com segurança, sem retomar geração. Slides e respostas preservados; aprovação e reservas não foram reiniciadas.'}})
    if changed.matched_count != 1:
        raise ValueError('O estado expirado foi encerrado, mas a sessão mudou e foi preservada. Atualize o diagnóstico.')
    return {'closed': True, 'alreadyClosed': False, 'preservedSlides': report['savedSlides'], 'aiCalls': 0, 'generated': False}
