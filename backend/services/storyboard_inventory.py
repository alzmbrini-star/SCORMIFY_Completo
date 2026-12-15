"""Owner-scoped read-only inventory. No leases, writes, provider or generation calls."""
import copy
import hashlib
import json
from decimal import Decimal, ROUND_CEILING
from services.storyboard_jobs import input_fingerprint, run_is_live


def planned_batches(structure):
    from services.ai_agent import _build_storyboard_batches
    flat=[dict(slide,moduleName=module.get('title','')) for module in structure.get('modules',[]) for slide in module.get('slides',[])]
    if len(flat)>500:raise ValueError('Inventário limitado a 500 slides; divida a estrutura para revisar.')
    if structure.get('guidedPath') or any(s.get('assessmentRequest') for s in flat):
        batches=[];regular=[]
        for item in flat:
            if item.get('guidedRequest') or item.get('assessmentRequest'):
                batches.extend(_build_storyboard_batches(regular));regular=[];batches.append([item])
            else:regular.append(item)
        batches.extend(_build_storyboard_batches(regular))
        return flat,batches
    return flat,_build_storyboard_batches(flat)


def validate_saved(slides, source, adaptive):
    from services.teaching_copy import validate_lesson
    from services.adaptive_assessment import validate_generated_levels
    if not isinstance(slides,list) or len(slides)!=len(source):raise ValueError('Lote incompleto.')
    for slide in slides:
        if not isinstance(slide,dict):raise ValueError('Slide inválido.')
        validate_lesson(copy.deepcopy(slide))
        if slide.get('type')=='quiz':validate_generated_levels(slide.get('quizQuestions',[]),adaptive)
        if adaptive:
            for key in ('assessmentActivity','guidedActivity'):
                spec=slide.get(key) or {}
                if spec.get('questions'):
                    validate_generated_levels(spec['questions'],True)
                    if spec.get('adaptiveMode') is not True:raise ValueError('Configuração adaptativa exige revisão.')


async def inventory(database, session, exchange, model='gpt-4o', simulator_model='gpt-4o', simulator_provider='openai'):
    from services.agent_language import normalize_structure_language
    from services.storytelling import plan_storytelling
    original=copy.deepcopy(session)
    config=original.get('config') or {}
    source=original.get('structure') or {}
    fingerprint=input_fingerprint(original.get('contentText',''),source,config)
    structure=plan_storytelling(normalize_structure_language(source,config),config)
    flat,batches=planned_batches(structure)
    if not flat:raise ValueError('A estrutura não contém slides para consultar.')
    run=await database.agent_storyboard_runs.find_one({'_id':session['id']}) or {}
    cache=(run.get('cacheKey') if run.get('fingerprint')==fingerprint else None) or fingerprint
    rows=[]
    full=(original.get('storyboard') or {}).get('slides') or []
    offset=0
    for index,batch in enumerate(batches,1):
        key=hashlib.sha256((session['id']+':'+cache+':'+str(index)).encode()).hexdigest()
        saved=await database.agent_storyboard_batches.find_one({'_id':key,'sessionId':session['id']})
        row={'batch':index,'slides':[{'number':offset+j+1,'title':s.get('title',''),'type':s.get('type','')} for j,s in enumerate(batch)],'status':'missing','sourceImageOnly':all(s.get('sourceImageOnly') for s in batch)}
        ids=[s.get('id') for s in batch]
        if len(full)==len(flat) and all(s.get('id')==t.get('id') for s,t in zip(full[offset:offset+len(batch)],batch)):
            saved={'sourceIds':ids,'slides':full[offset:offset+len(batch)]}
        if saved is not None:
            try:
                if saved.get('sourceIds')!=ids:raise ValueError('Os slides salvos não correspondem à estrutura atual.')
                validate_saved(saved.get('slides'),batch,config.get('adaptiveAssessments') is True)
                row['status']='reusable'
            except (ValueError,TypeError,KeyError) as exc:
                row.update(status='review_required',reason=str(exc)[:300])
        else:
            candidate=await database.agent_storyboard_batches.find_one({'_id':key+':candidate','sessionId':session['id']},{'_id':1})
            if candidate is not None:
                # Never quote a paid replacement for an existing response without review.
                row.update(status='response_saved_review',reason='Resposta recebida preservada; revisar sem reenvio pago.')
        offset+=len(batch)
        rows.append(row)
    missing=[r for r in rows if r['status']=='missing']
    reusable=sum(r['status']=='reusable' for r in rows)
    review=len(rows)-len(missing)-reusable
    calls=0;issues=[]
    local=config.get('contentMode')=='didactic_structuring'
    for row in missing:
        if local or row['sourceImageOnly']:continue
        # A simulator has up to three first-pass text stages: rules, visual plan,
        # and coherence review. No raster images, paid repairs or retries included.
        simulator=any(s['type']=='simulator' for s in row['slides'])
        calls+=3 if simulator else 1
        if simulator and (simulator_provider!='openai' or simulator_model!='gpt-4o'):
            issues.append('Tarifa do modelo próprio dos simuladores não suportada nesta cotação.')
    if calls and model!='gpt-4o':issues.append('Tarifa do modelo de texto não suportada nesta cotação.')
    if review:issues.append('Há respostas salvas que precisam de revisão; não serão orçadas novamente como geração.')
    if run_is_live(run):issues.append('Execução ativa: aguarde antes de fechar o orçamento.')
    if not exchange.get('available'):issues.append('Cotação USD/BRL indisponível.')
    # Conservative explicitly bounded dispatch envelope, not a token-use prediction.
    unit=Decimal('0.41')  # 100k input at $2.50/M + 16k output at $10/M.
    usd=unit*calls
    brl=float((usd*Decimal(str(exchange['rate']))).quantize(Decimal('.01'),rounding=ROUND_CEILING)) if exchange.get('available') else None
    quote={'complete':not issues,'maximumCalls':calls,'inputTokenCap':100000,'outputTokenCap':16000,
           'unitUsd':float(unit),'usd':float(usd),'brl':brl if not issues else None,'knownSubtotalBrl':brl,
           'issues':list(dict.fromkeys(issues)),'exchange':exchange,'model':model,
           'tariffSource':'https://developers.openai.com/api/docs/models/gpt-4o',
           'basis':'Provisão máxima: uma tentativa por etapa de texto, até 100.000 tokens de entrada e 16.000 de saída por chamada. Simulador inclui até três etapas. Sem retries, imagens, áudio, vídeo ou conclusão dos cenários. Não inclui tributos e variação cambial; não é fatura nem aprovação. A execução deverá impor estes limites antes de qualquer envio.'}
    revision=hashlib.sha256(json.dumps({'fingerprint':fingerprint,'cache':cache,'rows':rows,'quote':quote},sort_keys=True,default=str).encode()).hexdigest()
    return {'sessionId':session['id'],'readOnly':True,'structurePreserved':True,'totalSlides':len(flat),
            'totalBatches':len(rows),'reusableBatches':reusable,'missingBatches':len(missing),'reviewBatches':review,
            'rows':rows,'quote':quote,'revision':revision,'generated':False,'approved':False,
            'notice':'Consulta somente de leitura. Não reserva saldo, não renova execuções e não chama IA. Tentativas anteriores não são faturadas novamente nesta consulta; eventual custo anterior não é estorno.'}
