"""Restore saved source blocks to an empty project; never calls providers."""
import copy
import uuid
from fastapi import HTTPException
from models import Slide
from services.didactic_structuring import MODE, digest, validate, content_elements


def preview(project, session):
    if (session.get('config') or {}).get('contentMode') != MODE:
        raise ValueError('Este rascunho não possui uma importação didática recuperável.')
    if session.get('projectId') != project['id']:
        raise ValueError('O rascunho não pertence a este curso.')
    if session.get('step') in ('generating_course', 'generating_media'):
        raise ValueError('Aguarde a tarefa em andamento antes de recuperar.')
    if (project.get('course') or {}).get('slides'):
        raise ValueError('Recuperação disponível somente para cursos vazios; nada foi sobrescrito.')
    validate(session)
    slides = (session.get('storyboard') or {}).get('slides') or []
    originals = [s for s in slides if s.get('didacticSourceBlocks')]
    if not originals:
        raise ValueError('Não há slides originais salvos para recuperar.')
    fingerprint = digest({'course': project.get('course'), 'updatedAt': project.get('updatedAt'),
        'session': session})
    return {'fingerprint': fingerprint, 'sourceCount': len(originals),
        'pendingCount': len(slides) - len(originals),
        'files': [s['filename'] for s in session['didacticSources']],
        'slides': [{'title': s['title'], 'id': s['id']} for s in originals],
        'aiCalls': 0, 'newMedia': 0, 'cost': 0}


def restored_slides(project, session):
    preview(project, session)
    asset_project = session['documentExtraction']['assetProjectId']
    result = []
    for source in session['storyboard']['slides']:
        if not source.get('didacticSourceBlocks'):
            continue
        slide = copy.deepcopy(source)
        slide['order'] = len(result)
        slide['width'], slide['height'] = 1920, 1080
        slide['elements'] = content_elements(source, project['id'], asset_project)
        slide['elements'][0]['id'] = str(uuid.uuid5(uuid.NAMESPACE_URL,
            project['id'] + '/original/' + str(source['id'])))
        result.append(Slide(**slide).model_dump(mode='json'))
    return result


async def recover(db, project, session, fingerprint, user_id, reload_session, backup):
    marker = project.get('originalSlidesRecovery') or {}
    current = (project.get('course') or {}).get('slides') or []
    if marker.get('fingerprint') == fingerprint and digest(current) == marker.get('slidesHash'):
        return {'sourceCount': len(current), 'pendingCount': marker['pendingCount'], 'alreadyRecovered': True}
    plan = preview(project, session)
    if plan['fingerprint'] != fingerprint:
        raise HTTPException(409, 'A origem ou o curso mudou. Prepare uma nova prévia.')
    slides = restored_slides(project, session)
    metadata = session['documentExtraction']
    # Validate every saved asset before writing anything. No rendering or generation.
    assets = []
    for image in metadata.get('images', []):
        query = {'project_id': metadata['assetProjectId'], 'filename': image['filename']}
        source = await db.project_assets.find_one(query, {'_id': 0})
        if not source or not source.get('data'):
            raise ValueError('Imagem original indisponível: ' + image['filename'])
        target_query = {'project_id': project['id'], 'filename': image['filename']}
        target = await db.project_assets.find_one(target_query, {'_id': 0})
        if target and (target.get('data') != source['data'] or target.get('content_type') != source.get('content_type')):
            raise ValueError('Existe outra imagem com o mesmo nome; nada foi sobrescrito.')
        assets.append((target_query, {**source, 'project_id': project['id']}))
    backup_id = await backup(db, project, user_id, ['course.slides'])
    for query, asset in assets:
        await db.project_assets.update_one(query, {'$setOnInsert': asset}, upsert=True)
        saved = await db.project_assets.find_one(query, {'_id': 0})
        if not saved or saved.get('data') != asset['data']:
            raise HTTPException(409, 'Uma imagem mudou durante a recuperação. Nada foi sobrescrito.')
    fresh = await reload_session()
    if preview(project, fresh)['fingerprint'] != fingerprint:
        raise HTTPException(409, 'O rascunho mudou durante a recuperação. Prepare outra prévia.')
    from datetime import datetime, timezone
    stamp = datetime.now(timezone.utc).isoformat()
    guard = {'id': project['id'], 'course': project.get('course')}
    if 'updatedAt' in project:
        guard['updatedAt'] = project['updatedAt']
    marker = {'fingerprint': fingerprint, 'slidesHash': digest(slides), 'pendingCount': plan['pendingCount'],
        'backupId': backup_id, 'sessionId': session['id'], 'createdAt': stamp}
    result = await db.projects.update_one(guard, {'$set': {'course.slides': slides,
        'course.updatedAt': stamp, 'updatedAt': stamp, 'originalSlidesRecovery': marker}})
    if result.matched_count != 1:
        raise HTTPException(409, 'O curso mudou durante a recuperação. Nenhuma edição foi sobrescrita.')
    return {**plan, 'backupId': backup_id, 'alreadyRecovered': False}
