"""Explicit local HQ regrouping and same-ledger resume; never calls providers."""
import copy
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
from services.comic_course import digest
from services.storyboard_partial_diagnostic import inspect
from services.storyboard_partial_run import normalized
from services.storyboard_inventory import planned_batches, validate_saved
from services.storyboard_jobs import input_fingerprint, run_is_live


def split_saved_panel(slide, config):
    result = copy.deepcopy(slide)
    panels = (result.get('comicLesson') or {}).get('panels')
    if slide.get('type') != 'content' or not isinstance(panels, list) or len(panels) != 1:
        raise ValueError('Somente um quadro recebido com duas ou três falas pode ser redistribuído.')
    panel = panels[0]
    dialogues = panel.get('dialogues')
    if not isinstance(dialogues, list) or not 2 <= len(dialogues) <= 3:
        raise ValueError('Falas salvas insuficientes; nenhum conteúdo será inventado.')
    result['comicLesson']['panels'] = [dict(copy.deepcopy(panel), dialogues=[copy.deepcopy(d)]) for d in dialogues]
    validate_saved([copy.deepcopy(result)], [slide], config.get('adaptiveAssessments') is True, config)
    return result


async def correction_preview(database, session):
    report = await inspect(database, session)
    if report['run']['active'] or session.get('storyboard') or session.get('projectId'):
        raise ValueError('Aguarde a execução parar; não substitui curso ou Storyboard completo.')
    _, batches = planned_batches(normalized(session))
    corrections = []
    for row in report['rows']:
        if row['status'] == 'saved':
            continue
        if row['status'] != 'received' or row.get('issue') or not row.get('review'):
            if row['status'] != 'not_sent':
                raise ValueError('Há resposta conflitante, ausente após envio ou inválida; não corrigir automaticamente.')
            continue
        review = row['review']
        if review['missingSlides']:
            raise ValueError('Lote recebido incompleto; redistribuição não pode completar conteúdo.')
        changed = []
        merged = []
        for entry in review['rows']:
            original = entry.get('received')
            if entry['status'] == 'valid':
                merged.append(copy.deepcopy(original))
            elif entry['status'] == 'review' and original:
                fixed = split_saved_panel(original, session['config'])
                changed.append({'id': entry['id'], 'original': original, 'corrected': fixed})
                merged.append(fixed)
            else:
                raise ValueError('Não há resposta íntegra para este slide.')
        source = batches[row['batch'] - 1]
        if [s['id'] for s in merged] != row['sourceIds']:
            raise ValueError('IDs fora da ordem do lote original.')
        validate_saved(copy.deepcopy(merged), source, session['config'].get('adaptiveAssessments') is True, session['config'])
        if changed:
            corrections.append({'batch': row['batch'], 'key': row['key'], 'sourceIds': row['sourceIds'],
                                'responseDigest': row['responseDigest'], 'changes': changed, 'slides': merged})
    value = {'diagnosticRevision': report['revision'], 'fingerprint': report['fingerprint'],
             'savedSlides': report['savedSlides'], 'validReceivedSlides': report['recoverableSlides'],
             'corrections': corrections, 'aiCalls': 0, 'applied': False}
    value['revision'] = digest(value)
    return value


async def apply_correction(database, session, revision, confirm):
    value = await correction_preview(database, session)
    if not confirm or revision != value['revision'] or not value['corrections']:
        raise ValueError('Confira e confirme a prévia atual dos quadros antes de aplicar.')
    current = await database.agent_sessions.find_one({'id': session['id'], 'userId': session['userId']})
    run = await database.agent_storyboard_runs.find_one({'_id': session['id']}) or {}
    if (not current or current.get('storyboard') or current.get('projectId') or run_is_live(run)
        or current.get('partialStoryboardApproval') != session.get('partialStoryboardApproval')
        or input_fingerprint(current.get('contentText', ''), current.get('structure') or {}, current.get('config') or {}) != value['fingerprint']):
        raise ValueError('O piloto ou a execução mudou; nada será sobrescrito.')
    stamp = datetime.now(timezone.utc).isoformat()
    count = 0
    for correction in value['corrections']:
        ident = correction['key'] + ':approved-panel-split:' + value['revision']
        proof = dict(sessionId=session['id'], ownerId=session['userId'], approvalId=session['partialStoryboardApproval']['id'],
                     fingerprint=value['fingerprint'], previewRevision=value['revision'], correction=correction, createdAt=stamp)
        await database.agent_storyboard_batches.update_one({'_id': ident}, {'$setOnInsert': proof}, upsert=True)
        stored_proof = await database.agent_storyboard_batches.find_one({'_id': ident})
        if not stored_proof or stored_proof.get('correction') != correction:
            raise ValueError('Outra proposta já salva; nada foi sobrescrito.')
        await database.agent_storyboard_batches.update_one({'_id': correction['key']}, {'$setOnInsert': {
            'sessionId': session['id'], 'cacheKey': run['cacheKey'], 'batch': correction['batch'],
            'sourceIds': correction['sourceIds'], 'slides': copy.deepcopy(correction['slides']),
            'recoveredFrom': ident, 'createdAt': stamp}}, upsert=True)
        stored = await database.agent_storyboard_batches.find_one({'_id': correction['key'], 'sessionId': session['id']})
        if not stored or stored.get('slides') != correction['slides']:
            raise ValueError('Checkpoint existente preservado; correção não substituída.')
        count += len(correction['changes'])
    return {'correctedSlides': count, 'aiCalls': 0, 'applied': True, 'generated': False}


