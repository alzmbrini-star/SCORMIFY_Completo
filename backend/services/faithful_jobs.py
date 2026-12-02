"""Durable page checkpoints; never replace a completed or edited course."""
import asyncio
from datetime import datetime, timezone
from uuid import uuid4

BOOT_ID = uuid4().hex
START_LOCK = asyncio.Lock()
ACTIVE = set()


def stamp():
    return datetime.now(timezone.utc).isoformat()


async def completed_pages(db, project_id, source_id):
    result = {}
    async for row in db.faithful_pages.find({'projectId':project_id, 'sourceId':source_id}, {'_id':0}):
        number = row.get('page_num')
        if not isinstance(number, int) or number < 1 or row.get('filename') != f'pdf_page_{number}.png':
            continue
        # Metadata-only query: do not load base64 images to recover progress.
        asset = await db.project_assets.find_one({'project_id':project_id, 'filename':row['filename']}, {'_id':1})
        if asset:
            result[number] = {key:row[key] for key in ('page_num','filename','text')}
    return result


async def save_page(db, project_id, source_id, page):
    await db.faithful_pages.update_one({'_id':f'{project_id}:{source_id}:{page["page_num"]}'},
        {'$set':dict(page, projectId=project_id, sourceId=source_id, savedAt=stamp())}, upsert=True)


async def prepare(db, session, title):
    from models import Project
    async with START_LOCK:
        # Re-read inside the lock: duplicate clicks must share the same job.
        session = await db.agent_sessions.find_one({'id':session['id']}, {'_id':0})
        source_id = session['rawFileGridFS']
        previous_id = session.get('faithfulProjectId')
        previous = await db.projects.find_one({'id':previous_id}, {'_id':0}) if previous_id else None
        reusable = bool(previous and previous.get('agentSessionId') == session['id'] and
                        previous.get('faithfulSourceId') == source_id and previous.get('importMode') == 'faithful')
        if reusable and previous_id in ACTIVE:
            return {'projectId':previous_id, 'launch':False, 'status':'processing'}
        # Existing courses, including completed faithful imports, stay untouched.
        if not reusable or (previous.get('course') or {}).get('slides'):
            project = Project(name=title, description=f"Curso fiel ao PDF: {session.get('fileName','')}")
            previous = project.model_dump(mode='json')
            previous.update(createdByAgent=True, agentSessionId=session['id'], userId=session.get('userId'),
                            companyId=session.get('companyId'), importMode='faithful', faithfulSourceId=source_id)
            previous['course']['slides'] = []
            previous['course']['metadata'].update(title=title, description=project.description)
            await db.projects.insert_one(previous)
            previous_id = previous['id']
        run_id = uuid4().hex
        status = {'status':'processing','progress':0,'message':'Preparando recuperação das páginas salvas...',
                  'startedAt':stamp(),'heartbeatAt':stamp(),'bootId':BOOT_ID,'runId':run_id}
        # Fencing prevents an older run from overwriting edits or a newer run.
        query = {'id':previous_id, 'course.slides':{'$size':0}, 'faithfulRunId':previous.get('faithfulRunId')}
        updated = await db.projects.update_one(query, {'$set':{'faithfulStatus':status, 'faithfulRunId':run_id,
                                                           'status':'generating','updatedAt':stamp()}})
        if not updated.matched_count:
            raise ValueError('O projeto foi alterado. Atualize a tela antes de retomar; nenhuma edição foi substituída.')
        await db.agent_sessions.update_one({'id':session['id']}, {'$set':{
            'projectId':previous_id,'faithfulProjectId':previous_id,'updatedAt':stamp()}})
        ACTIVE.add(previous_id)
        return {'projectId':previous_id,'launch':True,'status':'processing','runId':run_id,'sourceId':source_id,'initialStatus':status}
