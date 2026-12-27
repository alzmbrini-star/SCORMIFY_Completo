"""Assemble a new course strictly from an owned, completed HQ draft."""
import asyncio
import base64
import hashlib
import uuid
from io import BytesIO

from PIL import Image
from pymongo import UpdateOne
from pymongo.errors import DuplicateKeyError

from models import Project
from services import comic_course as comic
from services.agent_project_metadata import project_metadata
from services.teaching_copy import lesson_html

ART = 'comicDraftArt'
ORIGIN = 'savedComicDraftAssembly'
RESOURCES = {'infographic', 'flashcard', 'timeline', 'case_study'}
MAX_PNG = 12_000_000


def project_id(session, plan_id):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f'scormify:hq-assembly:v1:{session["id"]}:{plan_id}'))


def identity(session, plan_id):
    return {'_id': project_id(session, plan_id), 'userId': session['userId'],
            'agentSessionId': session['id'], ORIGIN + '.planId': plan_id}


def result(pid, counts, existing):
    return {'projectId': pid, **counts, 'alreadyAssembled': existing, 'aiCalls': 0}


async def existing(db, session, plan_id):
    key = identity(session, plan_id)
    project = await db.projects.find_one(key, {ORIGIN: 1})
    return result(key['_id'], project[ORIGIN]['counts'], True) if project else None


def frame_manifest(session, specs):
    sources = session['storyboard']['slides']
    return {
        comic.digest({'sessionId': session['id'], 'slideId': sources[int(index)]['id'], 'panel': pos}):
        (int(index) + 1, pos + 1)
        for index, spec in specs.items() for pos in range(len(spec['panels']))
    }


