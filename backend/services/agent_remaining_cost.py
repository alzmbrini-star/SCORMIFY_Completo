"""Read-only, remaining-work quote. Never invokes a model or mutates a session.

Prices must identify the same model used by the generator. Unknown prices are
missing data, not free work. Existing storyboard text/questions are not billed
again. A quote is neither approval nor an enforced provider spending limit.
"""
import copy
import hashlib
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_CEILING

from services.agent_assessments import media_options, reusable_assessment


def money(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() and n >= 0 else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def rounded(value, places='0.01'):
    return float(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def quote(session, exchange, rates, media_config=None, include_assessment_images=False):
    """Rates: {kind: {model, unitUsd, source}}; explicit model matching required."""
    config = session.get('config') or {}
    from services.comic_course import validate_media as validate_comic_media
    from services.comic_portraits import PANEL_KIND, bindings as portrait_bindings, panel_names
    validate_comic_media(session, media_config if media_config is not None else session.get('mediaConfig') or {})
    slides = (session.get('storyboard') or {}).get('slides') or []
    media = media_config if media_config is not None else session.get('mediaConfig') or {}
    from services.module_assessment_context import plans,binding_revision
    bindings=plans(slides,media)
    rates=copy.deepcopy(rates)
    if bindings:
        import math
        tariff=rates.get('assessment_text') or {}
        if tariff.get('model')!='gpt-4o' or money(tariff.get('unitUsd')) is None:
            raise ValueError('Contexto por módulo exige tarifa GPT-4o verificada para recalcular a provisão de entrada.')
        cap=math.ceil((max(b['contextTokens'] for b in bindings)+4000)/1000)*1000
        unit=max(money(tariff['unitUsd']),(Decimal(cap)*Decimal('2.5')+Decimal(6000)*10)/1000000)
        rates['assessment_text']={**tariff,'unitUsd':float(unit),'inputTokenCap':cap,
            'basis':f'Contexto integral por módulo: até {cap} tokens de entrada (texto medido + 4.000 de margem para instruções/esquema), a US$ 2,50/milhão; 6.000 de saída a US$ 10/milhão. Sem corte; acima do limite, bloqueia antes do envio.'}
    from services.didactic_structuring import validate_media
    validate_media(session,media)
    quantities = {'content_image': 0, 'assessment_image': 0, 'scenario_image': 0,
                  'scenario_text': 0, 'assessment_text': 0, 'narration_character': 0,
                  'leonardo_image': 0}
    unknown = []
    references = portrait_bindings(session)
    reference_panels = 0
    from services.agent_narration import plan
    try:narration=plan(session.get('storyboard') or {},config,media)
    except ValueError as exc:narration=[];unknown.append(str(exc))
    quantities['narration_character']=sum(len(t['text']) for t in narration)
    saved_questions = 0
    for index, slide in enumerate(slides):
        selected = media.get(str(index), {})
        kind = selected.get('type', 'ai_image')
        if slide.get('didacticSourceBlocks'):kind=selected.get('type','none')
        eligible = (slide.get('type', 'content') in ('content', 'title')
                    and not any(slide.get(k) for k in ('guidedActivity', 'assessmentActivity', 'sourceImageOnly'))
                    and (slide.get('type') != 'title' or str(index) in media))
        if eligible:
            if kind == 'ai_image':
                if config.get('visualCourseMode') == 'comic_course' and slide.get('type') == 'content':
                    for panel in slide['comicLesson']['panels']:
                        if references and panel_names(panel, references):
                            reference_panels += 1
                        else:
                            quantities['content_image'] += 1
                else:
                    quantities['content_image'] += 1
            elif kind == 'leonardo': quantities['leonardo_image'] += 1
            elif kind in ('kling', 'heygen', 'heygem'): unknown.append('Mídia paga: ' + kind)
        if slide.get('type') == 'scenario' and not (slide.get('derivedActivity')=='scenario' and selected.get('scenarioEnabled') is False):
            quantities['scenario_text'] += 1
            quantities['scenario_image'] += 1
        options = media_options(slide, selected)
        if options.get('enabled'):
            count = options['questionCount']
            existing = slide.get('assessmentActivity') or {}
            saved = options.get('presentation')!='traditional' and reusable_assessment(existing, options)
            if saved: saved_questions += count
            else: quantities['assessment_text'] += 1
            if options['images'] or (include_assessment_images and options.get('presentation')!='traditional'):
                quantities['assessment_image'] += count
    labels = {'content_image': 'Imagens dos conteúdos', 'assessment_image': 'Imagens das avaliações',
              'scenario_image': 'Imagens dos cenários', 'scenario_text': 'Conclusão dos cenários interativos',
              'assessment_text': 'Questões ainda não preparadas', 'narration_character': 'Narração (caracteres)',
              'leonardo_image': 'Imagens Leonardo'}
    if config.get('visualCourseMode') == 'comic_course':
        labels['content_image'] = 'Ilustrações dos quadrinhos (por quadro) e capa selecionada'
    if reference_panels:
        quantities[PANEL_KIND] = reference_panels
        labels[PANEL_KIND] = 'Quadros HQ com caricaturas já aprovadas'
    else:
        rates.pop(PANEL_KIND, None)
    fx = money(exchange.get('rate')) if exchange.get('available') else None
    if fx == 0: fx = None
    items = []
    for kind, quantity in quantities.items():
        price_kind = 'contextual_image' if kind in ('content_image', 'assessment_image', 'scenario_image') else kind
        tariff = rates.get(price_kind) or {}
        price = money(tariff.get('unitUsd'))
        if not tariff.get('model') or not tariff.get('source'): price = None
        usd = price * quantity if quantity and price is not None else Decimal(0) if not quantity else None
        items.append({'kind': kind, 'label': labels[kind], 'quantity': quantity,
                      'model': tariff.get('model'), 'source': tariff.get('source'),
                      'unitUsd': float(price) if price is not None else None,
                      'usd': rounded(usd, '0.000001') if usd is not None else None,
                      'brl': (float((usd * fx).quantize(Decimal('0.01'), rounding=ROUND_CEILING))
                              if config.get('visualCourseMode')=='comic_course' else rounded(usd * fx))
                             if usd is not None and fx is not None else None})
    missing = [i['label'] for i in items if i['quantity'] and i['usd'] is None] + unknown
    complete = bool(slides) and not missing and fx is not None
    usd = sum(Decimal(str(i['usd'])) for i in items if i['usd'] is not None)
    # Sum the displayed BRL rows, so their total always reconciles to the cent.
    total = rounded(sum(Decimal(str(i['brl'])) for i in items)) if complete else None
    payload = {'version': 'remaining-work-v2-saved-narration', 'totalSlides': len(slides), 'items': items,
               **({'assessmentBindings':bindings,'assessmentBindingRevision':binding_revision(slides,media)} if bindings else {}),
               **({'comicPortraitPanels':reference_panels, 'comicPortraitsReused':len(references)} if reference_panels else {}),
               'narration':{'slides':len(narration),'characters':quantities['narration_character'],'source':'saved-script',
                   'scripts':[{'slide':t['sourceIndex']+1,'title':t['slideTitle'],'characters':len(t['text']),'hash':t['scriptHash']} for t in narration]},
               'complete': complete, 'estimatedBrl': total,
               'estimatedUsd': rounded(usd, '0.000001') if complete else None,
               'missingPrices': missing, 'exchange': copy.deepcopy(exchange),
               'pricing': copy.deepcopy(rates),
               'suggestedReserveBrl': rounded(Decimal(str(total)) * Decimal('.20')) if complete else None,
               'reused': {'storyboardSlides': len(slides), 'assessmentQuestions': saved_questions},
               'proposalOnly': bool(include_assessment_images),
               'notice': 'Consulta sem IA, geração, aprovação ou alteração do rascunho. '
                         'Reutiliza textos e questões salvos. Estimativa, não fatura ou teto garantido. '
                         'Itens sem tarifa não são gratuitos; nenhum total completo é apresentado enquanto faltarem valores. '
                         'Provisões de tokens são estimativas, não limites técnicos de saída. '
                         'A reserva opcional de 20% não autoriza novas tentativas, trocas de provedor ou geração. '
                         'Impostos, spread do meio de pagamento e falhas/fallbacks não estão incluídos.'}
    payload['id'] = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
    return payload


def configured_rates(environ):
    """Never silently reuse a price from a different configured model."""
    try:
        configured = json.loads(environ.get('AGENT_ESTIMATE_RATES_JSON', '{}'))
        if not isinstance(configured, dict): return {}
    except (ValueError, TypeError):
        return {}
    image_model = (environ.get('OPENAI_IMAGE_MODEL', 'gpt-image-2') if environ.get('OPENAI_API_KEY')
                   else 'gemini-3-pro-image-preview' if environ.get('EMERGENT_LLM_KEY')
                   else 'leonardo')
    scenario_model = ((environ.get('OPENAI_SCENARIO_MODEL') or environ.get('OPENAI_TEXT_MODEL') or 'gpt-4o')
                      if environ.get('OPENAI_API_KEY') else environ.get('GEMINI_SCENARIO_MODEL') or 'gemini-2.5-flash')
    models = {'contextual_image': image_model, 'scenario_text': scenario_model,
              'assessment_text': environ.get('OPENAI_TEXT_MODEL', 'gpt-4o'),
              'narration_character': 'eleven_multilingual_v2', 'leonardo_image': 'leonardo'}
    defaults = {}
    defaults['narration_character']={'model':'eleven_multilingual_v2','unitUsd':.00008,'checkedAt':'2026-12-15',
        'source':'https://elevenlabs.io/pricing/api',
        'basis':'Referência pública API Multilingual v2: US$ 0,08 por 1.000 caracteres dos roteiros salvos completos. Não consulta plano, saldo ou contrato; impostos e condições da conta podem variar.'}
    # Verified default production configuration only. Do not apply these amounts
    # to another model, resolution or quality. Prompt allowance is explicitly a
    # provision, NOT a purported image provider fixed unit tariff.
    if (image_model == 'gpt-image-2' and environ.get('OPENAI_API_KEY')
            and environ.get('OPENAI_IMAGE_SIZE', '1536x1024') == '1536x1024'
            and environ.get('OPENAI_IMAGE_QUALITY', 'medium') == 'medium'):
        defaults['contextual_image'] = {
            'model': image_model, 'unitUsd': .051, 'checkedAt': '2026-12-09',
            'source': 'https://developers.openai.com/api/docs/guides/image-generation#historical-output-costs',
            'basis': 'Saída GPT-Image-2 medium 1536×1024: referência US$ 0,041; '
                     'provisão adicional de US$ 0,010 por imagem para o pedido de texto. '
                     'A provisão não é tarifa oficial nem teto técnico.'}
    if scenario_model == 'gpt-4o' and environ.get('OPENAI_API_KEY'):
        defaults['scenario_text'] = {
            'model': scenario_model, 'unitUsd': .09, 'checkedAt': '2026-12-09',
            'source': 'https://developers.openai.com/api/docs/models/gpt-4o',
            'basis': 'Estimativa por cenário: 4.000 tokens de entrada a US$ 2,50/milhão '
                     'e 8.000 de saída a US$ 10/milhão. Não são limites técnicos da geração.'}
    if models['assessment_text'] == 'gpt-4o' and environ.get('OPENAI_API_KEY'):
        defaults['assessment_text'] = {
            'model': 'gpt-4o', 'unitUsd': .07, 'checkedAt': '2026-12-09',
            'source': 'https://developers.openai.com/api/docs/models/gpt-4o',
            'basis': 'Por avaliação a adaptar: provisão de 4.000 tokens de entrada e 6.000 de saída. '
                     'Questões com níveis 1, 2 e 3 e reforço já válidos são reutilizadas sem chamada de texto.'}
    configured = {**defaults, **configured}
    result = {k: copy.deepcopy(v) for k, v in configured.items()
              if isinstance(v, dict) and k in models and v.get('model') == models[k]}
    from services.comic_portraits import PANEL_KIND, panel_rate
    if tariff := panel_rate(environ):
        result[PANEL_KIND] = tariff
    return result
