"""Optional revision-bound, single-run paid plan for approved Agent budgets.

Reserves planned reference amounts before sending; never retries or falls back.
This is not an invoice/FX/tax guarantee. Ambiguous sends stay consumed.
"""
import contextvars
import hashlib
import json
from decimal import Decimal,ROUND_CEILING

active_budget = contextvars.ContextVar('agent_generation_budget', default=None)
LEDGER_KINDS = ('image', 'scenario_text', 'assessment_text', 'narration_character', 'comic_panel_image')


def adaptive_response_format(varied=False):
    """Exact three-level structure; substantive validation still runs afterwards."""
    fields = {k: {'type': 'string'} for k in ('title', 'prompt', 'explanation', 'learningObjective', 'reinforcement')}
    fields.update(options={'type': 'array', 'items': {'type': 'string'}, 'minItems': 2, 'maxItems': 6},
                  correct={'type': 'integer'}, difficulty={'type': 'integer'})
    if varied:
        fields['type']={'type':'string','enum':['single_choice','multiple_choice','ordering','categorization']}
        fields['options']['minItems']=0
        for name in ('items','targets'):
            fields[name]={'type':'array','items':{'type':'string'},'maxItems':8}
        for name in ('correctIndices','correctOrder','itemTargets'):
            fields[name]={'type':'array','items':{'type':'integer'},'maxItems':8}
    levels = {}
    for name, level in (('easy', 1), ('intermediate', 2), ('advanced', 3)):
        properties = {**fields, 'difficulty': {'type': 'integer', 'enum': [level]}}
        levels[name] = {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}
    schema = {'type': 'object', 'properties': {'title': {'type': 'string'}, 'instructions': {'type': 'string'},
        'questions': {'type': 'object', 'properties': levels, 'required': list(levels), 'additionalProperties': False}},
        'required': ['title', 'instructions', 'questions'], 'additionalProperties': False}
    return {'type': 'json_schema', 'json_schema': {'name': 'adaptive_three_levels', 'strict': True, 'schema': schema}}


def revision(session, media=None):
    config = session.get('config') or {}
    value = {'storyboard': session.get('storyboard'),
             'media': media if media is not None else session.get('mediaConfig') or {},
             'paidConfig': {k: config.get(k) for k in ('narrationEnabled', 'narrationSlides', 'narrationVoiceId', 'narrativeMode', 'storyContext')}}
    if config.get('visualCourseMode') == 'comic_course' and session.get('comicPortraits'):
        # Bind the paid plan to the reviewed caricature, not to original photos.
        value['comicPortraits'] = session['comicPortraits']
        value['comicOptions'] = config.get('comicOptions')
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


