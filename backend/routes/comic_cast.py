"""Creator-only photo intake and quote for HQ. Never calls an image provider."""
import anyio
from fastapi import Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pymongo.errors import PyMongoError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from routes.auth import require_agent_access
from routes.deps import db
from services import comic_cast as cast
from services.film_exchange import usd_brl_reference

PRIVATE_HEADERS = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}
MAX_MULTIPART = cast.MAX_PHOTOS * cast.MAX_BYTES + 64 * 1024


class TooLarge(MultiPartException):
    pass


async def owned(session_id, user, *, preparing=False):
    owner = user.get('user_id')
    if not owner:
        raise HTTPException(401, 'Sua sessão expirou.')
    session = await db.agent_sessions.find_one({'id': session_id, 'userId': owner}, {
        '_id': 0, 'id': 1, 'userId': 1, 'projectId': 1, 'courseTaskId': 1, 'step': 1,
        'config.contentMode': 1, 'generationBudgetApproval.consumedAt': 1,
    })
    if not session:
        raise HTTPException(404, 'Rascunho não encontrado para este usuário.')
    if preparing and (session.get('projectId') or session.get('courseTaskId')
                      or session.get('step') in ('generating_course', 'generated')
                      or (session.get('generationBudgetApproval') or {}).get('consumedAt')
                      or (session.get('config') or {}).get('contentMode', 'create') != 'create'):
        raise HTTPException(409, 'Prepare as fotos apenas em um rascunho novo, antes de gerar o curso.')
    return session


async def bounded_stream(request, maximum, error):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > maximum:
            raise error
        yield chunk


def register(router):
    @router.get('/agent/sessions/{session_id}/comic-cast/photos')
    async def comic_cast_list(session_id: str, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        return JSONResponse(jsonable_encoder(cast.metadata(await cast.read(db.agent_comic_cast_photos, session))),
                            headers=PRIVATE_HEADERS)

    @router.post('/agent/sessions/{session_id}/comic-cast/photos')
    async def comic_cast_upload(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user, preparing=True)
        if not request.headers.get('content-type', '').lower().startswith('multipart/form-data'):
            raise HTTPException(415, 'Envie arquivos de foto no formulário.')
        length = request.headers.get('content-length', '')
        if length.isdecimal() and len(length) <= 12 and int(length) > MAX_MULTIPART:
            raise HTTPException(413, 'O conjunto de fotos excede o limite.')
        try:
            form = await MultiPartParser(
                request.headers, bounded_stream(request, MAX_MULTIPART, TooLarge('limite')),
                max_files=cast.MAX_PHOTOS, max_fields=2,
            ).parse()
        except TooLarge as exc:
            raise HTTPException(413, 'O conjunto de fotos excede o limite.') from exc
        except (MultiPartException, ValueError) as exc:
            raise HTTPException(422, 'Formulário inválido. Envie até três fotos por personagem.') from exc
        try:
            name, files = form.get('name'), form.getlist('photos')
            if not isinstance(name, str) or not 1 <= len(files) <= cast.MAX_PHOTOS or any(not isinstance(f, UploadFile) for f in files):
                raise cast.CastError('Selecione o personagem e até três arquivos de foto.')
            if form.get('permission') != 'yes':
                raise cast.CastError('Confirme que você tem autorização para usar as fotos como referência.')
            cast.reference_key(name)
            photos = [await anyio.to_thread.run_sync(cast.safe_photo, await f.read(cast.MAX_BYTES + 1)) for f in files]
            session = await owned(session_id, user, preparing=True)
            # Fail closed if this deployment cannot enforce automatic expiry.
            await db.agent_comic_cast_photos.create_index('expiresAt', expireAfterSeconds=0, background=True)
            result = await cast.add_photos(db.agent_comic_cast_photos, session, name, photos)
        except cast.CastConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except cast.CastError as exc:
            raise HTTPException(422, str(exc)) from exc
        except PyMongoError as exc:
            raise HTTPException(503, 'Não foi possível confirmar o armazenamento privado das fotos. Consulte a ficha antes de reenviar.') from exc
        finally:
            await form.close()
        return JSONResponse(jsonable_encoder(result), headers=PRIVATE_HEADERS)

    @router.get('/agent/sessions/{session_id}/comic-cast/photos/{photo_id}')
    async def comic_cast_photo(session_id: str, photo_id: str, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        document = await cast.read(db.agent_comic_cast_photos, session)
        for person in (document or {}).get('people', []):
            for photo in person['photos']:
                if photo['id'] == photo_id:
                    return Response(photo['data'], media_type='image/jpeg', headers=PRIVATE_HEADERS)
        raise HTTPException(404, 'Foto de referência não encontrada.')

    @router.delete('/agent/sessions/{session_id}/comic-cast/photos/{photo_id}')
    async def comic_cast_delete(session_id: str, photo_id: str, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user)
        try:
            result = await cast.remove_photo(db.agent_comic_cast_photos, session, photo_id)
        except cast.CastConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        return JSONResponse(jsonable_encoder(result), headers=PRIVATE_HEADERS)

    @router.post('/agent/sessions/{session_id}/comic-cast/preview')
    async def comic_cast_preview(session_id: str, request: Request, user: dict = Depends(require_agent_access)):
        session = await owned(session_id, user, preparing=True)
        document = await cast.read(db.agent_comic_cast_photos, session)
        try:
            body = bytearray()
            async for chunk in bounded_stream(request, 24_000, TooLarge('limite')):
                body.extend(chunk)
            proposal = cast.CastPreviewRequest.model_validate_json(body)
            result = cast.preview(document, proposal, await usd_brl_reference())
        except TooLarge as exc:
            raise HTTPException(413, 'Ficha muito extensa.') from exc
        except cast.CastError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, 'Confira os nomes, papéis, aparência e estilo dos personagens.') from exc
        return JSONResponse(result, headers=PRIVATE_HEADERS)
