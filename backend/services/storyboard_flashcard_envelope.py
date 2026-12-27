"""Separate checkpoints for verified, complete resources from paid responses."""
import hashlib
from datetime import datetime, timezone

from services.comic_course import digest
from services.comic_generation import inspect_flashcard_envelope
from services.storyboard_jobs import input_fingerprint, run_is_live
from services.storyboard_received_timeline import inspect_timeline, render_timeline


async def bound_receipt(db, session, run, approval, fingerprint, batch_number, source, candidate, kind):
    if kind not in {'flashcard', 'timeline'}:
        raise ValueError('Tipo de recuperação não suportado.')
    receipt = candidate.get('response')
    ids = [slide.get('id') for slide in source]
    if (len(source) != 1 or source[0].get('type') != kind or candidate.get('sourceIds') != ids
            or session.get('step') != 'structured' or session.get('projectId') or session.get('storyboard')
            or not approval.get('consumedAt') or approval.get('ownerId') != session.get('userId')
            or approval.get('fingerprint') != fingerprint or run.get('fingerprint') != fingerprint
            or not run.get('cacheKey') or run_is_live(run) or candidate.get('comicRepair')
            or candidate.get('partialRecovery')):
        raise ValueError('Rascunho, execução ou resposta incompatível. Nenhum lote foi alterado.')
    operation = hashlib.sha256(f'{batch_number}:single-text-stage'.encode()).hexdigest()
    if operation not in approval.get('operations', []):
        raise ValueError('Não existe um envio autorizado para este lote. Nada foi recuperado.')
    match = {'_id': approval['id'] + ':' + operation, 'approvalId': approval['id'],
             'operation': operation, 'sessionId': session['id'], 'ownerId': session['userId']}
    dispatch = await db.agent_storyboard_dispatches.find_one(match, {'response': 1})
    if not dispatch or not isinstance(receipt, str) or dispatch.get('response') != receipt:
        raise ValueError('Não foi possível vincular o recurso à resposta original da etapa reservada. Nada foi recuperado.')
    return receipt


async def bound_preview(db, session, run, approval, fingerprint, batch_number, source, candidate, kind='flashcard'):
    receipt = await bound_receipt(db, session, run, approval, fingerprint, batch_number, source, candidate, kind)
    inspect = inspect_flashcard_envelope if kind == 'flashcard' else inspect_timeline
    preview = inspect(receipt, source[0], session.get('config') or {})
    preview_id = digest({'fingerprint': fingerprint, 'runId': run.get('runId'), 'cacheKey': run['cacheKey'],
                         'approvalId': approval['id'], 'candidate': candidate['_id'], 'original': digest(receipt),
                         'sourceIds': candidate['sourceIds'], 'preview': preview})
    return {**preview, 'previewId': preview_id}


async def load_checkpoint_source(db, session, owner, batch_number):
    from services.agent_language import normalize_structure_language
    from services.storyboard_inventory import planned_batches
    from services.storytelling import plan_storytelling

    if session.get('userId') != owner or session.get('step') != 'structured' or session.get('projectId') or session.get('storyboard'):
        raise ValueError('Somente o autor de um rascunho parado, sem curso vinculado, pode salvar esta revisão.')
    config = session.get('config') or {}
    approval = session.get('storyboardSpendApproval') or {}
    fingerprint = input_fingerprint(session.get('contentText', ''), session.get('structure') or {}, config)
    run = await db.agent_storyboard_runs.find_one({'_id': session['id']}) or {}
    _, batches = planned_batches(plan_storytelling(normalize_structure_language(session.get('structure') or {}, config), config))
    if not 1 <= batch_number <= len(batches) or not run.get('cacheKey'):
        raise ValueError('Lote ou cache desta versão não encontrado.')
    source = batches[batch_number - 1]
    key = hashlib.sha256(f"{session['id']}:{run['cacheKey']}:{batch_number}".encode()).hexdigest()
    candidate = await db.agent_storyboard_batches.find_one({'_id': key + ':candidate', 'sessionId': session['id']})
    if not candidate:
        raise ValueError('Resposta original não encontrada; nada foi gravado.')
    return config, approval, fingerprint, run, source, key, candidate


