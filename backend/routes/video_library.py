"""Unified, authenticated generated-video catalog. Listing never starts paid jobs."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from routes.auth import require_auth, has_role, has_any_role
from routes.deps import db

router = APIRouter(tags=['Video Library'])


def project_scope(user):
    if has_role(user, 'super_admin'):
        return {}
    return {'companyId': user['companyId']} if user.get('companyId') else {'id': {'$in': []}}


def normalize(provider, row, project=None):
    if provider == 'eleven_music':
        spec=row.get('spec',{})
        return {'library_id':'eleven_music:'+row['id'],'video_id':row['id'],'provider':provider,
                'media_type':'audio','title':spec.get('title') or 'Música educativa',
                'status':'completed','video_url':None,'audio_url':row.get('audioUrl'),
                'duration':spec.get('duration'),'script':spec.get('theme'),'created_at':row.get('createdAt',''),
                'music':True,'narrated':False,'music_mode':spec.get('mode'),
                'can_delete':False,'can_refresh':False}
    identifier = str((row.get('id') if provider == 'runway' else None) or row.get('video_id') or row.get('taskId') or row.get('id') or row.get('slideId') or '')
    created = row.get('created_at') or row.get('createdAt') or row.get('submittedAt') or ''
    created = created.isoformat() if hasattr(created, 'isoformat') else str(created)
    url = row.get('libraryVideoUrl') or row.get('video_url') or row.get('videoUrl')
    state = row.get('status', 'processing')
    if state == 'succeeded' and url:
        state = 'completed'
    return {'library_id': provider + ':' + identifier, 'video_id': identifier, 'provider': provider,'media_type':'video',
            'title': row.get('title') or row.get('prompt', '')[:100] or 'Vídeo ' + provider,
            'status': state, 'video_url': url, 'thumbnail_url': row.get('thumbnail_url'),
            'duration': row.get('durationActual') or row.get('duration'),
            'script': row.get('script') or row.get('prompt'), 'created_at': created,
            'project_id': (project or {}).get('id') or row.get('project_id') or row.get('projectId'),
            'project_title': (project or {}).get('title') or (project or {}).get('name'),
            'narrated': bool(row.get('narration')), 'music': bool(row.get('music')),
            'error': row.get('error'), 'can_delete': (provider == 'heygen' and state == 'completed') or state == 'failed',
            'can_preserve': provider == 'heygen' and state == 'completed' and bool(row.get('project_id')),
            'preserved': provider == 'heygen' and bool(row.get('archiveFilename') and row.get('libraryVideoUrl')),
            'original_url': row.get('archivedFromUrl') if provider == 'heygen' else None,
            'can_refresh': provider in ('heygen', 'runway', 'heygem') and state not in ('completed', 'failed')}


async def accessible_projects(user):
    return await db.projects.find(project_scope(user),
        {'id': 1, 'title': 1, 'name': 1, 'runwayPending': 1, 'klingPending': 1}).to_list(None)


@router.get('/videos/library')
async def catalog(provider: str = '', search: str = '', offset: int = Query(0, ge=0),
                  limit: int = Query(100, ge=1, le=100), user=Depends(require_auth)):
    if provider and provider not in ('heygen', 'heygem', 'kling', 'runway', 'educational_film', 'eleven_music'):
        raise HTTPException(400, 'Provedor inválido.')
    projects = await accessible_projects(user)
    by_id = {p['id']: p for p in projects}
    ids = list(by_id)
    rows = {}
    def add(p, row, project=None):
        item = normalize(p, row, project)
        rows[item['library_id']] = item
    async for film in db.educational_films.find({'projectId':{'$in':ids}}):
        board=film.get('board',{})
        add('educational_film',{**film,'title':board.get('title'),'script':board.get('topic'),
            'narration':True,'music':board.get('music',False)},by_id.get(film['projectId']))
    for project in projects:
        for job in project.get('runwayPending', []):
            add('runway', job, project)
        for job in project.get('klingPending', []):
            add('kling', job, project)
    # History is independent of current slide placeholders: previous Kling
    # results remain reusable after another generation on the same slide.
    async for row in db.kling_generations.find({'projectId': {'$in': ids}}):
        add('kling', row, by_id.get(row.get('projectId')))
    heygen_query = {} if has_role(user, 'super_admin') else {'project_id': {'$in': ids}}
    async for row in db.heygen_videos.find(heygen_query):
        add('heygen', row, by_id.get(row.get('project_id')))
    owner = str(user.get('user_id') or user.get('id') or '')
    if owner:
        async for row in db.heygem_videos.find({'userId': owner}):
            add('heygem', row)
    # Music stays independently owned, even when generated without a source course.
    # Catalog reads never synthesize, approve, attach audio or alter video records.
    if owner and has_any_role(user,'editor','company_admin') and (has_role(user,'super_admin') or (user.get('company') or {}).get('permissions',{}).get('elevenlabs')):
        async for row in db.music_jobs.find({'ownerId':owner,'companyId':user.get('companyId'),'status':'ready'}):
            add('eleven_music',row)
    # Separate tombstones survive project saves and keep original jobs/assets
    # available for diagnostics and undo. Completed results are never hidden.
    hidden = {row['_id'] async for row in db.video_library_hidden.find({'_id': {'$in': list(rows)}})}
    needle = search.strip().casefold()[:120]
    matches = [r for r in rows.values() if not (r['status'] == 'failed' and r['library_id'] in hidden)
               and (not provider or r['provider'] == provider)
               and (not needle or needle in ' '.join(str(r.get(k) or '') for k in ('title', 'script', 'project_title')).casefold())]
    matches.sort(key=lambda r: (r['created_at'], r['library_id']), reverse=True)
    return {'videos': matches[offset:offset+limit], 'total': len(matches),
            'hasMore': offset+limit < len(matches)}


async def authorize_item(provider, video_id, user):
    if provider == 'educational_film':
        row=await db.educational_films.find_one({'id':video_id})
        if row:
            from routes.projects_common import load_authorized_project
            await load_authorized_project(row['projectId'],user)
            return row
    if provider == 'heygem':
        owner = str(user.get('user_id') or user.get('id') or '')
        row = await db.heygem_videos.find_one({'video_id': video_id, 'userId': owner}) if owner else None
        if row:
            return row
    elif provider == 'heygen':
        row = await db.heygen_videos.find_one({'video_id': video_id})
        if row and has_role(user, 'super_admin'):
            return row
        if row:
            from routes.projects_common import load_authorized_project
            await load_authorized_project(row.get('project_id'), user)
            return row
    elif provider == 'runway':
        project = await db.projects.find_one({**project_scope(user), 'runwayPending.id': video_id}, {'id': 1, 'runwayPending': 1})
        if project:
            return project
    elif provider == 'kling':
        projects = await accessible_projects(user)
        row = await db.kling_generations.find_one({'taskId': video_id, 'projectId': {'$in': [p['id'] for p in projects]}})
        if row:
            return row
        for project in projects:
            for job in project.get('klingPending', []):
                if normalize('kling', job)['video_id'] == video_id:
                    return job
    raise HTTPException(404, 'Vídeo não encontrado.')


@router.post('/videos/library/{provider}/{video_id}/refresh')
async def refresh(provider: str, video_id: str, user=Depends(require_auth)):
    if provider not in ('heygen', 'heygem', 'runway'):
        raise HTTPException(400, 'Atualize a tarefa Kling pelo projeto de origem.')
    row = await authorize_item(provider, video_id, user)
    if provider == 'heygen':
        from routes.heygen import refresh_heygen_video_status
        return normalize(provider, await refresh_heygen_video_status(video_id))
    if provider == 'heygem':
        from routes.heygem import reconcile
        return normalize(provider, await reconcile(row))
    from routes.runway import project_status
    result = await project_status(row['id'], user)
    return normalize(provider, next(j for j in result['videos'] if j['id'] == video_id), row)


def require_editor(user):
    if not has_any_role(user, 'editor', 'company_admin'):
        raise HTTPException(403, 'Permissão de edição necessária para remover vídeos da biblioteca.')


class PreserveAvatarVideo(BaseModel):
    projectId: str | None = Field(default=None, max_length=90)
    slideId: str | None = Field(default=None, max_length=90)


@router.post('/videos/library/heygen/{video_id}/preserve')
async def preserve_avatar_video(video_id: str, spec: 'PreserveAvatarVideo', user=Depends(require_auth)):
    import asyncio
    from urllib.parse import quote
    import httpx
    from routes.deps import PROJECTS_DIR, now_utc
    from routes.heygen import HEYGEN_BASE_URL, HEYGEN_API_KEY, heygen_request
    from routes.projects_common import load_authorized_project
    from services import heygen_archive as archive

    if not has_any_role(user, 'editor', 'company_admin'):
        raise HTTPException(403, 'Permissão de edição necessária para recuperar este vídeo.')
    row = await authorize_item('heygen', video_id, user)
    origin = row.get('project_id')
    if not origin or row.get('status') != 'completed':
        raise HTTPException(409, 'Selecione um vídeo HeyGen concluído e associado a um projeto.')
    if bool(spec.projectId) != bool(spec.slideId) or spec.projectId and spec.projectId != origin:
        raise HTTPException(409, 'Só é possível reconectar um slide no projeto de origem do vídeo.')
    project = await load_authorized_project(origin, user)

    async def fetch_status(identifier):
        if not HEYGEN_API_KEY:
            raise archive.VideoUnavailable('A integração HeyGen não está configurada.')
        response = await heygen_request('GET', f'{HEYGEN_BASE_URL}/v1/video_status.get?video_id={quote(identifier, safe="")}',
                                        timeout=12, max_attempts=1)
        if response.status_code != 200:
            raise archive.VideoUnavailable(f'A HeyGen não devolveu o original desta geração (HTTP {response.status_code}).')
        return response.json().get('data') or {}

    try:
        element = archive.exact_video_element(project, spec.slideId, row) if spec.slideId else None
        async with asyncio.timeout(75), httpx.AsyncClient(timeout=18) as client:
            saved = await archive.archive_original(db, project, row, PROJECTS_DIR, fetch_status, client)
            if element:
                await archive.relink_element(db, project, spec.slideId, element, saved['libraryVideoUrl'], now_utc().isoformat())
        return {**normalize('heygen', saved, project), 'linked': bool(element),
                'element_id': element['id'] if element else None}
    except archive.VideoUnavailable as exc:
        raise HTTPException(409, str(exc)) from None
    except (TimeoutError, httpx.HTTPError):
        raise HTTPException(502, 'O arquivo original não pôde ser obtido a tempo. Não foi solicitada nova geração.') from None


@router.delete('/videos/library/{provider}/{video_id}')
async def delete(provider: str, video_id: str, user=Depends(require_auth)):
    require_editor(user)
    row = await authorize_item(provider, video_id, user)
    job = next((j for j in row.get('runwayPending', []) if j.get('id') == video_id), {}) if provider == 'runway' else row
    if job.get('status') == 'failed':
        await db.video_library_hidden.update_one({'_id': provider + ':' + video_id},
            {'$set': {'provider': provider, 'videoId': video_id,
                      'removedBy': str(user.get('user_id') or user.get('id') or '')}}, upsert=True)
        return {'deleted': True, 'recoverable': True}
    # Keep the existing HeyGen-only removal behavior for finished library rows.
    if provider == 'heygen' and job.get('status') == 'completed':
        await db.heygen_videos.delete_one({'video_id': video_id, 'status': 'completed'})
        return {'deleted': True, 'recoverable': False}
    raise HTTPException(409, 'Somente registros com falha podem ser removidos. Vídeos em processamento ou concluídos foram preservados.')


@router.post('/videos/library/{provider}/{video_id}/restore')
async def restore(provider: str, video_id: str, user=Depends(require_auth)):
    require_editor(user)
    await authorize_item(provider, video_id, user)
    await db.video_library_hidden.delete_one({'_id': provider + ':' + video_id})
    return {'restored': True}
