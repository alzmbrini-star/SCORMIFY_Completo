"""Owner-scoped, single-attempt character portraits and reviewed panel references."""
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO

import anyio
from PIL import Image
from pymongo.errors import DuplicateKeyError

from services import comic_cast as cast, comic_course as comic
from services.agent_remaining_cost import money
from services.editor_gemini_image import EDITOR_IMAGE_MODEL, EDITOR_IMAGE_SIZE, generate_editor_image

PANEL_KIND = 'comic_panel_image'
PANEL_RATE_USD = cast.OUTPUT_USD + 3 * cast.PHOTO_USD + cast.TEXT_PROVISION_USD
STYLES = {'editorial': 'editorial training comic, expressive but respectful',
          'cartoon': 'expressive cartoon comic with clear shapes and warm colors',
          'line': 'clean-line comic with flat colors and consistent contours'}


def scope(session):
    return {'sessionId': session['id'], 'ownerId': session['userId']}


def now():
    return datetime.now(timezone.utc)


def person_photos(document, name):
    key = cast.reference_key(name)
    return next((p['photos'] for p in (document or {}).get('people', []) if p['key'] == key), [])


def operation_id(session, character, style, photos):
    return comic.digest({**scope(session), 'character': character, 'style': style,
                         'model': EDITOR_IMAGE_MODEL, 'size': EDITOR_IMAGE_SIZE,
                         'references': sorted(p['digest'] for p in photos)})


def public_status(doc, session):
    used = {v['id'] for v in session.get('comicPortraits') or []}
    state = doc['status']
    started = doc.get('startedAt')
    if state == 'sending' and started and datetime.fromisoformat(started) < now() - timedelta(minutes=5):
        state = 'unconfirmed'
    return {'id': doc['_id'], 'character': doc['character'], 'style': cast.STYLES[doc['style']],
            'estimatedBrl': doc['estimatedBrl'], 'status': state, 'inUse': doc['_id'] in used}


async def remaining_quote(collection, session, document, proposal, result):
    """Keep a reserved/ready portrait out of a new estimate for the same inputs."""
    for row in result['characters']:
        if not row['portraitCount']:
            continue
        character = {k: row[k] for k in ('name', 'role', 'appearance')}
        ident = operation_id(session, character, proposal.style, person_photos(document, row['name']))
        if existing := await collection.find_one({'_id': ident, **scope(session)}, {'data': 0}):
            row.update(existingPortrait=public_status(existing, session), portraitCount=0, quoteId=None,
                       estimatedUsd=0, estimatedBrl=0)
    pending = [r for r in result['characters'] if r['portraitCount']]
    result['portraitCount'] = len(pending)
    result['estimatedUsd'] = float(sum(Decimal(str(r['estimatedUsd'])) for r in pending)) if pending else None
    result['estimatedBrl'] = (float(sum(Decimal(str(r['estimatedBrl'])) for r in pending))
                              if pending and all(r['estimatedBrl'] is not None for r in pending) else None)
    return result


async def approve(collection, session, document, proposal, exchange, name, quote_id, ceiling, consent):
    if consent is not True:
        raise cast.CastError('Confirme separadamente o orçamento e a autorização de envio das fotos ao Gemini.')
    quote = cast.preview(document, proposal, exchange)
    row = next((item for item in quote['characters'] if item['name'] == name), None)
    budget = money(ceiling)
    if not row or not row['quoteId'] or row['quoteId'] != quote_id:
        raise cast.CastConflict('Fotos, ficha ou orçamento mudaram. Prepare uma nova prévia.')
    if budget is None or budget < money(row['estimatedBrl']):
        raise cast.CastError('O limite informado não cobre a estimativa desta caricatura.')
    character = {k: row[k] for k in ('name', 'role', 'appearance')}
    photos = person_photos(document, name)
    ident = operation_id(session, character, proposal.style, photos)
    spec = {'_id': ident, **scope(session), 'character': character, 'style': proposal.style,
            'status': 'approved', 'approvedAt': now().isoformat(), 'estimatedBrl': row['estimatedBrl'],
            'ceilingBrl': float(budget), 'quotedRate': exchange['rate'], 'quotedDate': exchange['asOfDate']}
    try:
        await collection.insert_one(spec)
    except DuplicateKeyError:
        spec = await collection.find_one({'_id': ident, **scope(session)})
        if not spec:
            raise cast.CastConflict('Não foi possível confirmar esta aprovação.')
    return public_status(spec, session)


async def reserve(collection, session, document, operation):
    doc = await collection.find_one({'_id': operation, **scope(session)})
    if not doc:
        raise cast.CastError('Aprovação não encontrada para este rascunho.')
    if doc['status'] != 'approved':
        return public_status(doc, session), None
    if not (os.environ.get('GEMINI_API_KEY') or '').strip():
        raise cast.CastError('A integração de imagens Gemini não está configurada. Nenhuma tentativa foi consumida.')
    photos = person_photos(document, doc['character']['name'])
    if not photos or operation != operation_id(session, doc['character'], doc['style'], photos):
        raise cast.CastConflict('As fotos autorizadas mudaram ou expiraram. Não será feito nenhum envio.')
    claimed = await collection.update_one({'_id': operation, **scope(session), 'status': 'approved'},
                                         {'$set': {'status': 'sending', 'startedAt': now().isoformat()}})
    if not claimed.matched_count:
        current = await collection.find_one({'_id': operation, **scope(session)})
        return public_status(current, session), None
    return public_status({**doc, 'status': 'sending'}, session), (doc, [photo['data'] for photo in photos])


