"""Owner-scoped evidence/recovery of received text. No generators or budget writes."""
import copy
import hashlib
import json
from datetime import datetime,timezone
from decimal import Decimal,ROUND_CEILING
from services.comic_course import digest
from services.storyboard_jobs import input_fingerprint,run_is_live
from services.storyboard_inventory import planned_batches,validate_saved
from services.storyboard_partial import inspect_partial,confirmed_recovery
from services.storyboard_partial_run import normalized


async def inspect(database,session):
    approval=session.get('partialStoryboardApproval') or {}
    config=session.get('config') or {}
    fingerprint=input_fingerprint(session.get('contentText',''),session.get('structure') or {},config)
    if (not approval.get('consumedAt') or approval.get('ownerId')!=session.get('userId')
            or approval.get('fingerprint')!=fingerprint):
        raise ValueError('Aprovação consumida própria e compatível ausente; nenhuma recuperação autorizada.')
    run=await database.agent_storyboard_runs.find_one({'_id':session['id']}) or {}
    if run.get('fingerprint')!=fingerprint or not run.get('cacheKey'):
        raise ValueError('Execução de outra versão; originais preservados.')
    flat,batches=planned_batches(normalized(session))
    plans={p['batch']:p for p in approval['remainingPlan']}
    rows=[]
    for index,source in enumerate(batches,1):
        key=hashlib.sha256((session['id']+':'+run['cacheKey']+':'+str(index)).encode()).hexdigest()
        row={'batch':index,'key':key,'sourceIds':[s['id'] for s in source],
             'titles':[s.get('title','') for s in source],'status':'not_sent','validSlides':[]}
        saved=await database.agent_storyboard_batches.find_one({'_id':key,'sessionId':session['id']})
        if saved:
            try:
                if saved.get('sourceIds')!=row['sourceIds']:raise ValueError('IDs salvos incompatíveis.')
                validate_saved(copy.deepcopy(saved.get('slides')),source,config.get('adaptiveAssessments') is True,config)
                row.update(status='saved',cacheDigest=digest(saved['slides']),savedCount=len(source))
            except (ValueError,TypeError,KeyError) as exc:row.update(status='review',issue=str(exc)[:1200])
            rows.append(row);continue
        plan=plans.get(index)
        if not plan:
            row.update(status='review',issue='Lote sem plano aprovado; nada será alterado.');rows.append(row);continue
        ids=plan.get('missingIds')
        requested=source if ids is None else [s for s in source if s['id'] in ids]
        if ids is not None and [s['id'] for s in requested]!=ids:raise ValueError('IDs da aprovação incompatíveis.')
        row['requestedIds']=[s['id'] for s in requested]
        suffix=hashlib.sha256(json.dumps(row['requestedIds']).encode()).hexdigest()
        candidate=await database.agent_storyboard_batches.find_one({'_id':key+':remaining:'+suffix,'sessionId':session['id']})
        operation=hashlib.sha256(f'{index}:single-text-stage'.encode()).hexdigest()
        dispatched=operation in approval.get('operations',[])
        row['reserved']=dispatched
        dispatch=await database.agent_storyboard_dispatches.find_one({'_id':approval['id']+':'+operation,
            'sessionId':session['id'],'ownerId':session['userId'],'approvalId':approval['id'],'operation':operation}) if dispatched else None
        responses=[]
        if candidate:
            if candidate.get('sourceIds')!=row['requestedIds']:raise ValueError('Resposta intermediária com IDs incompatíveis.')
            responses.append(('fragment',candidate.get('response')))
        if dispatch:responses.append(('dispatch',dispatch.get('response')))
        if not responses:
            row['status']='reserved_without_response' if dispatched else 'not_sent'
            rows.append(row);continue
        if any(not isinstance(raw,str) for _,raw in responses) or len({digest(raw) for _,raw in responses})!=1:
            row.update(status='review',issue='Respostas intermediárias conflitantes ou inválidas; nada será sobrescrito.')
            rows.append(row);continue
        raw=responses[0][1]
        row.update(status='received',responseDigest=digest(raw),responseSources=[kind for kind,_ in responses])
        try:
            review=inspect_partial(raw,requested,config)
            row['review']=review;row['validSlides']=review['slides']
            original=await database.agent_storyboard_batches.find_one({'_id':key+':candidate','sessionId':session['id']})
            prior=confirmed_recovery(original,source,config,fingerprint) if original and original.get('sourceIds')==row['sourceIds'] else None
            previous={s['id']:s for s in (prior or {}).get('slides',[])}
            if set(previous)&set(row['requestedIds']):raise ValueError('Resposta nova sobrepõe slides já recuperados.')
            merged={**previous,**{s['id']:s for s in row['validSlides']}}
            row['canComplete']=set(merged)==set(row['sourceIds']) and not review['reviewSlides'] and not review['missingSlides']
            if row['canComplete']:
                row['mergedSlides']=[copy.deepcopy(merged[s['id']]) for s in source]
                validate_saved(copy.deepcopy(row['mergedSlides']),source,config.get('adaptiveAssessments') is True,config)
        except (ValueError,TypeError,KeyError) as exc:
            row.update(status='review',issue=str(exc)[:1200],canComplete=False)
        rows.append(row)
    fx=Decimal(str(approval['quote']['exchange']['rate']))
    revision=digest({'session':session['id'],'fingerprint':fingerprint,'approval':approval['id'],
        'cache':run['cacheKey'],'runId':run.get('runId'),'rows':rows})
    return {'revision':revision,'fingerprint':fingerprint,'sessionId':session['id'],'approvalId':approval['id'],
        'run':{'runId':run.get('runId'),'status':run.get('status'),'active':run_is_live(run),
               'updatedAt':str(run.get('updatedAt','')),'leaseUntil':str(run.get('leaseUntil',''))},
        'rows':rows,'savedSlides':sum(r.get('savedCount',0) for r in rows),
        'recoverableSlides':sum(len(r['validSlides']) for r in rows if r['status']=='received'),
        'reservedWithoutResponse':sum(r['status']=='reserved_without_response' for r in rows),
        'totalSlides':len(flat),'reservedCalls':approval.get('reservedCalls',0),'ceilingBrl':approval['ceilingBrl'],
        'reservedBrl':str((Decimal(approval.get('reservedMicroUsd',0))/1000000*fx).quantize(Decimal('.01'),rounding=ROUND_CEILING)),
        'readOnly':True,'aiCalls':0,'generated':False}


