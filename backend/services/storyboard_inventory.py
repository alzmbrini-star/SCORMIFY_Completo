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


def validate_saved(slides, source, adaptive, config=None):
    from services.teaching_copy import validate_lesson
    from services.adaptive_assessment import validate_generated_levels
    if not isinstance(slides,list) or len(slides)!=len(source):raise ValueError('Lote incompleto.')
    for slide in slides:
        if not isinstance(slide,dict):raise ValueError('Slide inválido.')
        from services.comic_course import teaching_html
        teaching_html(copy.deepcopy(slide),config or {})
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
    approval=original.get('storyboardSpendApproval') or {}
    partial_approval=original.get('partialStoryboardApproval') or {}
    matching=approval.get('fingerprint')==fingerprint and approval.get('ownerId')==original.get('userId')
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
                validate_saved(saved.get('slides'),batch,config.get('adaptiveAssessments') is True,config)
                row['status']='reusable'
            except (ValueError,TypeError,KeyError) as exc:
                row.update(status='review_required',reason=str(exc)[:300])
        else:
            from services.comic_course import enabled as comic_enabled, inspect_saved_response, candidate_response, digest
            candidate=await database.agent_storyboard_batches.find_one({'_id':key+':candidate','sessionId':session['id']},
                {'_id':1,'sourceIds':1,'response':1,'comicRepair':1,'partialRecovery':1})
            if candidate is not None:
                # Never quote a paid replacement for an existing response without review.
                row.update(status='response_saved_review',reason='Resposta recebida preservada; revisar sem reenvio pago.')
                try:
                    from services.storyboard_partial import inspect_partial, confirmed_recovery
                    if candidate.get('sourceIds')!=ids:raise ValueError('IDs da resposta incompatíveis com a estrutura.')
                    partial=inspect_partial(candidate.get('response'),batch,config)
                    # Full responses retain the established HQ repair workflow.
                    if partial['missingSlides'] or candidate.get('partialRecovery'):
                        row['partialReview']=partial
                        row['partialResponseDigest']=partial['sourceDigest']
                        recovered=confirmed_recovery(candidate,batch,config,fingerprint)
                        if recovered:
                            row.update(status='partial_saved',partialConfirmed=True,
                                reason='Recuperação parcial separada; original e rascunho preservados. Não inicia geração.')
                except (ValueError,TypeError,KeyError) as exc:
                    row['partialReviewError']=str(exc)[:600]
                if comic_enabled(config):
                    try:
                        if candidate.get('sourceIds') != ids:
                            raise ValueError('Os IDs da resposta salva não correspondem à estrutura atual.')
                        row['comicReview'] = inspect_saved_response(candidate_response(candidate),batch,config)
                        row['comicResponseDigest'] = digest(candidate.get('response'))
                        row['comicCompletionConfirmed'] = bool(candidate.get('comicRepair'))
                    except (ValueError,TypeError) as exc:
                        row['comicReviewError'] = str(exc)[:600]
                        if (len(batch)==1 and batch[0].get('type')=='flashcard' and candidate.get('sourceIds')==ids
                                and not candidate.get('comicRepair') and matching and approval.get('consumedAt')
                                and original.get('step')=='structured' and not original.get('projectId')
                                and run.get('fingerprint')==fingerprint and not run_is_live(run)):
                            from services.storyboard_flashcard_envelope import bound_preview
                            try:row['flashcardEnvelopePreview']=await bound_preview(database,original,run,approval,fingerprint,index,batch,candidate)
                            except (ValueError,TypeError,KeyError) as error:row['flashcardEnvelopeIssue']=str(error)[:300]
                    if (len(batch)==1 and batch[0].get('type')=='timeline' and candidate.get('sourceIds')==ids
                            and matching and approval.get('consumedAt') and run.get('fingerprint')==fingerprint
                            and original.get('step')=='structured' and not original.get('projectId') and not run_is_live(run)):
                        from services.storyboard_flashcard_envelope import bound_preview, bound_receipt
                        try:row['receivedTimelinePreview']=await bound_preview(database,original,run,approval,fingerprint,index,batch,candidate,'timeline')
                        except (ValueError,TypeError,KeyError) as error:
                            row['receivedTimelineIssue']=str(error)[:300]
                            try:
                                from services.storyboard_timeline_diagnosis import diagnose_timeline
                                receipt=await bound_receipt(database,original,run,approval,fingerprint,index,batch,candidate,'timeline')
                                row['receivedTimelineDiagnosis']=diagnose_timeline(receipt,batch[0])
                            except (ValueError,TypeError,KeyError):
                                # Keep the existing binding failure, never reveal unmatched text.
                                pass
            elif (partial_approval.get('fingerprint')==fingerprint and partial_approval.get('ownerId')==original.get('userId')
                  and any(d.get('batch')==index for d in partial_approval.get('dispatches',[]))):
                row.update(status='response_saved_review',reason='Envio da retomada já reservado; consulte Diagnóstico da retomada — sem gerar. Nunca reenviar como lote novo.')
            elif matching and any(d.get('batch')==index for d in approval.get('dispatches',[])):
                row.update(status='response_saved_review',reason='Etapa já enviada; recuperar a resposta salva sem repetir o envio. Sem resposta recuperável, a retomada será bloqueada.')
        offset+=len(batch)
        rows.append(row)
    missing=[r for r in rows if r['status']=='missing']
    partials=[r for r in rows if r['status']=='partial_saved']
    reusable=sum(r['status']=='reusable' for r in rows)
    review=len(rows)-len(missing)-reusable-len(partials)+sum(bool(r['partialReview']['reviewSlides']) for r in partials)
    calls=0;issues=[];dispatch_plan=[]
    import math,tiktoken
    base_tokens=len(tiktoken.get_encoding('o200k_base').encode(str(original.get('contentText') or '')+json.dumps(source,ensure_ascii=False)))
    input_cap=math.ceil((base_tokens+16000)/1000)*1000
    if input_cap>100000:issues.append('O contexto excede o limite seguro do orçamento de texto.')
    local=config.get('contentMode')=='didactic_structuring'
    pending=missing+[dict(r,slides=[s for s in r['partialReview']['rows'] if s['status']=='missing']) for r in partials if r['partialReview']['missingSlides']]
    for row in pending:
        if local or row['sourceImageOnly']:continue
        # Count the selected first-pass pipeline, including a separate composition
        # plan for guided/advanced visuals. No paid repairs or generated media.
        simulator=any(s['type']=='simulator' for s in row['slides'])
        from services.simulator_experience import options
        complexity=options(config.get('simulatorComplexity'),config.get('simulatorVisualStyle'))['complexity']
        stages=(2 if config.get('simulatorActivityType')=='visualization' else 4 if complexity in ('guided','advanced') else 3) if simulator else 1
        cap=100000 if simulator else input_cap
        unit=(Decimal(cap)*Decimal('2.5')+Decimal(16000)*Decimal(10))/Decimal(1000000)
        dispatch_plan.append({'batch':row['batch'],'maximumStages':stages,'inputTokenCap':cap,
            'outputTokenCap':16000,'unitMicroUsd':int(unit*1000000),'validationFrames':simulator and complexity=='guided',
            **({'partialSourceIds':[s['id'] for s in row['slides']]} if row['status']=='partial_saved' else {})})
        calls+=stages
        if simulator and (simulator_provider!='openai' or simulator_model!='gpt-4o'):
            issues.append('Tarifa do modelo próprio dos simuladores não suportada nesta cotação.')
    if calls and model!='gpt-4o':issues.append('Tarifa do modelo de texto não suportada nesta cotação.')
    if review:issues.append('Há respostas salvas que precisam de revisão; não serão orçadas novamente como geração.')
    if run_is_live(run):issues.append('Execução ativa: aguarde antes de fechar o orçamento.')
    if not exchange.get('available'):issues.append('Cotação USD/BRL indisponível.')
    # Conservative explicitly bounded dispatch envelope, not a token-use prediction.
    usd=sum((Decimal(p['unitMicroUsd'])*p['maximumStages']/1000000 for p in dispatch_plan),Decimal(0))
    brl=float((usd*Decimal(str(exchange['rate']))).quantize(Decimal('.01'),rounding=ROUND_CEILING)) if exchange.get('available') else None
    quote={'complete':not issues,'executionSupported':not partials,'maximumCalls':calls,'inputTokenCap':input_cap,'outputTokenCap':16000,
           'dispatchPlan':dispatch_plan,'usd':float(usd),'brl':brl if not issues else None,'knownSubtotalBrl':brl,
           'issues':list(dict.fromkeys(issues)),'exchange':exchange,'model':model,
           'tariffSource':'https://developers.openai.com/api/docs/models/gpt-4o',
           'basis':'Provisão máxima: uma tentativa por etapa, até 16.000 tokens de saída. Conteúdo usa o limite de entrada calculado do material; simulador reserva até 100.000 tokens por etapa e inclui planejamento, composição e revisão (até quatro etapas no Guiado/Avançado). Quadros locais da prévia podem ser analisados na revisão; não são imagens geradas por IA. Sem retries, geração de imagens, áudio, vídeo ou conclusão dos cenários. Não inclui tributos e variação cambial; não é fatura nem aprovação. Os limites devem ser impostos antes do envio.'}
    revision=hashlib.sha256(json.dumps({'fingerprint':fingerprint,'cache':cache,'rows':rows,'quote':quote},sort_keys=True,default=str).encode()).hexdigest()
    execution=None
    partial_execution=None
    if partial_approval.get('fingerprint')==fingerprint and partial_approval.get('ownerId')==original.get('userId'):
        partial_execution={'approvalId':partial_approval['id'],'consumed':bool(partial_approval.get('consumedAt')),
            'reservedCalls':partial_approval.get('reservedCalls',0),'ceilingBrl':partial_approval['ceilingBrl'],
            'reservedBrl':float((Decimal(partial_approval.get('reservedMicroUsd',0))/1000000*Decimal(str(partial_approval['quote']['exchange']['rate']))).quantize(Decimal('.01'),rounding=ROUND_CEILING))}
    if matching and approval.get('consumedAt'):
        reserved=Decimal(approval.get('reservedMicroUsd',0))/1000000*Decimal(str(approval['quote']['exchange']['rate']))
        execution={'approvalId':approval['id'],'consumed':True,'ceilingBrl':approval['ceilingBrl'],
            'reservedCalls':approval.get('reservedCalls',0),'reservedBrl':float(reserved.quantize(Decimal('.01'),rounding=ROUND_CEILING)),
            'canResume':not run_is_live(run) and session.get('step')=='structured' and not session.get('projectId') and reusable<len(rows)}
    return {'sessionId':session['id'],'inputFingerprint':fingerprint,'readOnly':True,'structurePreserved':True,'totalSlides':len(flat),
            'totalBatches':len(rows),'reusableBatches':reusable,'missingBatches':len(missing),'reviewBatches':review,
            'partialBatches':len(partials),'recoveredSlides':sum(r['partialReview']['recoveredSlides'] for r in partials),
            'partialExecution':partial_execution,
            'rows':rows,'quote':quote,'revision':revision,'generated':False,'approved':False,'execution':execution,
            'notice':'Consulta somente de leitura. Não reserva saldo, não renova execuções e não chama IA. Tentativas anteriores não são faturadas novamente nesta consulta; eventual custo anterior não é estorno.'}
