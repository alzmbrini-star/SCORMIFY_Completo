"""Immutable approval snapshots embedded atomically in their source record.

Approval is a commitment ceiling, NOT provider usage or an invoice. Read-only
legacy projection never guesses historical FX or attributes an unknown company.
"""
import copy
import hashlib
import math
from datetime import datetime,timezone

SOURCES={'educational_films':'Filme educativo','music_jobs':'Música IA',
         'slidekiln_jobs':'SlideKiln','ppt_assessment_drafts':'Avaliações finais PPT',
         'didactic_organization_runs':'Organização didática IA','agent_sessions':'Agente educacional'}

def number(value):
    try:value=float(value)
    except (TypeError,ValueError):return None
    return value if math.isfinite(value) and value>=0 else None

def snapshot(source,doc,quote,approval,at,company_id=None,legacy=False):
    qid=str(approval.get('quoteId') or quote.get('id') or doc['id'])
    rev=str(approval.get('revision') or quote.get('revision') or '')
    key=hashlib.sha256((source+':'+str(doc['id'])+':'+qid+':'+rev).encode()).hexdigest()
    usd=number(quote.get('estimatedUsd',quote.get('maxUsd')))
    brl=number(quote.get('estimatedBrl',quote.get('maxBrl')))
    fx=copy.deepcopy(quote.get('exchange') or {})
    rate=number(fx.get('rate'))
    if brl is None and usd is not None and rate:brl=round(usd*rate,2)
    limit_usd=number(approval.get('ceilingUsd',usd))
    limit_brl=number(approval.get('ceilingBrl',approval.get('maxBrl',brl)))
    if limit_brl is None and limit_usd is not None and rate:limit_brl=round(limit_usd*rate,2)
    return {'id':key,'source':source,'sourceId':doc['id'],'quoteId':qid,'revision':rev,
            'companyId':company_id or doc.get('targetCompanyId') or doc.get('companyId'),
            'projectId':doc.get('sourceProjectId') or doc.get('projectId'),
            'label':str(doc.get('filename') or (doc.get('board') or {}).get('title') or
                        (doc.get('spec') or {}).get('title') or SOURCES[source])[:240],
            'approvedAt':at,'approvedBy':approval.get('userId') or doc.get('ownerId'),
            'estimatedUsd':usd,'estimatedBrl':brl,'limitUsd':limit_usd,'limitBrl':limit_brl,
            'exchange':fx,'legacy':legacy}

def legacy_snapshot(source,doc):
    if source in ('agent_sessions','didactic_organization_runs'):return None
    if source=='educational_films':
        approval=doc.get('budgetApproval') or {}
        if not approval.get('at'):return None
        # Never recompute an old quote from today's board or rates.
        quote=approval.get('quoteSnapshot') or {}
        return snapshot(source,doc,quote,approval,approval['at'],legacy=True)
    if source=='music_jobs':
        approval=doc.get('approval') or {}
        if not approval.get('approvedAt'):return None
        return snapshot(source,doc,doc.get('quote') or {},approval,approval['approvedAt'],legacy=True)
    if not doc.get('approvedAt'):return None
    return snapshot(source,doc,doc.get('budget') or {},{},doc['approvedAt'],legacy=True)

def within_period(at,start,end):
    try:
        dt=datetime.fromisoformat(str(at).replace('Z','+00:00'))
        if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
        def bound(s):
            value=datetime.fromisoformat(s.replace('Z','+00:00'))
            return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return (not start or dt>=bound(start)) and (not end or dt<bound(end))
    except (TypeError,ValueError):return False

async def report(db,start=None,end=None):
    rows=[];warnings=[]
    fields={'_id':0,'id':1,'companyId':1,'targetCompanyId':1,'sourceProjectId':1,'projectId':1,
            'ownerId':1,'filename':1,'board.title':1,'spec.title':1,'status':1,'state':1,
            'approvedCostHistory':1,'approvedAt':1,'approval':1,'budgetApproval':1,'quote':1,'budget':1,'revision':1}
    for source in SOURCES:
        try:
            query={'$or':[{'approvedCostHistory.0':{'$exists':True}},
                {'approvedAt':{'$exists':True}},{'approval.approvedAt':{'$exists':True}},
                {'budgetApproval.at':{'$exists':True}}]}
            if source in ('agent_sessions','didactic_organization_runs'):query={'approvedCostHistory.0':{'$exists':True}}
            cursor=db[source].find(query,fields)
            async for doc in cursor:
                unique={}
                old=legacy_snapshot(source,doc)
                if old:unique[old['id']]=old
                # Snapshot wins over projection, keeping original attribution/rates.
                for event in doc.get('approvedCostHistory') or []:unique[event['id']]=copy.deepcopy(event)
                for event in unique.values():
                    if not within_period(event.get('approvedAt'),start,end):continue
                    # Only old records without attribution may use the saved project's company.
                    if event.get('projectId') and (not event.get('companyId') or (event.get('legacy') and source=='music_jobs')):
                        project=await db.projects.find_one({'id':event['projectId']},{'_id':0,'companyId':1})
                        event['companyId']=(project or {}).get('companyId')
                    event['companyId']=event.get('companyId') or '__unassigned__'
                    event['status']=('Versão anterior — aprovação preservada' if event.get('revision') and doc.get('revision') and event['revision']!=doc['revision'] else doc.get('status') or doc.get('state') or 'desconhecido')
                    event['kind']=SOURCES[source]
                    rows.append(event)
        except Exception:
            warnings.append('Não foi possível consultar orçamentos: '+SOURCES[source]+'. O total pode estar incompleto.')
    rows.sort(key=lambda e:str(e.get('approvedAt') or ''),reverse=True)
    grouped={}
    for row in rows:
        group=grouped.setdefault(row['companyId'],{'count':0,'usd':0,'brl':0,'limitUsd':0,'limitBrl':0,'missingBrl':0,'missingUsd':0})
        group['count']+=1
        for source,target in [('estimatedUsd','usd'),('estimatedBrl','brl'),('limitUsd','limitUsd'),('limitBrl','limitBrl')]:
            group[target]+=row.get(source) or 0
        group['missingBrl']+=row.get('estimatedBrl') is None
        group['missingUsd']+=row.get('estimatedUsd') is None
    for group in grouped.values():
        for name in ('usd','brl','limitUsd','limitBrl'):group[name]=round(group[name],4)
    return {'rows':rows,'byCompany':grouped,'warnings':warnings}
