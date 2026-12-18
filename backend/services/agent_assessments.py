"""Opt-in canonical assessments outside the guided-path course mode."""
import copy
import uuid


def assessment_request(source, count=3, images=True):
    return {'id': 'assessment_' + uuid.uuid4().hex[:16], 'type': 'interactive_assessment',
            'title': 'Avaliação interativa — ' + str(source.get('title') or 'Conteúdo estudado'),
            'purpose': 'Verificar a compreensão com questões contextualizadas e imagens de apoio.',
            'assessmentRequest': {'questionCount': count, 'images': images},
            'sourceExcerpt': source.get('sourceExcerpt') or source.get('purpose') or source.get('notes') or '',
            'sourceRefs': source.get('sourceRefs', []), 'estimatedDuration': 120}


def plan_assessments(structure, config):
    if not (config.get('enabledResources') or {}).get('interactive_assessment'):
        return structure
    for module in structure.get('modules', []):
        slides = module.get('slides', [])
        if any(s.get('assessmentRequest') for s in slides):
            continue
        teaching = [s for s in slides if s.get('type') not in ('title', 'cover', 'summary', 'quiz') and not s.get('sourceImageOnly')]
        if not teaching:
            continue
        source = {'title': module.get('title'), 'sourceExcerpt': '\n\n'.join(
            s.get('sourceExcerpt') or s.get('purpose') or s.get('title', '') for s in teaching),
            'sourceRefs': list(dict.fromkeys(r for s in teaching for r in s.get('sourceRefs', [])))}
        request = assessment_request(source, config.get('assessmentQuestionCount', 3), config.get('assessmentImages', True))
        if config.get('adaptiveAssessments') is True:
            request['assessmentRequest'].update(adaptiveMode=True,questionCount=max(3,request['assessmentRequest']['questionCount']))
        request['moduleName'] = module.get('title', '')
        end = next((i for i, s in enumerate(slides) if s.get('type') == 'summary'), len(slides))
        slides.insert(end, request)
    structure['totalSlides'] = sum(len(m.get('slides', [])) for m in structure.get('modules', []))
    return structure


def media_options(slide, media):
    """Absent settings retain the author's approved storyboard; no implicit opt-in."""
    base = slide.get('assessmentRequest') or {}
    if base.get('presentation')=='traditional':
        chosen=media.get('interactiveAssessment') or {}
        count=chosen.get('questionCount',base.get('questionCount',3));enabled=chosen.get('enabled',True)
        if type(count) is not int or not 1<=count<=10 or type(enabled) is not bool:raise ValueError('Escolha de 1 a 10 questões para o Quiz tradicional.')
        if chosen.get('images') is True or chosen.get('adaptiveMode') is True:raise ValueError('Quiz tradicional e Avaliação com Imagens são formatos separados; não há conversão implícita.')
        return {'enabled':enabled,'questionCount':count,'images':False,'presentation':'traditional','adaptiveMode':False}
    if slide.get('adaptiveMode') is True and 'adaptiveMode' not in base:
        base={**base,'adaptiveMode':True}
    options = media.get('interactiveAssessment')
    if not isinstance(options, dict):
        options = {'enabled': bool(slide.get('assessmentRequest')), 'questionCount': base.get('questionCount', 3), 'images': base.get('images', True), **({'adaptiveMode':True} if base.get('adaptiveMode') is True else {})}
    elif 'adaptiveMode' not in options and base.get('adaptiveMode') is True:
        options = {**options,'adaptiveMode':True}
    if type(options.get('enabled')) is not bool or type(options.get('images', True)) is not bool:
        raise ValueError('Escolha se a avaliação e as imagens estão habilitadas.')
    if 'adaptiveMode' in options and type(options['adaptiveMode']) is not bool:
        raise ValueError('Escolha se a avaliação adaptativa está habilitada.')
    count = options.get('questionCount', 3)
    if options.get('contextScope','slide') not in ('slide','module'):
        raise ValueError('Escolha o contexto da tela ou do módulo completo.')
    if type(count) is not int or not 1 <= count <= 10:
        raise ValueError('Escolha de 1 a 10 questões por avaliação interativa.')
    return {**options, 'questionCount': count, 'images': options.get('images', True)}


async def generate_assessment(source, context, ask, options=None):
    from services.guided_path import generate_activity
    options = options or media_options(source, {})
    request = {**source, 'guidedRequest': 'assessment', 'guidedUnitId': 'assessment_unit'}
    path = {'units': [{'id': 'assessment_unit', 'title': source.get('moduleName') or source['title']}],
            'questionsPerUnit': options['questionCount'], 'assessmentImages': options['images'], 'adaptiveMode':options.get('adaptiveMode') is True,
            'variedQuestionTypes': options['images']}
    if options.get('singleAttempt') is True:path['singleAttempt']=True
    spec = await generate_activity(request, path, context, ask)
    spec['imagesEnabled'] = options['images']
    spec['adaptiveMode'] = options.get('adaptiveMode') is True
    return spec