def previous_resume(session):
    """Append-only confirmation chain; the original single-use ticket stays intact."""
    first=session.get('partialStoryboardResume')
    history=session.get('partialStoryboardResumeHistory') or {}
    if first is None:
        if history:raise ValueError('Histórico de retomadas sem confirmação original.')
        return None
    if not isinstance(first,dict) or not isinstance(history,dict):raise ValueError('Histórico de retomadas inválido.')
    current=first;seen=set()
    while True:
        revision=current.get('revision')
        if not isinstance(revision,str) or len(revision)!=64 or revision in seen:raise ValueError('Confirmação anterior inválida; preserve o histórico.')
        seen.add(revision)
        children=[(key,v) for key,v in history.items() if isinstance(v,dict) and v.get('previousResumeRevision')==revision]
        if not children:break
        if len(children)!=1:raise ValueError('Histórico de retomadas conflitante.')
        key,current=children[0]
        if key!=current.get('revision'):raise ValueError('Identificador da retomada incompatível.')
    if len(seen)!=len(history)+1:raise ValueError('Histórico de retomadas desconectado.')
    return current


async def resume_preview(database, session):
    report = await inspect(database, session)
    approval = session['partialStoryboardApproval']
    if report['run']['active'] or session.get('storyboard') or session.get('projectId'):
        raise ValueError('Execução ativa ou curso pronto; nenhuma retomada autorizada.')
    previous=previous_resume(session)
    pending = [r for r in report['rows'] if r['status'] == 'not_sent']
    if not pending or any(r['status'] not in ('saved', 'not_sent') for r in report['rows']):
        raise ValueError('Conclua a revisão das respostas recebidas antes de retomar; não haverá reenvio.')
    if previous and (
        report['run']['status'] not in ('interrupted','failed')
        or previous.get('runId')!=report['run']['runId']
        or previous.get('approvalId')!=approval['id']
        or type(previous.get('reservedCalls')) is not int
        or approval.get('reservedCalls',0)<=previous['reservedCalls']
        or report['savedSlides']<=previous.get('savedSlides',report['savedSlides'])
        or not {r['batch'] for r in pending}<set(previous.get('missingBatches',[]))):
        raise ValueError('A retomada anterior não encerrou com avanço salvo comprovado; nenhum reenvio autorizado.')
    quote = approval['quote']
    operations = approval.get('operations', [])
    dispatches = approval.get('dispatches', [])
    if (len(set(operations)) != len(operations) or len(dispatches) != len(operations)
        or approval.get('reservedCalls') != len(operations)
        or sum(d['reservedMicroUsd'] for d in dispatches) != approval.get('reservedMicroUsd')):
        raise ValueError('Contadores e envios divergem; preserve o livro de reservas para revisão.')
    reserved_batches = {d['batch'] for d in dispatches}
    if any(r['batch'] in reserved_batches for r in pending):
        raise ValueError('Um lote faltante já foi enviado; reenvio bloqueado.')
    additional = 0
    calls = 0
    for row in pending:
        plan = next((p for p in quote['dispatchPlan'] if p['batch'] == row['batch']), None)
        ids_plan = next((p for p in approval['remainingPlan'] if p['batch'] == row['batch']), None)
        if (not plan or plan['maximumStages'] != 1 or not ids_plan or ids_plan['missingIds'] is not None
            or row['batch'] not in approval['missingBatches']):
            raise ValueError('Retomada revisada permite somente lotes integrais ainda não enviados, uma etapa de texto por lote.')
        calls += 1
        additional += plan['unitMicroUsd']
    fx = Decimal(str(quote['exchange']['rate']))
    total = Decimal(approval['reservedMicroUsd'] + additional) / 1000000 * fx
    if total > Decimal(approval['ceilingBrl']) or approval['reservedCalls'] + calls > quote['maximumCalls']:
        raise ValueError('O mesmo teto total não cobre os faltantes; nenhum envio iniciado.')
    rounded = lambda v: str(v.quantize(Decimal('.01'), rounding=ROUND_CEILING))
    value = {'diagnosticRevision': report['revision'], 'approvalId': approval['id'],
             'savedSlides': report['savedSlides'], 'missingSlides': sum(len(r['sourceIds']) for r in pending),
             'missingBatches': [r['batch'] for r in pending], 'maximumCalls': calls,
             'additionalBrl': rounded(Decimal(additional) / 1000000 * fx),
             'totalBrl': rounded(total), 'ceilingBrl': approval['ceilingBrl'],
             'reservedCalls': approval['reservedCalls'], 'reservedMicroUsd': approval['reservedMicroUsd'],
             'additionalMicroUsd': additional, 'generated': False}
    if previous:value['previousResumeRevision']=previous['revision']
    value['revision'] = digest(value)
    return value
