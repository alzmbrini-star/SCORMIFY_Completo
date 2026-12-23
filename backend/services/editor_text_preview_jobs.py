"""Recoverable Editor text previews, with one provider call per accepted request."""
import asyncio
import hashlib
import json
import logging
import time
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

logger = logging.getLogger('server')
_WORKERS = set()
_WAIT_LIMIT = 55
_STALE_AFTER = 95
_RETENTION = timedelta(hours=24)
_indexed = False


def owner_key(user):
    owner = user.get('user_id')
    if not owner:
        raise HTTPException(401, 'Entre novamente para consultar suas prévias.')
    return str(owner)


def selector(user, request_id):
    owner = owner_key(user)
    return {'_id': f'{owner}:{request_id}', 'owner': owner}


def public_status(doc):
    status = doc['state']
    result = {'requestId': doc['requestId'], 'state': status}
    if status == 'ready':
        result['content'] = doc['content']
    elif status == 'failed':
        result['detail'] = doc['detail']
    elif time.time() - doc['started'] > _STALE_AFTER:
        result.update(state='unconfirmed', detail='O servidor não confirmou o resultado deste pedido. Nenhuma nova geração foi iniciada.')
    return result


async def lookup(collection, request_id, user):
    record = await collection.find_one(selector(user, request_id))
    if not record:
        raise HTTPException(404, 'Este pedido ainda não foi encontrado ou expirou.')
    return public_status(record)


async def _execute(collection, key, request, generate):
    try:
        output = await asyncio.wait_for(generate(request, _user={'user_id': key['owner']}), timeout=_WAIT_LIMIT)
        text = output.get('content')
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(502, 'O serviço não devolveu texto utilizável.')
        final = {'state': 'ready', 'content': text}
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) and len(exc.detail) <= 350 else 'O serviço não concluiu a geração.'
        final = {'state': 'failed', 'detail': detail}
    except TimeoutError:
        final = {'state': 'failed', 'detail': 'Não foi possível confirmar a resposta do provedor a tempo. Nenhuma nova geração foi iniciada.'}
    except Exception as exc:
        logger.warning('Editor text preview worker failed: %s', type(exc).__name__)
        final = {'state': 'failed', 'detail': 'O serviço não concluiu o pedido de texto. Nenhuma nova geração foi iniciada.'}

    # Retry only the database receipt, never the provider call.
    for attempt in range(3):
        try:
            await asyncio.wait_for(collection.update_one({**key, 'state': 'pending'}, {'$set': final}), timeout=4)
            return
        except Exception as exc:
            logger.warning('Editor text preview receipt could not be saved: %s', type(exc).__name__)
            if attempt < 2:
                await asyncio.sleep(0.75 * (attempt + 1))


async def start(collection, request, user, generate):
    key = selector(user, request.requestId)
    fingerprint = hashlib.sha256(json.dumps(request.model_dump(exclude={'requestId'}), sort_keys=True).encode()).hexdigest()
    record = {'requestId': str(request.requestId), 'state': 'pending', 'started': time.time(),
              'expiresAt': datetime.now(timezone.utc) + _RETENTION, 'fingerprint': fingerprint, **key}
    global _indexed
    if not _indexed:
        # Set bounded retention before accepting any new request. No prompt or
        # slide context is written to Mongo; only the fingerprint and result.
        await collection.create_index('expiresAt', expireAfterSeconds=0)
        _indexed = True
    try:
        await collection.insert_one(record)
    except DuplicateKeyError:
        saved = await collection.find_one(key)
        if saved is None or saved['fingerprint'] != fingerprint:
            raise HTTPException(409, 'Este identificador já pertence a outro pedido.') from None
        return public_status(saved)
    worker = asyncio.create_task(_execute(collection, key, request, generate))
    _WORKERS.add(worker)
    worker.add_done_callback(_WORKERS.discard)
    return public_status(record)