def render_assessment(spec, width=1920, height=820):
    from services.assessment_renderer import assessment_element
    element = assessment_element(copy.deepcopy(spec['questions']), spec['title'], False, width, height)
    if spec.get('adaptiveMode') is True:
        from services.assessment_renderer import refresh_assessment_documents
        element['assessmentConfig']['adaptiveMode']=True
        refresh_assessment_documents({'course':{'slides':[{'elements':[element]}]}})
    element['agentAssessment'] = {'imagesEnabled': spec.get('imagesEnabled', True)}
    if spec.get('moduleSourceBinding'):element['agentAssessment']['moduleSourceBinding']=copy.deepcopy(spec['moduleSourceBinding'])
    return element


async def apply_media_assessments(project_slides, storyboard_slides, media, ask, traditional_questions=None):
    """Append after the source lesson; only explicitly selected quizzes are replaced."""
    if len(project_slides)!=len(storyboard_slides):
        raise ValueError('A numeração dos slides mudou antes de preparar as avaliações. Nenhum conteúdo foi descartado.')
    result = []
    for index, (slide, source) in enumerate(zip(project_slides, storyboard_slides)):
        options = media_options(source, media.get(str(index), {}))
        module_binding=None
        if options['enabled'] and options.get('contextScope')=='module':
            from services.module_assessment_context import prepare
            module_source,module_context,module_binding=prepare(storyboard_slides,index)
        if options.get('presentation')=='traditional':
            if not options['enabled']:continue
            if traditional_questions is None:raise ValueError('Banco do Quiz tradicional indisponível antes de qualquer chamada.')
            context=assessment_context(source)
            request=assessment_request(source,options['questionCount'],False)
            request['moduleName']=source.get('moduleName','')
            spec=await generate_assessment(request,context,ask,options)
            from services.traditional_derived_quiz import render
            element,ids=render(spec,source,traditional_questions)
            result.append({**slide,'elements':[element],'quizQuestionIds':ids,'contentType':'quiz','duration':120})
            continue
        if source.get('derivedActivity') in ('quiz','image_assessment') and not options['enabled']:continue
        if source.get('derivedActivity')=='scenario' and media.get(str(index),{}).get('scenarioEnabled') is False:continue
        if source.get('guidedActivity'):
            override = media.get(str(index), {}).get('interactiveAssessment')
            if isinstance(override,dict) and source['guidedActivity'].get('questions'):
                for element in slide.get('elements',[]):
                    if element.get('assessmentConfig'):
                        element['agentAssessment']={'imagesEnabled':options['images']}
                        if 'adaptiveMode' in override:
                            from services.assessment_renderer import refresh_assessment_documents
                            element['assessmentConfig']['adaptiveMode']=override['adaptiveMode'] is True
                            refresh_assessment_documents({'course':{'slides':[{'elements':[element]}]}})
            result.append(slide)
            continue
        existing = source.get('assessmentActivity')
        if existing or options['enabled']:
            if existing and options['enabled'] and reusable_assessment(existing, options):
                spec = copy.deepcopy(existing)
                spec['imagesEnabled'] = options['images']
            elif options['enabled']:
                request_source=source
                if options.get('contextScope')=='module':
                    request_source,context=module_source,module_context
                else:context = assessment_context(source)
                request = assessment_request(request_source, options['questionCount'], options['images'])
                request['moduleName'] = source.get('moduleName', '')
                spec = await generate_assessment(request, context, ask, options)
            else:
                continue  # Explicitly omit this planned assessment; source lessons are elsewhere.
            spec['adaptiveMode']=options.get('adaptiveMode') is True
            if module_binding:spec['moduleSourceBinding']=module_binding
            if source.get('derivedActivity') in ('quiz','image_assessment'):spec['title']=source['title']
            assessment_slide = {**slide, 'id': 'slide_' + uuid.uuid4().hex[:16], 'title': spec['title'],
                                'elements': [render_assessment(spec)], 'quizQuestionIds': [], 'duration': 120,
                                'background':'#f4f8fc','backgroundImage':None,'backgroundOpacity':None,
                                'contentType':'interactive_assessment','sourceImageOnly':False,'sourceImage':None,
                                'audio':[], 'notes':spec['instructions']}
            if not existing and source.get('type') != 'quiz':
                result.append(slide)
            result.append(assessment_slide)
        else:
            result.append(slide)
    for index,slide in enumerate(result):
        slide['order']=index
    return result


def reusable_assessment(spec, options):
    """Never label a saved uniform-difficulty bank as a varied adaptive bank."""
    questions = spec.get('questions') or []
    if len(questions) != options['questionCount']:
        return False
    if options.get('adaptiveMode') is True:
        from services.adaptive_assessment import validate_generated_levels
        try:
            validate_generated_levels(questions, True)
        except ValueError:
            return False
    return True


def assessment_context(source):
    """Send teaching semantics and saved questions, never the executable player."""
    import json
    from services.teaching_copy import visible_teaching_text
    if source.get('derivedActivity'):
        return str(source.get('sourceExcerpt') or '')
    parts = [str(source.get(k) or '') for k in ('sourceExcerpt', 'notes', 'purpose')]
    existing = (source.get('assessmentActivity') or {}).get('questions') or source.get('quizQuestions') or []
    if existing:
        parts.append(json.dumps({'existingQuestions': existing}, ensure_ascii=False))
    else:
        for element in source.get('elements') or []:
            if element.get('type') in ('text', 'html'):
                parts.append(visible_teaching_text(str(element.get('htmlContent') or element.get('content') or element.get('text') or '')))
    return '\n\n'.join(part for part in parts if part.strip())