async def render_portrait(collection, doc, photos):
    query = {'_id': doc['_id'], 'sessionId': doc['sessionId'], 'ownerId': doc['ownerId'], 'status': 'sending'}
    prompt = ('Crie uma caricatura de ombros e rosto de uma única pessoa para um quadrinho didático. '
              'As imagens enviadas pertencem à mesma pessoa. Use traços reconhecíveis com delicadeza, fundo neutro e sem '
              'texto, balões, logotipos ou outros personagens. Não faça um retrato fotográfico. '
              f'Estilo: {STYLES[doc["style"]]}. Aparência recorrente: {doc["character"]["appearance"]}.')
    try:
        raw = await generate_editor_image(prompt, references=[
            ('Foto de referência da mesma pessoa.', p) for p in photos])
        clean = await anyio.to_thread.run_sync(cast.safe_photo, raw)
        await collection.update_one(query, {'$set': {'status': 'ready', 'data': clean['data'],
                                                     'digest': clean['digest'], 'finishedAt': now().isoformat()}})
    except Exception:
        # An ambiguous transmission remains consumed. No fallback, retries or
        # provider exception bodies (which may contain photos) in logs or UI.
        await collection.update_one(query, {'$set': {'status': 'unconfirmed', 'finishedAt': now().isoformat()}})


def bindings(session):
    config = session.get('config') or {}
    if not comic.enabled(config) or not session.get('comicPortraits'):
        return {}
    characters = {p.name: p.model_dump() for p in comic.options(config).characters}
    result = {}
    for item in session['comicPortraits']:
        name = item['character']['name']
        if name not in characters:
            continue
        if item['character'] != characters[name]:
            raise ValueError('A ficha HQ mudou. Revise ou desative a caricatura vinculada antes de orçar os quadros.')
        result[name] = item
    return result


def panel_names(panel, references):
    selected = panel.get('imageCharacters') or [line['speaker'] for line in panel['dialogues']]
    return tuple(dict.fromkeys(name for name in selected if name in references))


def panel_rate(environ):
    if not (environ.get('GEMINI_API_KEY') or '').strip():
        return None
    return {'model': EDITOR_IMAGE_MODEL, 'size': EDITOR_IMAGE_SIZE, 'unitUsd': float(PANEL_RATE_USD),
            'source': cast.TARIFF_SOURCE, 'checkedAt': '2026-12-27',
            'basis': 'Um quadro Gemini 1K, até três caricaturas aprovadas como entrada e provisão de texto/raciocínio. '
                     'O retrato já aprovado é reutilizado; a nova ilustração do quadro tem custo separado.'}


async def load_bindings(collection, session):
    result = {}
    for name, item in bindings(session).items():
        doc = await collection.find_one({'_id': item['id'], **scope(session), 'status': 'ready', 'digest': item['digest']})
        if not doc or not doc.get('data') or sha256(doc['data']).hexdigest() != item['digest']:
            raise ValueError('Caricatura aprovada não localizada. Confira as fichas antes de enviar os quadros.')
        result[name] = doc['data']
    return result


def _png(raw):
    with Image.open(BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP']) as img:
        if img.width * img.height > 16_000_000 or getattr(img, 'is_animated', False):
            raise ValueError('A ilustração retornada é inválida.')
        target = BytesIO()
        img.convert('RGB').save(target, format='PNG')
        return target.getvalue()


async def render_panel(prompt, names, artworks, paid_plan, operation):
    if not names or len(names) > 3 or paid_plan is None or paid_plan.recovering:
        raise ValueError('Quadro com caricaturas exige orçamento aprovado e execução original.')
    rate = paid_plan.approval['quote']['pricing'].get(PANEL_KIND) or {}
    if (rate.get('model'), rate.get('size'), money(rate.get('unitUsd'))) != (EDITOR_IMAGE_MODEL, EDITOR_IMAGE_SIZE, PANEL_RATE_USD):
        raise ValueError('A tarifa da ilustração com referência mudou; nenhum pedido foi enviado.')
    refs = [(f'Caricatura aprovada do personagem {name}; preserve o rosto estilizado e não troque identidades.',
             artworks[name]) for name in names]
    # Check local inputs before recording a potentially billable send.
    if (not (os.environ.get('GEMINI_API_KEY') or '').strip()
            or any(not isinstance(data, bytes) or not data.startswith(b'\xff\xd8') or len(data)>400_000 for _, data in refs)):
        raise ValueError('Integração ou caricatura inválida; nenhum pedido foi enviado.')
    if len(prompt) > 3800:
        raise ValueError('Descrição do quadro acima da provisão; revise antes de enviar.')
    paid_plan.reserve(PANEL_KIND, operation=operation)
    try:
        raw = await generate_editor_image(prompt + '\nUse as caricaturas identificadas como referência de identidade, '
                                           'sem copiar a pose. Não acrescente texto ao quadro.',
                                           references=refs, aspect_ratio='3:2')
        return await anyio.to_thread.run_sync(_png, raw)
    except Exception:
        paid_plan.blocked = True
        raise ValueError('Quadro com referência não confirmado; a tentativa não será repetida.') from None
