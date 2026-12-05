"""Bounded provider diagnostics and recovery planning; never submits media."""
import re
from datetime import datetime, timezone


def task_diagnostic(data):
    # Never retain provider messages, URLs, prompts, credentials or arbitrary bodies.
    status = data.get('status')
    status = status if status in ('FAILED','CANCELLED','SUCCEEDED','PENDING','RUNNING','THROTTLED') else 'UNKNOWN'
    code = data.get('failureCode')
    code = code if isinstance(code,str) and re.fullmatch(r'[A-Z][A-Z0-9_.]{0,95}',code) else None
    reason = 'O provedor não informou um código de falha reconhecido. Consulte o suporte com o ID da tarefa.'
    if code:
        reason = 'Código retornado pelo provedor: '+code+'. O código não comprova cobrança ou estorno.'
    if status not in ('FAILED','CANCELLED'):
        reason = 'A tarefa não está confirmada como falha no provedor. Não envie outra geração.'
    return {'provider':'Runway','status':status,'code':code,'reason':reason,
            'checkedAt':datetime.now(timezone.utc).isoformat()}


def recovery_plan(film):
    from services.educational_film import media_keys,quote,revision
    from services.film_worker import operation_signature
    if film.get('status') not in ('failed','storyboard_approved'):
        raise ValueError('Prepare a recuperação somente de uma produção interrompida, sem execução ativa.')
    if film.get('storyboardApproval')!=revision(film['board']):
        raise ValueError('Revise e aprove o storyboard atual antes de preparar a recuperação.')
    ops=film.get('operations',{})
    if any(o.get('status') in ('sending','unknown','submitted') for o in ops.values()):
        raise ValueError('Há envio não confirmado ou tarefa pendente. Consulte a mesma tarefa; nenhuma nova geração será autorizada.')
    ready=[]
    for key in media_keys(film['board']):
        op=ops.get(key,{})
        if op.get('status')=='ready':
            if op.get('signature')!=operation_signature(film['board'],key) or not op.get('filename') or not op.get('url'):
                raise ValueError('Há mídia pronta sem compatibilidade comprovada. Revise o filme antes de continuar.')
            ready.append(key)
        elif op.get('status')=='failed' and op.get('taskId'):
            diagnostic=op.get('diagnostic') or {}
            if diagnostic.get('status') not in ('FAILED','CANCELLED'):
                raise ValueError('Consulte o diagnóstico da tarefa que falhou antes de preparar a recuperação.')
    return {'revision':film['revision'],'readyCount':len(ready),'readyKeys':ready,
            'remainingKeys':[k for k in media_keys(film['board']) if k not in ready],
            'quoteId':quote(film)['id'],'preparedAt':datetime.now(timezone.utc).isoformat(),
            'notice':'Mídias prontas compatíveis preservadas. Novo orçamento obrigatório; preparar não aprova nem gera mídias.'}
