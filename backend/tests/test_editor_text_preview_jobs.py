import asyncio
import copy
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import HTTPException, Response
from pymongo.errors import DuplicateKeyError
import pytest

from routes import ai_gen
from services import editor_text_preview_jobs as jobs


class Receipts:
    def __init__(self):
        self.records = {}
        self.indexed = False
        self.fail_updates = 0

    async def create_index(self, field, *, expireAfterSeconds):
        assert field == 'expiresAt' and expireAfterSeconds == 0
        self.indexed = True

    async def insert_one(self, record):
        if record['_id'] in self.records:
            raise DuplicateKeyError('existing')
        self.records[record['_id']] = copy.deepcopy(record)

    async def find_one(self, key):
        record = self.records.get(key['_id'])
        return copy.deepcopy(record) if record and all(record[k] == v for k,v in key.items()) else None

    async def update_one(self, key, patch):
        if self.fail_updates:
            self.fail_updates -= 1
            raise TimeoutError('simulated DB issue')
        if await self.find_one(key):
            self.records[key['_id']].update(patch['$set'])


@pytest.fixture
def collection(monkeypatch):
    monkeypatch.setattr(jobs,'_indexed',False)
    return Receipts()


async def drain():
    await asyncio.gather(*tuple(jobs._WORKERS))


@pytest.mark.asyncio
async def test_disconnect_and_double_submit_recover_one_result_without_course_write(collection, monkeypatch):
    gate = asyncio.Event()
    calls = []
    async def paid(request, _user):
        calls.append((_user['user_id'], request.prompt))
        await gate.wait()
        return {'content':'<p>Prévia recuperada</p>'}

    monkeypatch.setattr(ai_gen,'db',SimpleNamespace(editor_text_preview_jobs=collection))
    monkeypatch.setattr(ai_gen,'generate_text_with_ai',paid)
    request=ai_gen.EditorTextPreviewRequest(requestId=uuid4(),prompt='Texto de teste',context='Contexto que não fica no banco')
    owner={'user_id':'one'}
    response=Response()
    first, second = await asyncio.gather(*[ai_gen.start_editor_text_preview(request,response,owner) for _ in range(2)])
    assert first == second == {'requestId':str(request.requestId),'state':'pending'}
    assert collection.indexed and response.headers['cache-control']=='no-store'
    saved = next(iter(collection.records.values()))
    assert all(secret not in str(saved) for secret in (request.prompt,request.context))
    with pytest.raises(HTTPException) as err:
        await ai_gen.read_editor_text_preview(request.requestId,Response(),{'user_id':'other'})
    assert err.value.status_code==404
    with pytest.raises(HTTPException) as err:
        await ai_gen.start_editor_text_preview(request.model_copy(update={'prompt':'Trocado'}),Response(),owner)
    assert err.value.status_code==409
    gate.set()
    await drain()
    result=await ai_gen.read_editor_text_preview(request.requestId,Response(),owner)
    assert result['content']=='<p>Prévia recuperada</p>' and result['state']=='ready'
    assert await ai_gen.start_editor_text_preview(request,Response(),owner)==result
    assert calls==[('one',request.prompt)]


@pytest.mark.asyncio
async def test_db_error_on_receipt_retries_storage_not_model(collection):
    collection.fail_updates=1
    request=ai_gen.EditorTextPreviewRequest(requestId=uuid4(),prompt='Texto de teste')
    paid=AsyncMock(return_value={'content':'<p>Já gerado</p>'})
    user={'user_id':'one'}
    await jobs.start(collection,request,user,paid)
    await drain()
    assert (await jobs.lookup(collection,request.requestId,user))['state']=='ready'
    paid.assert_awaited_once()


@pytest.mark.asyncio
async def test_stale_request_after_worker_loss_is_never_restarted(collection):
    request=ai_gen.EditorTextPreviewRequest(requestId=uuid4(),prompt='Texto de teste')
    user={'user_id':'one'}
    paid=AsyncMock(side_effect=HTTPException(504,'Tempo esgotado'))
    await jobs.start(collection,request,user,paid)
    await drain()
    record = next(iter(collection.records.values()))
    record.update(state='pending',started=time.time()-3600)  # durable receipt after process interruption
    assert (await jobs.lookup(collection,request.requestId,user))['state']=='unconfirmed'
    assert (await jobs.start(collection,request,user,paid))['state']=='unconfirmed'
    paid.assert_awaited_once()


@pytest.mark.asyncio
async def test_provider_error_retained_without_any_second_call(collection):
    request=ai_gen.EditorTextPreviewRequest(requestId=uuid4(),prompt='Texto de teste')
    user={'user_id':'one'}
    paid=AsyncMock(side_effect=HTTPException(503,'Limite de uso atingido.'))
    await jobs.start(collection,request,user,paid)
    await drain()
    result=await jobs.lookup(collection,request.requestId,user)
    assert result['state']=='failed' and result['detail']=='Limite de uso atingido.'
    assert await jobs.start(collection,request,user,paid)==result
    paid.assert_awaited_once()


def test_creator_guide_explains_previous_result_recovery():
    from services.creator_guide import search_topics,topics_for
    topics=topics_for({'role':'super_admin','permissions':{'agent':True}})
    tips=search_topics('Não foi possível receber a resposta do servidor ao gerar texto com IA no Editor',topics)
    assert any('Consultar resultado — sem gerar' in ' '.join(t['steps']) for t in tips)