class PaidPlan:
    def __init__(self, approval, record, previous=None, recovery=None):
        quote = approval['quote']
        self.approval=approval
        self.assessment_input_cap=4000
        if quote.get('assessmentBindings'):
            tariff=quote.get('pricing',{}).get('assessment_text') or {}
            cap=tariff.get('inputTokenCap')
            if type(cap) is not int or not 4000<=cap<=100000 or tariff.get('model')!='gpt-4o' or Decimal(str(tariff.get('unitUsd',0)))<(Decimal(cap)*Decimal('2.5')+Decimal(6000)*10)/1000000:
                raise ValueError('Provisão de contexto por módulo inválida; revise o orçamento sem enviar.')
            self.assessment_input_cap=cap
        self.limits = {i['kind']: i['quantity'] for i in quote['items']}
        extra = approval.get('additionalAssessmentAttempt') or {}
        if (recovery and extra.get('count') == 1 and extra.get('revision') == approval.get('revision')
                and extra.get('afterOperations') == previous):
            self.limits['assessment_text'] = self.limits.get('assessment_text', 0) + 1
        self.limits['image'] = sum(self.limits.get(k, 0) for k in ('content_image', 'assessment_image', 'scenario_image'))
        image_rate=(quote.get('pricing') or {}).get('contextual_image')
        image_count=sum(self.limits.get(k,0) for k in ('content_image','assessment_image','scenario_image'))
        if image_count and not image_rate:raise ValueError('Falta a tarifa verificada das imagens; revise o orçamento antes de enviar.')
        self.rates = {'image': Decimal(str(image_rate['unitUsd'])) if image_rate else Decimal(0),
                      **{k: Decimal(str(quote['pricing'][k]['unitUsd'])) for k in LEDGER_KINDS if k != 'image' and k in quote['pricing']}}
        self.ceiling = Decimal(str(approval['ceilingBrl'])) / Decimal(str(quote['exchange']['rate']))
        self.counts = {}
        self.used={}
        self.reserved = Decimal(0)
        self.record = record
        self.blocked = False
        self.recovering = bool(recovery)
        self.ready_images = set((recovery or {}).get('readyImages') or [])
        self.project_id = (recovery or {}).get('projectId')
        self.saved_game_questions={str(r['gameIndex']):r['questions'] for r in (recovery or {}).get('savedGameProposal',[]) } if (recovery or {}).get('reuseSavedQuizQuestions') is True else {}
        for event in previous or []:
            kind = event['kind']
            if event['ordinal'] != self.counts.get(kind, 0) + 1:
                raise ValueError('Registro pago inconsistente; retomada bloqueada.')
            self.counts[kind] = event['ordinal']
            self.used[kind]=self.used.get(kind,0)+event.get('units',1)
            self.reserved += Decimal(str(event['reservedUsd']))

    def reserve(self, kind,units=1,operation=None):
        count = self.counts.get(kind, 0)
        price = self.rates.get(kind)
        if type(units) is not int or units<=0:raise ValueError('Quantidade inválida; nenhum envio autorizado.')
        price=price*units if price is not None else None
        if self.blocked or price is None or self.used.get(kind,0)+units>self.limits.get(kind,0) or self.reserved + price > self.ceiling:
            raise ValueError('Plano pago esgotado ou fora do orçamento aprovado; nenhuma nova chamada foi enviada.')
        # Synchronous pre-send persistence serializes event-loop reservations.
        # Failure to persist aborts the request. Never release uncertain sends.
        event={'kind':kind,'ordinal':count+1,'units':units,'reservedUsd':float(price),'status':'reserved_before_send'}
        if operation:event['operation']=operation
        try:self.record(event)
        except Exception:self.blocked=True;raise
        self.counts[kind] = count + 1
        self.used[kind]=self.used.get(kind,0)+units
        self.reserved += price

    def narration(self,task):
        from services.agent_narration import MODEL,synthesis_args
        if self.approval.get('ledgerVersion')!=2:raise ValueError('A narração exige o limite conjunto atualizado; nenhum envio.')
        args=synthesis_args(task,task.get('voiceId'),None)
        rate=self.approval['quote']['pricing'].get('narration_character') or {}
        expected=next((s for s in self.approval['quote'].get('narration',{}).get('scripts',[])
                       if s['slide']==task.get('sourceIndex',-1)+1),None)
        if (rate.get('model')!=MODEL or not expected or expected['hash']!=task['scriptHash']
                or expected['characters']!=len(args['text'])):raise ValueError('Roteiro/modelo fora do orçamento aprovado; nenhum envio.')
        self.reserve('narration_character',len(args['text']),'narration:'+task['slideId']+':'+task['scriptHash'])

    def image(self, payload):
        if (payload.get('model'), payload.get('size'), payload.get('quality'), payload.get('n')) != ('gpt-image-2', '1536x1024', 'medium', 1):
            raise ValueError('O modelo ou qualidade da imagem mudou; revise o orçamento.')
        import tiktoken
        if len(tiktoken.get_encoding('o200k_base').encode(payload['prompt'])) > 2000:
            raise ValueError('O pedido de imagem excede a provisão aprovada; revise antes de enviar.')
        self.reserve('image')

    async def chat(self, kind, system, prompt):
        import os
        import httpx
        import tiktoken
        if kind not in ('scenario_text', 'assessment_text'):
            raise ValueError('Chamada de texto não aprovada.')
        model = (os.environ.get('OPENAI_SCENARIO_MODEL') or os.environ.get('OPENAI_TEXT_MODEL') or 'gpt-4o') if kind == 'scenario_text' else os.environ.get('OPENAI_TEXT_MODEL', 'gpt-4o')
        if model != 'gpt-4o': raise ValueError('O modelo de texto mudou; revise o orçamento.')
        structured = kind == 'assessment_text' and '[ADAPTIVE_THREE_LEVEL_SCHEMA]' in prompt
        response_format = adaptive_response_format('[VARIED_ASSESSMENT_TYPES]' in prompt) if structured else {'type': 'json_object'}
        input_cap=self.assessment_input_cap if kind=='assessment_text' else 4000
        if len(tiktoken.get_encoding('o200k_base').encode(system + '\n' + prompt + json.dumps(response_format))) + 32 > input_cap:
            raise ValueError('O pedido de texto excede a provisão aprovada; revise antes de enviar.')
        self.reserve(kind)
        try:
            async with httpx.AsyncClient(timeout=150) as client:
                response = await client.post('https://api.openai.com/v1/chat/completions',
                    headers={'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY']},
                    json={'model': model, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': prompt}],
                          'max_tokens': 8000 if kind == 'scenario_text' else 6000,
                          'temperature': .4, 'response_format': response_format})
            response.raise_for_status()
        except Exception:
            self.blocked = True
            raise
        result = response.json()['choices'][0]
        if result.get('finish_reason') != 'stop': raise ValueError('Resposta de texto incompleta; não haverá reenvio automático.')
        content = result['message'].get('content')
        if structured:
            parsed = json.loads(content)
            parsed['questions'] = [parsed['questions'][key] for key in ('easy', 'intermediate', 'advanced')]
            return json.dumps(parsed, ensure_ascii=False)
        return content


