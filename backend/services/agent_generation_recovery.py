"""Strict recovery of the pre-assessment checkpoint, never unknown paid sends."""
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from services.agent_generation_budget import revision


def scenario_request(slide, config, module_name=''):
    for el in slide.get('elements') or []:
        if el.get('type') == 'scenario' or el.get('scenarioTheme'):
            return {'theme': el.get('scenarioTheme', slide.get('title', module_name)),
                    'objectives': el.get('scenarioObjectives', config.get('objectives', '')),
                    'audience': el.get('scenarioAudience', config.get('audience', '')),
                    'reviewScript': str(el.get('content') or '')}
    return {'theme': slide.get('title', module_name), 'objectives': config.get('objectives', ''),
            'audience': config.get('audience', '')}


def verify_checkpoint(session, project, assets, scenarios, prompt_builder, media=None, authorize_additional=False):
    """Pure proof: every already reserved operation must have compatible output."""
    approval = session.get('generationBudgetApproval') or {}
    blocked = lambda reason: {'available': False, 'reason': reason}
    if not approval.get('consumedAt') or approval.get('revision') != revision(session, media):
        return blocked('A configuração mudou ou não há plano utilizado compatível.')
    if (not project or project.get('id') != session.get('projectId') or project.get('agentSessionId') != session['id']
            or project.get('status') != 'error' or project.get('userId') != session.get('userId')):
        return blocked('A retomada exige o projeto parcial original, com acesso e erro confirmados.')
    if session.get('step') == 'generating_course': return blocked('A tarefa ainda está em andamento.')
    operations = session.get('generationPaidOperations') or []
    if any(op.get('kind') == 'comic_panel_image' for op in operations):
        return blocked('Já houve envio de quadro com caricatura. A retomada protegida não confirma esse tipo de resultado; nenhuma tentativa será repetida.')
    counts = Counter()
    for op in operations:
        kind = op.get('kind')
        if kind not in ('image', 'scenario_text', 'assessment_text') or op.get('ordinal') != counts[kind] + 1:
            return blocked('Há uma operação desconhecida ou adaptação já enviada; não será repetida.')
        counts[kind] += 1
    slides = (session.get('storyboard') or {}).get('slides') or []
    selected = media if media is not None else session.get('mediaConfig') or {}
    expected = set()
    reused_scenarios = []
    config = session.get('config') or {}
    project_id = project['id']
    for index, slide in enumerate(slides):
        if slide.get('type') == 'scenario':
            if slide.get('derivedActivity')=='scenario' and selected.get(str(index),{}).get('scenarioEnabled') is False:continue
            request = scenario_request(slide, config, slide.get('moduleName', ''))
            matches = [s for s in scenarios if s.get('project_id') == project_id and s.get('config') == request and s.get('nodes')]
            if len(matches) != 1: return blocked('Um cenário pronto não foi localizado de forma inequívoca.')
            doc = matches[0]
            urls = {n.get('imageUrl') for n in doc['nodes'] if n.get('imageUrl')}
            if len(urls) != 1: return blocked('A ilustração já enviada do cenário não foi confirmada.')
            match = re.fullmatch(r'/api/projects/' + re.escape(project_id) + r'/assets/(ai_img_[a-f0-9]{12}\.png)', urls.pop())
            if not match: return blocked('Imagem do cenário fora do projeto parcial.')
            expected.add(match[1]); reused_scenarios.append(doc['id'])
        if slide.get('didacticSourceBlocks') and selected.get(str(index),{}).get('type','none')!='ai_image':continue
        if (slide.get('type', 'content') not in ('content', 'title')
                or any(slide.get(k) for k in ('guidedActivity', 'assessmentActivity', 'sourceImageOnly'))
                or (slide.get('type') == 'title' and str(index) not in selected)):
            continue
        if selected.get(str(index), {}).get('type', 'ai_image') != 'ai_image':
            return blocked('Esta retomada não aceita outro tipo de mídia.')
        prompt = prompt_builder(selected.get(str(index),{}).get('didacticImagePrompt') or slide.get('imageKeywords', slide.get('title', 'education')), slide)
        expected.add('ai_img_' + hashlib.md5(prompt.encode(), usedforsecurity=False).hexdigest()[:12] + '.png')
    if counts['image'] != len(expected) or counts['scenario_text'] != len(reused_scenarios):
        return blocked('Há envio pago sem resultado confirmado. Não será gerado novamente.')
    if not expected.issubset(set(assets)):
        return blocked('Falta um arquivo já gerado no armazenamento; recuperação bloqueada sem reconversão.')
    q = approval['quote']
    quantities = {i['kind']: i['quantity'] for i in q['items']}
    extra = approval.get('additionalAssessmentAttempt') or {}
    extra_valid = (extra.get('afterOperations') == operations and extra.get('revision') == approval['revision']
                   and extra.get('count') == 1)
    needs_approval = counts['assessment_text'] > 0 and not extra_valid
    # Only the first extra adaptation is supported. Prior sends stay charged in
    # the reference ledger, even when their outcome is uncertain.
    if counts['assessment_text'] and (counts['assessment_text'] != 1 or quantities.get('assessment_text') != 1):
        return blocked('Outra tentativa já foi enviada; não haverá repetição automática.')
    pending_images = quantities.get('assessment_image', 0)
    pending_text = quantities.get('assessment_text', 0)
    planned = sum(Decimal(str(op['reservedUsd'])) for op in operations)
    remaining = Decimal(str(q['pricing']['contextual_image']['unitUsd'])) * pending_images
    remaining += Decimal(str(q['pricing'].get('assessment_text', {}).get('unitUsd', 0))) * pending_text
    pending_audio=quantities.get('narration_character',0)
    remaining += Decimal(str(q['pricing'].get('narration_character',{}).get('unitUsd',0)))*pending_audio
    fx = Decimal(str(q['exchange']['rate']))
    if (planned + remaining) * fx > Decimal(str(approval['ceilingBrl'])):
        return blocked('Os itens pendentes excedem o limite original aprovado.')
    value = {'available': True, 'projectId': project_id, 'readyImages': sorted(expected),
             'scenarioIds': reused_scenarios, 'reusedImages': len(expected), 'reusedScenarios': len(reused_scenarios),
             'pendingImages': pending_images, 'pendingAssessmentCalls': pending_text,
             'pendingNarrationCharacters':pending_audio,
             'remainingEstimatedBrl': round(float(remaining * fx), 2), 'ceilingBrl': approval['ceilingBrl'],
             'reason': 'Reutiliza arquivos e cenários confirmados. Não repete envios pagos ou altera cursos existentes.'}
    if needs_approval and not authorize_additional:
        value.update(available=False, requiresAdditionalApproval=True,
                     reason='Uma adaptação já foi enviada. Autorize explicitamente uma única tentativa adicional; o envio anterior continua incluído no limite original.')
    from services.agent_saved_game import proposal
    try:value['savedGameProposal']=proposal(session.get('storyboard') or {})
    except ValueError as exc:return blocked(str(exc))
    value['id'] = hashlib.sha256(json.dumps({'plan': approval['id'], 'revision': approval['revision'], 'operations': operations, 'recovery': value}, sort_keys=True).encode()).hexdigest()
    return value


async def prepare_checkpoint(session, database, media=None, authorize_additional=False):
    from services.ai_agent import _build_contextual_image_prompt
    project_id = session.get('projectId')
    project = await database.projects.find_one({'id': project_id}, {'_id': 0, 'course': 0})
    names = [a['filename'] async for a in database.project_assets.find(
        {'project_id': project_id, 'data': {'$exists': True, '$ne': ''}}, {'_id': 0, 'filename': 1})]
    scenarios = [s async for s in database.scenarios.find({'project_id': project_id}, {'_id': 0})]
    return verify_checkpoint(session, project, names, scenarios, _build_contextual_image_prompt, media, authorize_additional)
