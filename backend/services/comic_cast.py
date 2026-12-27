"""Private, pre-generation HQ reference sheets. No model or course writes."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
from io import BytesIO
import re
from typing import Literal
from unicodedata import normalize
from uuid import uuid4

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import DuplicateKeyError

from services.agent_remaining_cost import money
from services.comic_course import Character, Options, digest
from services.editor_gemini_image import EDITOR_IMAGE_MODEL, EDITOR_IMAGE_SIZE

MAX_BYTES = 5 * 1024 * 1024
MAX_PHOTOS = 3
MAX_CAST = 6
RETENTION_DAYS = 14
FORMATS = {'PNG', 'JPEG', 'WEBP'}
STYLES = {'editorial': 'HQ editorial', 'cartoon': 'Cartum expressivo', 'line': 'Traço limpo'}
TARIFF_SOURCE = 'https://aistudio.google.com/docs/pricing#gemini-3-pro-image'
OUTPUT_USD = Decimal('0.1344')             # 1,120 image output tokens × US$ 120/M.
PHOTO_USD = Decimal('0.00112')             # 560 image input tokens × US$ 2/M.
TEXT_PROVISION_USD = Decimal('0.028')     # 2,000 input + 2,000 text/thinking tokens, not a technical cap.


class CastError(ValueError):
    """Validation errors safe to return without disclosing reference bytes."""


class CastConflict(CastError):
    """A concurrent edit superseded the current version."""


class CastPreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    characters: list[Character] = Field(min_length=2, max_length=MAX_CAST)
    style: Literal['editorial', 'cartoon', 'line'] = 'editorial'


def reference_key(name):
    name = normalize('NFKC', name).strip()
    if not name or len(name) > 60 or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise CastError('Informe um nome válido para o personagem antes de anexar fotos.')
    return re.sub(r'\s+', ' ', name).casefold()


def safe_photo(raw, photo_limit=MAX_BYTES):
    """Decode inert pixels, validate type/dimensions and strip metadata."""
    if not raw or len(raw) > photo_limit:
        raise CastError('Envie uma foto JPG, PNG ou WebP de até 5 MB.')
    try:
        with Image.open(BytesIO(raw), formats=list(FORMATS)) as image:
            width, height = image.size
            if (image.format not in FORMATS or getattr(image, 'is_animated', False)
                    or width * height > 16_000_000 or min(width, height) < 64):
                raise CastError('Use uma foto estática, com pelo menos 64 px por lado e até 16 megapixels.')
            image = ImageOps.exif_transpose(image).convert('RGB')
            image.thumbnail((768, 768), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, format='JPEG', quality=82)
            data = output.getvalue()
            if len(data) > 400_000:
                raise CastError('A foto ficou grande demais para a ficha. Escolha uma versão menor.')
            return {'id': uuid4().hex, 'data': data, 'width': image.width, 'height': image.height,
                    'digest': sha256(data).hexdigest()}
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise CastError('Arquivo inválido. Use uma foto JPG, PNG ou WebP.') from exc


def _scope(session):
    return {'_id': session['id'], 'ownerId': session['userId']}


async def read(collection, session, now=None):
    now = now or datetime.now(timezone.utc)
    return await collection.find_one({**_scope(session), 'expiresAt': {'$gt': now}})


def metadata(doc):
    return {'people': [{'name': p['name'],
                       'photos': [{k: photo[k] for k in ('id', 'width', 'height')} for photo in p['photos']]}
                       for p in (doc or {}).get('people', [])],
            'expiresAt': (doc or {}).get('expiresAt'), 'retentionDays': RETENTION_DAYS}


async def _store(collection, session, document, people, now):
    query = _scope(session)
    data = {**query, 'people': people, 'revision': uuid4().hex, 'expiresAt': now + timedelta(days=RETENTION_DAYS)}
    try:
        if document is None:
            # Replace owned expired revisions, or insert once. Another writer's
            # current revision and another owner's document can never match.
            result = await collection.replace_one({**query, 'expiresAt': {'$lte': now}}, data, upsert=True)
            if result.matched_count != 1 and result.upserted_id is None:
                raise CastConflict('A ficha mudou. Atualize a lista de fotos e tente novamente.')
        elif people:
            if (await collection.replace_one({**query, 'revision': document['revision']}, data)).matched_count != 1:
                raise CastConflict('A ficha mudou. Atualize a lista de fotos e tente novamente.')
        elif (await collection.delete_one({**query, 'revision': document['revision']})).deleted_count != 1:
            raise CastConflict('A ficha mudou. Atualize a lista de fotos e tente novamente.')
    except DuplicateKeyError as exc:
        raise CastConflict('A ficha mudou. Atualize a lista de fotos e tente novamente.') from exc
    return metadata(data if people else None)


async def add_photos(collection, session, name, new_photos, now=None):
    key = reference_key(name)
    if not 1 <= len(new_photos) <= MAX_PHOTOS:
        raise CastError('Envie de uma a três fotos por personagem.')
    now = now or datetime.now(timezone.utc)
    document = await read(collection, session, now)
    people = list((document or {}).get('people', []))
    old = next((p for p in people if p['key'] == key), None)
    existing = {photo['digest']: p['key'] for p in people for photo in p['photos']}
    additions = []
    for photo in new_photos:
        other = existing.get(photo['digest'])
        if other is not None and other != key:
            raise CastError('Uma dessas fotos já está ligada a outro personagem deste rascunho.')
        if other is None:
            additions.append(photo)
            existing[photo['digest']] = key
    if not additions:
        return metadata(document)
    combined = (old['photos'] if old else []) + additions
    if len(combined) > MAX_PHOTOS or (old is None and len(people) >= MAX_CAST):
        raise CastError('Limite de três fotos por personagem e seis fichas por rascunho. Remova uma foto antes de acrescentar outra.')
    if old is None:
        people.append({'name': name.strip(), 'key': key, 'photos': combined})
    else:
        people = [dict(p, photos=combined) if p['key'] == key else p for p in people]
    return await _store(collection, session, document, people, now)


async def remove_photo(collection, session, photo_id, now=None):
    now = now or datetime.now(timezone.utc)
    document = await read(collection, session, now)
    if not document:
        return metadata(None)
    people = [dict(p, photos=[f for f in p['photos'] if f['id'] != photo_id]) for p in document['people']]
    people = [p for p in people if p['photos']]
    if people == document['people']:
        return metadata(document)
    return await _store(collection, session, document, people, now)


def preview(document, request, exchange):
    cast = Options(characters=request.characters).characters
    keys = [reference_key(person.name) for person in cast]
    if len(set(keys)) != len(keys):
        raise CastError('Use nomes distintos para vincular cada ficha ao personagem correto.')
    stored = {p['key']: p['photos'] for p in (document or {}).get('people', [])}
    fx = money(exchange.get('rate')) if exchange.get('available') else None
    rows = []
    total_usd = Decimal(0)
    total_brl = Decimal(0)
    revision = digest({'cast': request.model_dump(), 'revision': (document or {}).get('revision')})
    for person, key in zip(cast, keys):
        photos = stored.get(key, [])
        usd = OUTPUT_USD + PHOTO_USD * len(photos) + TEXT_PROVISION_USD if photos else Decimal(0)
        brl = (usd * fx).quantize(Decimal('0.01'), rounding=ROUND_CEILING) if fx else None
        total_usd += usd
        if brl is not None:
            total_brl += brl
        quote_id = digest({'revision': revision, 'key': key, 'model': EDITOR_IMAGE_MODEL, 'size': EDITOR_IMAGE_SIZE,
                           'rate': float(fx), 'date': exchange.get('asOfDate'), 'brl': float(brl),
                           'usd':float(usd)}) if photos and brl is not None and not exchange.get('stale') else None
        rows.append({**person.model_dump(), 'photos': [{k: f[k] for k in ('id', 'width', 'height')} for f in photos],
                     'portraitCount': int(bool(photos)), 'estimatedUsd': float(usd), 'estimatedBrl': float(brl) if brl is not None else None,
                     'quoteId': quote_id})
    portrait_count = sum(row['portraitCount'] for row in rows)
    return {'characters': rows, 'style': STYLES[request.style], 'portraitCount': portrait_count, 'model': EDITOR_IMAGE_MODEL,
            'size': EDITOR_IMAGE_SIZE, 'source': TARIFF_SOURCE, 'exchange': exchange,
            'estimatedUsd': float(total_usd) if portrait_count else None,
            'estimatedBrl': float(total_brl) if fx and portrait_count else None,
            'referenceRevision': revision,
            'generated': False, 'aiCalls': 0}
