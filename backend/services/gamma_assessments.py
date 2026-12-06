"""Optional, source-grounded Gamma assessments; never regenerate Gamma slides."""
import asyncio
import copy
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone

_tasks = set()
logger = logging.getLogger(__name__)


def now():
    return datetime.now(timezone.utc).isoformat()


async def ask_questions(attempt, prompt):
    # The shared validator may request a repair. Gamma approval permits only
    # one paid text request; a failed/uncertain response needs a new approval.
    if attempt != 0:
        raise ValueError('A tentativa única terminou sem uma avaliação válida. Nenhuma segunda chamada foi autorizada.')
    from services.ai_agent import PRIMARY_MODEL, _new_chat, _extract_json, UserMessage
    provider, model = PRIMARY_MODEL
    chat = _new_chat('gamma_assessment_' + uuid.uuid4().hex, provider=provider, model=model)
    chat = chat.with_params(max_tokens=4000, timeout=90, num_retries=0, max_retries=0)
    response = await asyncio.wait_for(chat.send_message(UserMessage(text=prompt)), timeout=150)
    return _extract_json(response)


async def prepare_slide(job, project, database, projects_dir):
    from services.agent_assessments import generate_assessment, render_assessment
    from services.guided_path import populate_assessments
    options = job['interactiveAssessment']
    spec = copy.deepcopy(job.get('assessmentSpec'))
    if not spec:
        await database.gamma_generations.update_one({'id': job['id']}, {'$set': {'assessment.phase': 'questions'}})
        source = job.get('assessmentSource') or ''
        if not source.strip():
            raise ValueError('Conteúdo de referência indisponível.')
        request = {'id': 'gamma_assessment_' + job['id'], 'title': 'Avaliação final — ' + job['title'],
                   'moduleName': job['title'], 'sourceExcerpt': source,
                   'purpose': 'Verificar a compreensão dos conteúdos fornecidos pelo autor.'}
        spec = await generate_assessment(request, source, ask_questions,
            {'questionCount': options['questionCount'], 'images': options['images']})
        # Cache validated questions before paid artwork. Retries reuse them.
        await database.gamma_generations.update_one({'id': job['id']}, {'$set': {'assessmentSpec': spec, 'assessment.phase': 'images'}})
    element = render_assessment(spec)
    element['id'] = 'gamma_assessment_' + job['id']
    slide = {'id': element['id'], 'title': spec['title'], 'elements': [element],
             'width': 1920, 'height': 820, 'background': '#f4f8fc', 'duration': 120,
             'notes': spec['instructions'], 'contentType': 'interactive_assessment',
             'gammaAssessment': {'jobId': job['id']}, 'audio': [], 'annotations': []}
    course = {'metadata': {'title': job['title']}, 'slides': [slide]}

    async def progress(done, total):
        await database.gamma_generations.update_one({'id': job['id']}, {'$set': {
            'assessment.progress': done, 'assessment.total': total}})

    result = await populate_assessments(course, project, database, projects_dir, progress)
    return slide, result