def validate_png(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_PNG:
        raise ValueError('Há um quadro salvo ausente ou acima do limite de armazenamento.')
    try:
        with Image.open(BytesIO(data), formats=['PNG']) as png:
            if png.width * png.height > 16_000_000 or getattr(png, 'n_frames', 1) != 1:
                raise ValueError()
            png.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError('Um quadro salvo está ilegível. Nenhum curso foi criado.') from exc


def resource_html(source):
    for el in source.get('elements') or []:
        value = el.get('htmlContent') or el.get('content')
        if isinstance(value, str) and ('<body' in value.lower() or '<!doctype' in value.lower()):
            return value
    return ''


def project_slides(sources, specs, urls):
    from services.ai_agent import _interactive_html_is_functional

    slides = []
    for i, source in enumerate(sources):
        kind, title = source.get('type'), source.get('title') or f'Slide {i + 1}'
        height, attributes = 820, {}
        if str(i) in specs:
            spec = specs[str(i)]
            frames = [urls[(i + 1, p + 1)] for p in range(len(spec['panels']))]
            html = comic.render(spec, title, frames, explanation_html=lesson_html(source))
            if any(url not in html for url in frames):
                raise ValueError(f'O slide {i + 1} não preservou todos os quadros.')
            height, attributes = 1080, {'comicCourseVersion': 4}
        elif kind in RESOURCES:
            html = resource_html(source)
            if not _interactive_html_is_functional(html, kind):
                raise ValueError(f'O slide {i + 1} ({kind}) não contém uma atividade salva utilizável.')
            if 'data-resource-layout="study-resources-v1"' in html:
                attributes['resourceLayoutVersion'] = 'study-resources-v1'
        elif kind in ('title', 'summary'):
            body = lesson_html(source)
            if not body:
                raise ValueError(f'O texto salvo do slide {i + 1} não foi localizado.')
            html = ('<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<style>body{margin:0;background:#fbf9ee;color:#17383e;font:'
                    'clamp(16px,2.65vw,44px)/1.48 system-ui,sans-serif}main{box-sizing:border-box;'
                    'max-width:41em;padding:4.5vw 6vw;margin:auto;overflow-wrap:anywhere}'
                    'h1,h2,h3{font-family:Georgia,serif;line-height:1.1}</style>'
                    f'<body><main>{body}</main></body></html>')
        else:
            raise ValueError(f'O tipo de atividade do slide {i + 1} requer revisão; nada foi substituído.')
        slide = {
            'id': source['id'], 'agentSourceSlideId': source['id'], 'title': title, 'order': i,
            'width': 1920, 'height': height, 'background': '#fbf9ee', 'autoAdvance': False,
            'contentType': kind, 'transition': {'type': 'none', 'duration': 0},
            'elements': [{'type': 'html', 'htmlContent': html, 'x': 0, 'y': 0, 'width': 1920,
                          'height': height, 'zIndex': 1, 'htmlDisplayMode': 'page', **attributes}],
        }
        slide.update({k: source[k] for k in ('moduleName', 'notes', 'librasScript', 'narrationScript',
                     'sourceRefs', 'sourceModuleId', 'didacticSourceBlocks', 'derivedActivity') if k in source})
        slides.append(slide)
    return slides


async def assemble(db, session, plan_id, expected_slides, expected_frames):
    art = session.get(ART) or {}
    if (art.get('id') != plan_id or art.get('status') != 'complete' or session.get('pilot')
            or not comic.enabled(session.get('config') or {})):
        raise ValueError('A montagem exige um rascunho de HQ com todos os quadros salvos.')
    if confirmed := await existing(db, session, plan_id):
        return confirmed
    if session.get('projectId') or session.get('step') not in {'storyboarded', 'media_configured'}:
        raise ValueError('A montagem separada só pode criar um curso novo, sem substituir projetos.')
    storyboard = session.get('storyboard') or {}
    sources = storyboard.get('slides') or []
    ids = [s.get('id') for s in sources]
    if (len(sources) != expected_slides or not 2 <= len(sources) <= 500 or
            any(not isinstance(sid, str) or not sid for sid in ids) or len(ids) != len(set(ids))):
        raise ValueError('A quantidade ou os identificadores dos slides mudaram. Nenhum curso foi criado.')
    if art.get('sourceRevision') and art['sourceRevision'] != comic.revision(session):
        raise ValueError('O storyboard mudou após a aprovação dos quadros. Nenhum curso foi criado.')
    specs = comic.specifications(storyboard, session['config'])
    manifest = frame_manifest(session, specs)
    scope = {'sessionId': session['id'], 'ownerId': session['userId'], 'planId': plan_id}
    collection = db.agent_comic_draft_frames
    rows = await collection.find(scope, {'data': 0}).to_list(expected_frames + 1)
    observed = {row['_id']: (row['slide'], row['panel']) for row in rows if row['status'] == 'ready'}
    if not (len(manifest) == len(rows) == expected_frames == art.get('panels') and observed == manifest):
        raise ValueError('Os quadros salvos não correspondem aos slides e à ordem do plano. Nada foi montado.')
    pid = project_id(session, plan_id)
    filenames = {key: f'hq-s{slide:03}-q{panel}-{key[:16]}.png' for key, (slide, panel) in manifest.items()}
    urls = {position: f'/api/projects/{pid}/assets/{filenames[key]}' for key, position in manifest.items()}
    metadata = project_metadata(session)
    counts = {'slides': len(sources), 'frames': len(manifest)}
    project = Project(id=pid, **metadata, course={'metadata': {'title': metadata['name'],
                      'description': metadata['description']}, 'slides': project_slides(sources, specs, urls)})
    document = {**project.model_dump(mode='json'), '_id': pid, 'userId': session['userId'],
                'companyId': session.get('companyId'), 'createdByAgent': True, 'agentSessionId': session['id'],
                ORIGIN: {'planId': plan_id, 'counts': counts}}
    # These BSON records use the same format as normal project assets. Write only to
    # the reserved new project namespace, with immutable, unique keys for retries.
    work = list(manifest.items())
    for offset in range(0, len(work), 3):
        async def asset_record(job):
            key, (slide, panel) = job
            row = await collection.find_one({**scope, '_id': key, 'status': 'ready',
                                             'slide': slide, 'panel': panel}, {'data': 1})
            data = row.get('data') if row else None
            await asyncio.to_thread(validate_png, data)
            filename = filenames[key]
            checksum = hashlib.sha256(data).hexdigest()
            asset_id = f'hq-assembly:{pid}:{key}'
            return UpdateOne({'_id': asset_id, 'project_id': pid, 'filename': filename, 'sha256': checksum},
                             {'$setOnInsert': {'content_type': 'image/png',
                                               'data': base64.b64encode(data).decode('ascii')}}, upsert=True)

        records = await asyncio.gather(*(asset_record(job) for job in work[offset:offset + 3]))
        await db.project_assets.bulk_write(records)
    same_draft = {'id': session['id'], 'userId': session['userId'], 'projectId': None,
                  'step': session['step'], ART: art, 'storyboard': storyboard, 'config': session['config']}
    if not await db.agent_sessions.find_one(same_draft, {'_id': 1}):
        raise ValueError('O rascunho mudou durante a montagem. Nenhum curso foi criado.')
    try:
        await db.projects.insert_one(document)
    except DuplicateKeyError:
        if confirmed := await existing(db, session, plan_id):
            return confirmed
        raise
    return result(pid, counts, False)