async def save_received_deck(db, session, owner, batch_number, revision, *, kind='flashcard', editorial_steps=None):
    from services.resource_layouts import prepare_resource_slide
    from services.storyboard_inventory import validate_saved
    from services.storyboard_timeline_editorial import editorial_view

    config, approval, fingerprint, run, source, key, candidate = await load_checkpoint_source(
        db, session, owner, batch_number)
    if editorial_steps is not None:
        if kind != 'timeline':
            raise ValueError('Somente linhas do tempo têm substituição editorial.')
        receipt = await bound_receipt(db, session, run, approval, fingerprint, batch_number, source, candidate, kind)
        view = editorial_view(receipt, source[0], config, editorial_steps, {
            'candidate': candidate['_id'], 'fingerprint': fingerprint, 'runId': run.get('runId'),
            'approvalId': approval['id'], 'ownerId': owner,
        })
        if revision is None:
            return view
    else:
        view = await bound_preview(db, session, run, approval, fingerprint, batch_number, source, candidate, kind)
    if view['previewId'] != revision:
        raise ValueError('A prévia mudou. Consulte de novo antes de salvar.')
    # Use a controlled renderer for either received or explicitly authored content.
    if kind == 'timeline':
        repaired = {**source[0], 'quizQuestions': [], 'elements': [{
            'type': 'html', 'interactiveType': 'timeline', 'htmlDisplayMode': 'page',
            'x': 0, 'y': 0, 'width': 1920, 'height': 820,
            'htmlContent': render_timeline(view['title'], view['timeline']),
        }]}
    else:
        repaired = prepare_resource_slide({**source[0], 'elements': [], 'quizQuestions': [], 'resourceLayout': view['deck']})
    validate_saved([repaired], source, config.get('adaptiveAssessments') is True, config)
    proof = {'previewId': revision, 'originalDigest': digest(candidate['response']), 'approvalId': approval['id'],
             'authorId': owner, 'format': view['format']}
    proof_field = 'editorialRecovery' if editorial_steps is not None else 'envelopeRecovery'

    def matches(doc):
        return (doc and doc.get('sessionId') == session['id'] and doc.get('sourceIds') == candidate['sourceIds']
                and doc.get('slides') == [repaired] and doc.get(proof_field) == proof)

    existing = await db.agent_storyboard_batches.find_one({'_id': key, 'sessionId': session['id']})
    if existing:
        if not matches(existing):
            raise ValueError('O lote já tem um checkpoint diferente; nada será sobrescrito.')
    else:
        current = await db.agent_sessions.find_one({'id': session['id'], 'userId': owner})
        live = await db.agent_storyboard_runs.find_one({'_id': session['id']}) or {}
        original = await db.agent_storyboard_batches.find_one({'_id': candidate['_id'], 'sessionId': session['id']})
        if (not current or current.get('projectId') or current.get('storyboard') or current.get('step') != 'structured'
                or current.get('storyboardSpendApproval') != approval or run_is_live(live)
                or live.get('runId') != run.get('runId') or live.get('cacheKey') != run.get('cacheKey')
                or input_fingerprint(current.get('contentText', ''), current.get('structure') or {}, current.get('config') or {}) != fingerprint
                or original != candidate):
            raise ValueError('O rascunho, a aprovação ou a resposta mudou. Nada foi gravado.')
        await db.agent_storyboard_batches.update_one({'_id': key}, {'$setOnInsert': {
            'sessionId': session['id'], 'batch': batch_number, 'cacheKey': run['cacheKey'],
            'sourceIds': candidate['sourceIds'], 'slides': [repaired], 'recoveredFrom': candidate['_id'],
            proof_field: proof, 'createdAt': datetime.now(timezone.utc)}}, upsert=True)
        if not matches(await db.agent_storyboard_batches.find_one({'_id': key, 'sessionId': session['id']})):
            raise ValueError('Outro checkpoint foi preservado. Nada foi sobrescrito.')
    amount = {'steps': len(view['timeline'])} if kind == 'timeline' else {'cards': len(view['deck']['items'])}
    return {'saved': True, **amount, 'alreadySaved': bool(existing),
            'originalPreserved': True, 'aiCalls': 0, 'generated': False, 'resumed': False}
