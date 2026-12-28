"""Explicit, authenticated comic migration with immutable originals and CAS."""
import copy
import uuid
from datetime import datetime, timezone

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from routes.auth import require_auth, has_any_role
from routes.deps import db
from routes.projects_common import can_access_project
from services.comic_reader import fingerprint, plan
from services.comic_reading_revision import ReadingRevision, revise
from services import comic_editorial


class Approval(BaseModel):
    model_config = ConfigDict(extra='forbid')
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    confirm: bool


class ReadingApproval(Approval):
    revision: ReadingRevision


class CompositionApproval(Approval):
    selection: comic_editorial.Selection


async def editable(pid, user):
    if not has_any_role(user, 'editor', 'company_admin'):
        raise HTTPException(403, 'É necessária permissão de edição.')
    project = await db.projects.find_one({'id':pid},{'_id':0})
    if not project or not can_access_project(user,project):
        raise HTTPException(404,'Project not found')
    return project


def register(router):
    def composition(course, pid, selection):
        try:
            fields, rows = comic_editorial.placements(course, selection)
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(409, str(exc) if type(exc) is ValueError else 'A seleção mudou.') from None
        return fields, rows, fingerprint([pid, course, selection.model_dump(), fields])

    @router.get('/projects/{pid}/comic-reader/composition-options')
    async def composition_options(pid: str, user=Depends(require_auth)):
        project = await editable(pid, user)
        course = project.get('course') or {}
        return {'slides': len(course.get('slides') or []), 'options': list(comic_editorial.options(course))}

    @router.post('/projects/{pid}/comic-reader/composition-preview')
    async def composition_preview(pid: str, selection: comic_editorial.Selection, user=Depends(require_auth)):
        project = await editable(pid, user)
        course = project.get('course') or {}
        _, rows, token = composition(course, pid, selection)
        return {'fingerprint': token, 'rows': rows, 'slides': len(course.get('slides') or [])}

    @router.post('/projects/{pid}/comic-reader/composition-apply')
    async def composition_apply(pid: str, approval: CompositionApproval, user=Depends(require_auth)):
        project = await editable(pid, user)
        course = project.get('course') or {}
        fields, rows, token = composition(course, pid, approval.selection)
        if not approval.confirm or token != approval.fingerprint:
            raise HTTPException(409, 'O curso ou a seleção mudou. Confira uma nova prévia antes de aplicar.')
        if not fields:
            return {'applied': [], 'alreadyApplied': True, 'slides': len(course.get('slides') or [])}
        from services.layout_recovery import backup_layout_source
        backup = await backup_layout_source(db, project, user.get('user_id'), fields)
        guard = {'id': pid, 'course': course,
                 'updatedAt': project['updatedAt'] if 'updatedAt' in project else {'$exists': False}}
        result = await db.projects.update_one(guard, {'$set': {**fields, 'updatedAt': datetime.now(timezone.utc).isoformat()}})
        if result.modified_count != 1:
            raise HTTPException(409, 'Outra edição foi salva. O curso atual foi preservado.')
        return {'applied': [row['slide'] for row in rows if row['changed']],
                'slides': len(course.get('slides') or []), 'backupId': str(backup)}

    def propose(course, pid, revision):
        try:
            return revise(course, pid, revision)
        except (ValueError, KeyError, TypeError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else 'A revisão não corresponde à versão salva.'
            raise HTTPException(409, message) from exc

    @router.post('/projects/{pid}/comic-reader/reading-preview')
    async def reading_preview(pid: str, revision: ReadingRevision, user=Depends(require_auth)):
        project = await editable(pid, user)
        course = project.get('course') or {}
        _, report = propose(course, pid, revision)
        return {'fingerprint': fingerprint([course, revision.model_dump()]), 'chapters': report}

    @router.post('/projects/{pid}/comic-reader/reading-apply')
    async def reading_apply(pid: str, approval: ReadingApproval, user=Depends(require_auth)):
        project = await editable(pid, user)
        course = project.get('course') or {}
        if not approval.confirm or fingerprint([course, approval.revision.model_dump()]) != approval.fingerprint:
            raise HTTPException(409, 'O curso ou a revisão mudou. Confira uma nova prévia.')
        updated, report = propose(course, pid, approval.revision)
        count = sum(row['changed'] for row in report)
        if not count:
            return {'applied':0,'alreadyApplied':True}
        stamp = datetime.now(timezone.utc).isoformat()
        import json
        from motor.motor_asyncio import AsyncIOMotorGridFSBucket
        bucket = AsyncIOMotorGridFSBucket(db, bucket_name='comic_reader_originals')
        backup = await bucket.upload_from_stream(str(uuid.uuid4())+'.json',
            json.dumps(project, ensure_ascii=False, default=str).encode(),
            metadata={'projectId':pid,'companyId':project.get('companyId'),'type':'reading-revision','createdAt':stamp})
        guard = {'id':pid,'course':course,
                 'updatedAt':project['updatedAt'] if 'updatedAt' in project else {'$exists':False}}
        result = await db.projects.update_one(guard, {'$set': {'course':updated,'updatedAt':stamp}})
        if not result.modified_count:
            raise HTTPException(409, 'Outra edição foi salva. O curso atual foi preservado.')
        return {'applied':count,'backupId':str(backup)}

    @router.get('/projects/{pid}/comic-reader/preview')
    async def preview(pid: str, user=Depends(require_auth)):
        project = await editable(pid,user)
        course = project.get('course') or {}
        updated, rows = plan(course)
        return {'fingerprint':fingerprint(course),'originalSlides':len(course.get('slides',[])),
                'resultSlides':len(updated.get('slides',[])),'chapters':rows,
                'alreadyApplied':bool(project.get('comicReaderMigration')),
                'notice':'Somente HQs compatíveis consecutivas são agrupadas. Perguntas ficam em telas internas separadas; avaliações, cenários e demais recursos permanecem intactos. Uma cópia completa anterior será preservada. Sem IA ou créditos.'}

    @router.post('/projects/{pid}/comic-reader/apply')
    async def apply(pid: str, approval: Approval, user=Depends(require_auth)):
        project = await editable(pid,user)
        previous = project.get('comicReaderMigration') or {}
        if previous.get('sourceFingerprint') == approval.fingerprint:
            return {'alreadyApplied':True,'backupId':previous['backupId']}
        course = project.get('course') or {}
        if not approval.confirm or fingerprint(course) != approval.fingerprint:
            raise HTTPException(409,'O curso mudou ou falta confirmação. Prepare outra prévia; nada foi aplicado.')
        updated, rows = plan(course)
        if not rows: raise HTTPException(409,'Nenhuma HQ compatível pendente. Curso preservado.')
        ident = str(uuid.uuid4())
        stamp = datetime.now(timezone.utc).isoformat()
        # GridFS avoids BSON limits on rich courses; complete original metadata
        # and slides are retained, not only the visible HTML or asset names.
        import json
        from motor.motor_asyncio import AsyncIOMotorGridFSBucket
        bucket = AsyncIOMotorGridFSBucket(db,bucket_name='comic_reader_originals')
        backup = await bucket.upload_from_stream(ident+'.json',json.dumps(copy.deepcopy(project),ensure_ascii=False,default=str).encode(),
            metadata={'projectId':pid,'companyId':project.get('companyId'),'sourceFingerprint':approval.fingerprint,'createdAt':stamp})
        migration = {'backupId':str(backup),'sourceFingerprint':approval.fingerprint,'createdAt':stamp,
                     'sources':[{k:v for k,v in row.items() if k!='html'} for row in rows]}
        guard = {'id':pid,'course':course,
                 'updatedAt':project['updatedAt'] if 'updatedAt' in project else {'$exists':False}}
        result = await db.projects.update_one(guard,{'$set':{'course':updated,'updatedAt':stamp,'comicReaderMigration':migration}})
        if not result.modified_count:
            raise HTTPException(409,'Outra edição foi salva durante a revisão. Curso atual preservado; prepare outra prévia. A cópia de segurança foi mantida.')
        return {'applied':len(rows),'slides':len(updated['slides']),'backupId':str(backup)}
