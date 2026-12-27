"""Keep completed avatar originals in the project's durable asset store."""
import asyncio
import os
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import aiofiles
import httpx

from services.asset_store import archived_avatar_filename, store_asset_async

MAX_BYTES = 100 * 1024 * 1024
_archive_gate = asyncio.Semaphore(1)


class VideoUnavailable(ValueError):
    pass


def trusted_download(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname or ''
        return (parts.scheme == 'https' and not parts.username and not parts.password
                and parts.port in (None, 443) and (
                    host.endswith(('.heygen.ai', '.heygen.com')) or (
                        host.startswith(('heygen-prod.', 'heygen-production.'))
                        and host.endswith('.amazonaws.com'))))
    except (AttributeError, ValueError):
        return False


async def download_original(client, source, target, max_bytes=MAX_BYTES):
    url = source
    for _ in range(4):
        if not url or not trusted_download(url):
            raise VideoUnavailable('A HeyGen não retornou um endereço de vídeo reconhecido.')
        async with client.stream('GET', url, follow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get('location', ''))
                continue
            if response.status_code != 200:
                raise VideoUnavailable(f'A HeyGen não disponibilizou o arquivo original (HTTP {response.status_code}).')
            size = response.headers.get('content-length', '')
            if size.isdigit() and int(size) > max_bytes:
                raise VideoUnavailable('O vídeo original excede 100 MB.')
            head = b''
            total = 0
            async with aiofiles.open(target, 'wb') as destination:
                async for block in response.aiter_bytes(64 * 1024):
                    total += len(block)
                    if total > max_bytes:
                        raise VideoUnavailable('O vídeo original excede 100 MB.')
                    head += block[:max(0, 64 - len(head))]
                    await destination.write(block)
            if total < 16 or (size.isdigit() and not response.headers.get('content-encoding') and int(size) != total):
                raise VideoUnavailable('O arquivo original foi recebido incompleto.')
            if head.startswith(b'\x1a\x45\xdf\xa3'):
                return '.webm'
            if head[4:8] == b'ftyp':
                return '.mp4'
            raise VideoUnavailable('A resposta da HeyGen não é um arquivo WebM ou MP4.')
    raise VideoUnavailable('A HeyGen redirecionou o download muitas vezes.')


def saved_url(project_id, filename):
    return f'/api/projects/{project_id}/assets/{filename}'


def exact_video_element(project, slide_id, job):
    urls = {u for u in (job.get('video_url'), job.get('archivedFromUrl'), job.get('libraryVideoUrl')) if u}
    matches = [e for slide in project.get('course', {}).get('slides', []) if slide.get('id') == slide_id
               for e in slide.get('elements', []) if e.get('id') and e.get('type') == 'video'
               and isinstance(e.get('src'), str) and (e['src'] in urls or
                    bool(job.get('libraryVideoUrl')) and e['src'].endswith(job['libraryVideoUrl']))]
    if len(matches) != 1:
        raise VideoUnavailable('Selecione o slide que já contém exatamente um vínculo com este vídeo. Nenhum elemento foi substituído.')
    return matches[0]


async def archive_original(db, project, row, project_dir, fetch_status, http_client):
    """Read the provider once for a fresh URL. Record only a verified durable copy."""
    project_id = project['id']
    query = {'_id': row['_id'], 'project_id': project_id, 'video_id': row['video_id'], 'status': 'completed'}
    async with _archive_gate:
        row = await db.heygen_videos.find_one(query)
        if not row:
            raise VideoUnavailable('O registro do vídeo não está mais disponível na biblioteca.')
        name = row.get('archiveFilename', '')
        if archived_avatar_filename(name) and await db.project_assets.find_one(
            {'project_id': project_id, 'filename': name, '$or': [{'data': {'$exists': True}}, {'gridfs_id': {'$exists': True}}]}, {'_id': 1}):
            return row

        data = await fetch_status(row['video_id'])
        if data.get('status') != 'completed' or not data.get('video_url'):
            raise VideoUnavailable('A HeyGen não disponibilizou o original desta geração.')
        assets = Path(project_dir) / project_id / 'assets'
        assets.mkdir(parents=True, exist_ok=True)
        file_id = uuid4().hex
        fd, temp_name = tempfile.mkstemp(dir=assets, prefix='heygen-transfer-', suffix='.part')
        os.close(fd)
        path = Path(temp_name)
        final = None
        persisted = False
        try:
            ext = await download_original(http_client, data['video_url'], path)
            final = assets / f'heygen-saved-{file_id}{ext}'
            path.replace(final)
            if not await store_asset_async(db, project_id, final.name, str(final)):
                raise VideoUnavailable('Não foi possível confirmar a cópia persistente. O vínculo do slide não foi alterado.')
            persisted = True
            fields = {'archiveFilename': final.name, 'libraryVideoUrl': saved_url(project_id, final.name),
                      'archivedFromUrl': row.get('archivedFromUrl') or row.get('video_url')}
            if trusted_download(data.get('thumbnail_url')):
                fields['thumbnail_url'] = data['thumbnail_url']
            updated = await db.heygen_videos.update_one({**query, 'archiveFilename': row.get('archiveFilename')}, {'$set': fields})
            if not updated.matched_count:
                raise VideoUnavailable('O registro mudou durante a recuperação. Atualize a biblioteca antes de tentar novamente.')
            return {**row, **fields}
        finally:
            path.unlink(missing_ok=True)
            if final and not persisted:
                final.unlink(missing_ok=True)


async def relink_element(db, project, slide_id, element, url, now):
    if element['src'] == url or urlsplit(element['src']).path == url:
        return
    match = {'id': element['id'], 'type': 'video', 'src': element['src']}
    write = await db.projects.update_one({
        'id': project['id'], 'companyId': project.get('companyId'),
        'course.slides': {'$elemMatch': {'id': slide_id, 'elements': {'$elemMatch': match}}},
    }, {'$set': {'course.slides.$[slide].elements.$[element].src': url, 'updatedAt': now}},
        array_filters=[{'slide.id': slide_id}, {f'element.{key}': value for key, value in match.items()}])
    if not write.matched_count:
        raise VideoUnavailable('A mídia foi salva, mas o slide mudou. Reabra o curso antes de reconectar o vínculo.')