async def _run(database, projects_dir, job):
    ident, pid = job['id'], job['projectId']
    try:
        project = await database.projects.find_one({'id': pid, 'gammaJobId': ident})
        if not project:
            raise ValueError('Projeto indisponível.')
        # A worker can stop after the append but before marking the job complete.
        if ((project.get('course') or {}).get('metadata') or {}).get('gammaAssessmentJob') == ident:
            await database.gamma_generations.update_one({'id': ident}, {'$set': {
                'status': 'completed', 'assessment.status': 'ready', 'assessment.error': None,
                'totalSlides': len(project['course'].get('slides', []))}, '$unset': {'assessmentLease': ''}})
            return
        slide, result = await prepare_slide(job, project, database, projects_dir)
        # Append only: preserve author edits, questions, notes and other layers.
        latest = await database.projects.find_one({'id': pid, 'gammaJobId': ident})
        if not latest:
            raise ValueError('Projeto indisponível.')
        slide['order'] = len((latest.get('course') or {}).get('slides', []))
        attached = await database.projects.update_one(
            {'id': pid, 'gammaJobId': ident, 'course.metadata.gammaAssessmentJob': {'$ne': ident}},
            {'$push': {'course.slides': slide}, '$set': {
                'course.metadata.gammaAssessmentJob': ident, 'updatedAt': now()}})
        if not attached.modified_count:
            current = await database.projects.find_one({'id': pid, 'course.metadata.gammaAssessmentJob': ident})
            if not current:
                raise ValueError('Não foi possível anexar a avaliação. Os slides foram preservados.')
        await database.gamma_generations.update_one({'id': ident}, {'$set': {
            'status': 'completed', 'assessment.status': 'ready', 'assessment.error': None,
            'assessment.questionCount': job['interactiveAssessment']['questionCount'],
            'assessment.imagesReady': result['ready'], 'assessment.imagesFailed': result['failed'],
            'assessment.warning': 'Algumas imagens não foram geradas. As questões foram preservadas; revise e gere as imagens no Editor.' if result['failed'] else None,
            'totalSlides': slide['order'] + 1}, '$unset': {'assessmentLease': ''}})
    except asyncio.CancelledError:
        # Cancellation is not a provider refusal, and never authorizes a retry.
        await database.gamma_generations.update_one({'id': ident}, {'$set': {
            'status': 'completed', 'assessment.status': 'failed', 'assessment.reason': 'worker_interrupted',
            'assessment.error': 'Preparação interrompida. Verifique a recuperação sem IA antes de autorizar outra tentativa.'},
            '$unset': {'assessmentLease': ''}})
        raise
    except Exception as error:
        logger.warning('Gamma assessment %s stopped (%s); no automatic retry', ident, type(error).__name__)
        await database.gamma_generations.update_one({'id': ident}, {'$set': {
            'status': 'completed', 'assessment.status': 'failed',
            'assessment.reason': 'preparation_failed',
            'assessment.error': 'Os slides Gamma foram preservados, mas a avaliação não terminou. Abra o projeto para revisão ou tente somente a avaliação novamente (usa créditos de IA).'},
            '$unset': {'assessmentLease': ''}})


