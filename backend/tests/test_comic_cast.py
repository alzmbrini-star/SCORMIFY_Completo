import copy
from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import APIRouter, FastAPI, Request
from PIL import Image
from pymongo.errors import DuplicateKeyError
from pymongo.errors import OperationFailure

from services import comic_cast as cast


def photo(color, fmt='JPEG'):
    image = Image.new('RGB', (130, 180), color)
    exif = image.getexif()
    exif[315] = 'this metadata must not survive'
    output = BytesIO()
    image.save(output, format=fmt, exif=exif)
    return output.getvalue()


def characters():
    return [
        {'name':'Ana', 'role':'Facilitadora', 'appearance':'Camisa azul'},
        {'name':'Beto', 'role':'Participante', 'appearance':'Camisa verde'},
    ]


def test_photo_is_sanitized_and_fake_and_oversized_files_are_rejected():
    original = photo('red')
    cleaned = cast.safe_photo(original)
    assert original != cleaned['data']
    with Image.open(BytesIO(cleaned['data'])) as result:
        assert result.format == 'JPEG' and not result.getexif()
        assert result.size == (130, 180)
    with pytest.raises(cast.CastError):
        cast.safe_photo(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
    with pytest.raises(cast.CastError):
        cast.safe_photo(original, photo_limit=4)


class Photos:
    """In-memory atomic matches; the real collection is distinct from projects."""
    def __init__(self):
        self.rows = {}
        self.create_index = AsyncMock()

    def match(self, row, query):
        return bool(row and all(
            value['$gt'] < row[key] if isinstance(value, dict) and '$gt' in value else
            value['$lte'] >= row[key] if isinstance(value, dict) and '$lte' in value else
            row.get(key) == value for key, value in query.items()))

    async def find_one(self, query):
        row = self.rows.get(query['_id'])
        return copy.deepcopy(row) if self.match(row, query) else None

    async def replace_one(self, query, value, upsert=False):
        hit = self.match(self.rows.get(query['_id']), query)
        if hit or (upsert and query['_id'] not in self.rows):
            self.rows[value['_id']] = copy.deepcopy(value)
            return SimpleNamespace(matched_count=int(hit), upserted_id=None if hit else value['_id'])
        if upsert:
            raise DuplicateKeyError('duplicate')
        return SimpleNamespace(matched_count=0, upserted_id=None)

    async def delete_one(self, query):
        hit = self.match(self.rows.get(query['_id']), query)
        if hit:
            del self.rows[query['_id']]
        return SimpleNamespace(deleted_count=int(hit))


@pytest.mark.asyncio
async def test_refs_are_private_deduplicated_and_expire():
    collection = Photos()
    session = {'id':'my-draft','userId':'alice'}
    other = {'id':'my-draft','userId':'somebody'}
    now = datetime.now(timezone.utc)
    first, second = cast.safe_photo(photo('red')), cast.safe_photo(photo('green'))
    meta = await cast.add_photos(collection, session, 'Ana', [first, second], now)
    assert len(meta['people'][0]['photos']) == 2 and 'digest' not in str(meta) and 'data' not in str(meta)
    initial = copy.deepcopy(collection.rows)
    assert await cast.add_photos(collection, session, 'Ana', [cast.safe_photo(photo('red'))], now) == meta
    assert collection.rows == initial
    assert await cast.read(collection, other, now) is None
    with pytest.raises(cast.CastConflict):
        await cast.add_photos(collection, other, 'Ana', [first], now)
    with pytest.raises(cast.CastError, match='outro personagem'):
        await cast.add_photos(collection, session, 'Beto', [second], now)
    with pytest.raises(cast.CastError, match='Limite'):
        await cast.add_photos(collection, session, 'Ana', [cast.safe_photo(photo('blue')), cast.safe_photo(photo('black'))], now)
    assert await cast.read(collection, session, now + timedelta(days=14)) is None
    replacement = await cast.add_photos(collection, session, 'Beto', [second], now + timedelta(days=15))
    assert replacement['people'][0]['name'] == 'Beto'
    assert (await cast.remove_photo(collection, session, second['id'], now + timedelta(days=15)))['people'] == []
    assert not collection.rows


@pytest.mark.asyncio
async def test_authenticated_routing_keeps_files_and_quote_out_of_the_course(monkeypatch):
    from routes import comic_cast as route
    from routes.auth import require_agent_access
    source = {'id':'draft-1','userId':'alice','step':'analyzed','config':{'contentMode':'create'},
              'storyboard':{'slides':[{'title':'Original'}]}}
    sessions = SimpleNamespace(
        find_one=AsyncMock(side_effect=lambda query, projection: copy.deepcopy(source)
                           if query == {'id':source['id'],'userId':source['userId']} else None),
        update_one=AsyncMock(side_effect=AssertionError('Must never write a draft or course')),
    )
    photos = Photos()
    monkeypatch.setattr(route, 'db', SimpleNamespace(agent_sessions=sessions, agent_comic_cast_photos=photos,
                                                     agent_comic_portraits=SimpleNamespace(find_one=AsyncMock(return_value=None))))
    fx = AsyncMock(return_value={'available':True,'rate':5.0,'asOfDate':'2026-12-22','source':'BCB'})
    monkeypatch.setattr(route, 'usd_brl_reference', fx)
    app = FastAPI()
    router = APIRouter(prefix='/api')
    route.register(router)
    app.include_router(router)

    async def current_user(request: Request):
        return {'user_id':request.headers.get('X-Test-Owner', 'alice')}
    app.dependency_overrides[require_agent_access] = current_user
    root = '/api/agent/sessions/draft-1/comic-cast'
    original = copy.deepcopy(source)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        files = [('photos', ('a.jpg', photo('blue'), 'image/jpeg')),
                 ('photos', ('b.jpg', photo('white'), 'image/jpeg'))]
        denied = await client.post(root + '/photos', data={'name':'Ana'}, files=files)
        assert denied.status_code == 422 and not photos.rows
        wrong_owner = await client.post(root + '/photos', data={'name':'Ana','permission':'yes'}, files=files,
                                       headers={'X-Test-Owner':'bob'})
        assert wrong_owner.status_code == 404
        photos.create_index.side_effect = OperationFailure('permission denied')
        no_ttl = await client.post(root + '/photos', data={'name':'Ana','permission':'yes'}, files=files)
        assert no_ttl.status_code == 503 and not photos.rows
        photos.create_index.side_effect = None
        added = await client.post(root + '/photos', data={'name':'Ana','permission':'yes'}, files=files)
        assert added.status_code == 200
        meta = added.json()
        assert len(meta['people'][0]['photos']) == 2
        photo_id = meta['people'][0]['photos'][0]['id']
        assert 'no-store' in added.headers['cache-control']
        photos.create_index.assert_awaited_with('expiresAt', expireAfterSeconds=0, background=True)
        link = root + '/photos/' + photo_id
        assert (await client.get(link, headers={'X-Test-Owner':'bob'})).status_code == 404
        assert (await client.get(link)).headers['content-type'] == 'image/jpeg'
        assert 'data' not in meta['people'][0]['photos'][0]
        assert not fx.await_count  # even an upload checks no tariff/provider
        got = await client.post(root + '/preview', json={'characters':characters(),'style':'line'})
        assert got.status_code == 200, got.text
        result = got.json()
        assert result['estimatedBrl'] == 0.83 and result['aiCalls'] == 0 and not result['generated']
        assert result['portraitCount'] == 1 and result['characters'][1]['portraitCount'] == 0
        assert result['estimatedUsd'] == .16464 and result['style'] == 'Traço limpo'
        assert 'no-store' in got.headers['cache-control']
        fx.return_value = {'available':False,'notice':'Cotação indisponível.'}
        unavailable = await client.post(root + '/preview', json={'characters':characters()})
        assert unavailable.json()['estimatedBrl'] is None and unavailable.json()['estimatedUsd'] > 0
        assert (await client.delete(link)).status_code == 200
        assert (await client.get(link)).status_code == 404
        remaining = await client.get(root + '/photos')
        assert len(remaining.json()['people'][0]['photos']) == 1
        assert source == original and sessions.update_one.await_count == 0
        source['projectId'] = 'existing-course'
        assert (await client.post(root + '/photos', data={'name':'Ana','permission':'yes'},files=files)).status_code == 409
        assert (await client.post(root + '/preview', json={'characters':characters()})).status_code == 409


def test_creator_tutor_documents_permission_and_preparation_only():
    from services.creator_guide import search_topics, topics_for
    user = {'role':'super_admin','permissions':{'agent':True}}
    found = search_topics('Como anexar fotos de pessoa real referência para orçamento de caricatura da HQ?', topics_for(user))
    entry = next(x for x in found if x['id'] == 'agent-comic-cast')
    text = ' '.join(entry['steps'])
    for term in ('Preparar prévia e orçamento — sem gerar', 'autorização', 'não produz caricaturas', 'HTML ou no SCORM',
                 'Gerar caricatura — única tentativa', 'Aprovar caricatura para os quadros'):
        assert term in text