def reservation_update(session_id,approval,event,source=None):
    """One atomic ledger shared across media worker and audio threads."""
    q=approval['quote'];kind=event['kind'];units=event.get('units',1)
    limits={i['kind']:i['quantity'] for i in q['items']}
    limits['image']=sum(limits.get(k,0) for k in ('content_image','assessment_image','scenario_image'))
    rate_key='contextual_image' if kind=='image' else kind
    if kind not in LEDGER_KINDS or type(units) is not int or units<=0:
        raise ValueError('Operação fora do plano aprovado.')
    rate=Decimal(str(q['pricing'][rate_key]['unitUsd']))
    amount=int((rate*units*1000000).to_integral_value(rounding=ROUND_CEILING))
    limit=int(Decimal(str(approval['ceilingBrl']))/Decimal(str(q['exchange']['rate']))*1000000)
    if approval.get('ledgerVersion')!=2 or amount>limit or units>limits.get(kind,0):raise ValueError('Limite conjunto insuficiente; nenhum envio.')
    operation=hashlib.sha256(str(event.get('operation') or f"{kind}:{event['ordinal']}").encode()).hexdigest()
    base='generationBudgetApproval.'
    query={'id':session_id,'userId':approval['approvedBy'],base+'id':approval['id'],base+'revision':approval['revision'],
           base+'consumedAt':{'$exists':True},base+'operationIds':{'$ne':operation},
           base+'reservedMicroUsd':{'$lte':limit-amount},base+'ledgerCalls.'+kind:event['ordinal']-1,
           base+'ledgerUnits.'+kind:{'$lte':limits[kind]-units}}
    if source:query.update(source)
    stored=dict(event,operation=operation,reservedMicroUsd=amount,reservedUsd=float(Decimal(amount)/1000000))
    update={'$inc':{base+'reservedMicroUsd':amount,base+'ledgerCalls.'+kind:1,base+'ledgerUnits.'+kind:units},
            '$push':{base+'operationIds':operation,'generationPaidOperations':stored}}
    return query,update


def persist_reservation(database,session_id,approval,event,source=None):
    query,update=reservation_update(session_id,approval,event,source)
    if database.agent_sessions.update_one(query,update).matched_count!=1:
        raise ValueError('Envio duplicado, rascunho alterado ou teto conjunto atingido; nenhuma nova chamada.')