async def start_queued(database, projects_dir, job):
    """A database lease prevents duplicate paid workers across browser polls."""
    if job.get('status') != 'assessment':
        return
    if job.get('assessmentLease'):
        if job['assessmentLease'] < now():
            # An interrupted paid call is uncertain: require an explicit retry.
            await database.gamma_generations.update_one({'id': job['id'], 'assessmentLease': job['assessmentLease']}, {'$set': {
                'status': 'completed', 'assessment.status': 'failed',
                'assessment.reason': 'lease_expired',
                'assessment.error': 'Preparação interrompida. Os slides foram preservados. Revise o projeto antes de tentar somente a avaliação novamente (usa créditos de IA).'}, '$unset': {'assessmentLease': ''}})
        return
    lease = await database.gamma_generations.update_one(
        {'id': job['id'], 'status': 'assessment', 'assessmentLease': {'$exists': False}},
        {'$set': {'assessmentLease': (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(), 'assessment.status': 'processing'}})
    if not lease.modified_count:
        return
    task = asyncio.create_task(_run(database, projects_dir, copy.deepcopy(job)))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def recover_saved(database, job, apply=False):
    """Local reconstruction only. Never calls a provider or overwrites a slide."""
    ident, pid = job['id'], job['projectId']
    project = await database.projects.find_one({'id': pid, 'gammaJobId': ident})
    if not project:
        raise ValueError('Projeto indisponível.')
    course = project.get('course') or {}
    slides = course.get('slides') or []
    attached = ((course.get('metadata') or {}).get('gammaAssessmentJob') == ident or
                any((s.get('gammaAssessment') or {}).get('jobId') == ident for s in slides))
    if job.get('status') == 'assessment' and job.get('assessmentLease', '') > now():
        raise ValueError('Avaliação ainda em processamento. Aguarde antes de recuperar.')
    spec = copy.deepcopy(job.get('assessmentSpec') or {})
    questions = spec.get('questions') or []
    ready = 0
    for question in questions:
        source_id = question.get('sourceQuestionId') or question['id']
        bank_id = 'guided_' + hashlib.sha256((str(pid) + ':' + source_id).encode()).hexdigest()[:32]
        saved = await database.assessment_questions.find_one({'id': bank_id, 'projectId': str(pid)}, {'_id': 0})
        # Only canonical project-scoped question records establish image reuse.
        media = (saved or {}).get('media') or question.get('media') or {}
        if media.get('url'):
            question.update(media=copy.deepcopy(media), imageGenerationStatus='ready')
            ready += 1
        question.update(id=bank_id, sourceQuestionId=source_id)
    expected = (job.get('interactiveAssessment') or {}).get('questionCount', 0)
    needs_images = (job.get('interactiveAssessment') or {}).get('images', True)
    complete = bool(questions) and len(questions) == expected and (not needs_images or ready == len(questions))
    summary = {'questionsSaved': len(questions), 'questionsMissing': max(0, expected-len(questions)),
               'imagesReady': ready, 'imagesMissing': max(0, max(expected,len(questions))-ready) if needs_images else 0,
               'needsTextGeneration': not bool(questions), 'readyToApply': complete,
               'attached': attached, 'checkedAt': now(), 'providerCalls': 0}
    if apply and not attached:
        if not complete:
            raise ValueError('Há itens ausentes. Nenhuma geração foi autorizada; revise a recuperação antes de aprovar custos.')
        from services.agent_assessments import render_assessment
        element = render_assessment(spec)
        element['id'] = 'gamma_assessment_' + ident
        slide = {'id': element['id'], 'title': spec['title'], 'elements': [element],
                 'width': 1920, 'height': 820, 'background': '#f4f8fc', 'duration': 120,
                 'notes': spec.get('instructions', ''), 'contentType': 'interactive_assessment',
                 'gammaAssessment': {'jobId': ident}, 'audio': [], 'annotations': [], 'order': len(slides)}
        result = await database.projects.update_one(
            {'id': pid, 'gammaJobId': ident, 'course.metadata.gammaAssessmentJob': {'$ne': ident},
             'course.slides': {'$not': {'$elemMatch': {'gammaAssessment.jobId': ident}}}},
            {'$push': {'course.slides': slide}, '$set': {'course.metadata.gammaAssessmentJob': ident, 'updatedAt': now()}})
        if not result.modified_count:
            latest = await database.projects.find_one({'id': pid, 'gammaJobId': ident})
            if not latest or not any((s.get('gammaAssessment') or {}).get('jobId') == ident for s in (latest.get('course') or {}).get('slides', [])):
                raise ValueError('Não foi possível anexar a avaliação; os slides existentes foram preservados.')
        summary['attached'] = True
    values = {'assessment.recovery': summary}
    if summary['attached']:
        values.update({'status': 'completed', 'assessment.status': 'ready', 'assessment.error': None,
                       'assessment.questionCount': len(questions) or expected, 'assessment.imagesReady': ready,
                       'totalSlides': len(slides) + (0 if attached else 1)})
    elif job.get('status') == 'assessment':
        # Quarantine an expired worker; polling must not launch paid work again.
        values.update({'status': 'completed', 'assessment.status': 'failed', 'assessment.reason': 'lease_expired'})
    update = {'$set': values}
    if job.get('status') == 'assessment' or summary['attached']:
        update['$unset'] = {'assessmentLease': ''}
    await database.gamma_generations.update_one({'id': ident}, update)
    return summary
