"""Explicit administrator reconciliation of legacy credit refusals; no generation."""
from copy import deepcopy
from decimal import Decimal, ROUND_FLOOR
from services.educational_film import media_keys, quote, revision, VIDEO_RATES
from services.film_worker import operation_signature


def operation_cost(board, key):
    if key == 'music': return Decimal(str(sum(s['duration'] for s in board['scenes']))) / 60 * Decimal('.20')
    kind, index = key.split('_'); scene = board['scenes'][int(index)]
    if kind == 'video': return Decimal(str(scene['duration'])) * Decimal(str(VIDEO_RATES[board['model']]))
    if kind == 'voice': return max(Decimal(len(scene['narration'])) * Decimal('.0001'), Decimal('.01'))
    raise ValueError('Operação não suportada nesta reconciliação.')


def reconcile_credit_rejection(film, key, request_id, actor, stamp):
    board = film['board']; ops = film.get('operations', {})
    if board.get('workflow') != 'runway_script' or film.get('status') != 'unknown':
        raise ValueError('Somente roteiros Runway com envio desconhecido podem ser reconciliados aqui.')
    if film['revision'] != revision(board) or film.get('storyboardApproval') != film['revision']:
        raise ValueError('A versão aprovada mudou. Não é seguro liberar o envio.')
    op = ops.get(key, {})
    if key not in media_keys(board) or not key.startswith('video_') or op.get('status') != 'unknown' or op.get('taskId') or op.get('url') or op.get('filename'):
        raise ValueError('A operação tem tarefa, resultado ou estado incompatível. Consulte a tarefa existente, sem reenviar.')
    if op.get('signature') != operation_signature(board, key):
        raise ValueError('A assinatura do envio não corresponde ao roteiro aprovado.')
    budget = film.get('budgetApproval') or {}
    if budget.get('revision') != film['revision'] or not budget.get('token'):
        raise ValueError('Não há orçamento original verificável para esta retomada.')
    total = Decimal(str(budget.get('ceilingUsd', 0)))
    previous = film.get('recoveryBudget')
    if previous: total = Decimal(str(previous['totalCeilingUsd']))
    if not total.is_finite() or not 0 < total <= 1000: raise ValueError('Limite original inválido.')
    consumed = Decimal(0)
    for other_key, other in ops.items():
        if other_key == key: continue
        if other.get('status') != 'ready':
            raise ValueError('Existe outra operação não concluída. Confira o provedor antes de retomar.')
        if other.get('signature') != operation_signature(board, other_key) or not other.get('filename') or not other.get('url'):
            raise ValueError('Mídia pronta sem compatibilidade comprovada.')
        consumed += operation_cost(board, other_key)
    remaining = (total-consumed).quantize(Decimal('.01'),rounding=ROUND_FLOOR)
    copied = deepcopy(film)
    copied['operations'][key].update(status='failed',rejection='INSUFFICIENT_CREDITS',noTaskAccepted=True,
        reconciliation={'requestId':str(request_id),'actorId':actor,'at':stamp,'source':'administrator_verified_runway_history','httpStatus':400})
    copied['status']='failed'
    if remaining < Decimal(str(quote(copied)['estimatedUsd'])):
        raise ValueError('O restante excede o teto original. Nenhuma geração será liberada.')
    return copied['operations'][key], {'totalCeilingUsd':float(total),'consumedUsd':float(consumed),
        'remainingCeilingUsd':float(remaining),'originalApprovalToken':budget['token'],'at':stamp}