async def recover(database,session,revision,confirm):
    report=await inspect(database,session)
    if not confirm or revision!=report['revision']:raise ValueError('Consulte e confira o diagnóstico atual antes de confirmar.')
    if report['run']['active']:raise ValueError('A execução ainda possui reserva ativa. Aguarde expirar; nenhuma recuperação foi escrita.')
    if session.get('projectId') or session.get('storyboard'):raise ValueError('Curso ou Storyboard completo já vinculado; nada será substituído.')
    approval=session['partialStoryboardApproval'];stamp=datetime.now(timezone.utc).isoformat()
    # Verify owner/input snapshot again; never mutate session, approvals or costs.
    current=await database.agent_sessions.find_one({'id':session['id'],'userId':session['userId']})
    if (not current or current.get('projectId') or current.get('storyboard')
        or input_fingerprint(current.get('contentText',''),current.get('structure') or {},current.get('config') or {})!=report['fingerprint']
        or (current.get('partialStoryboardApproval') or {}).get('id')!=approval['id']):raise ValueError('O rascunho mudou; nada será alterado.')
    run=await database.agent_storyboard_runs.find_one({'_id':session['id']}) or {}
    if run_is_live(run) or run.get('runId')!=report['run']['runId']:raise ValueError('A execução mudou; recuperação bloqueada.')
    recovered=0;completed=0
    for row in report['rows']:
        if row['status']!='received' or not row['validSlides']:continue
        ident=row['key']+':received-recovery:'+row['responseDigest']
        proof={'sessionId':session['id'],'ownerId':session['userId'],'approvalId':approval['id'],
            'fingerprint':report['fingerprint'],'responseDigest':row['responseDigest'],
            'sourceIds':row['requestedIds'],'slides':copy.deepcopy(row['validSlides']),'createdAt':stamp}
        await database.agent_storyboard_batches.update_one({'_id':ident},{'$setOnInsert':proof},upsert=True)
        recovered+=len(row['validSlides'])
        if row.get('canComplete'):
            await database.agent_storyboard_batches.update_one({'_id':row['key']},{'$setOnInsert':{
                'sessionId':session['id'],'cacheKey':run['cacheKey'],'batch':row['batch'],'sourceIds':row['sourceIds'],
                'slides':copy.deepcopy(row['mergedSlides']),'recoveredFrom':ident,'createdAt':stamp}},upsert=True)
            stored=await database.agent_storyboard_batches.find_one({'_id':row['key'],'sessionId':session['id']})
            if not stored or stored.get('slides')!=row['mergedSlides']:raise ValueError('Outro checkpoint foi preservado; não houve sobrescrita.')
            completed+=1
    return {'recoveredSlides':recovered,'completedBatches':completed,'aiCalls':0,'generated':False,
            'originalPreserved':True,'draftPreserved':True,'budgetPreserved':True}
