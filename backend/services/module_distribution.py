"""Explicit, source-bound reorganization of existing draft slides. No providers."""
import copy
import hashlib
from collections import Counter
from datetime import datetime,timezone
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from services.didactic_structuring import digest
from services.source_coverage import source_sections

SNAPSHOT='moduleDistributionSnapshot'
ACTIVITIES={'quiz','scenario','game','simulator','case_study','assessment','video_quiz'}

def fingerprint(session):
    return digest(jsonable_encoder({k:v for k,v in session.items() if k!='_id'}))

def mutable(session):
    if (session.get('step')!='structured' or session.get('projectId') or session.get('pilot')
        or session.get('continuation') or (session.get('storyboard') or {}).get('slides')
        or session.get('mediaConfig') or session.get('generationPaidOperations') or session.get('pilotPaidOperations')
        or session.get('storyboardPaidOperations') or session.get(SNAPSHOT)):
        raise ValueError('Use um rascunho completo na Estrutura, sem curso, Storyboard, piloto, mídias ou execução paga; uma reorganização já aplicada não é sobrescrita.')
    if (session.get('structure') or {}).get('guidedPath'):
        raise ValueError('Jornadas com dependências exigem revisão específica antes de reorganizar.')
    config=session.get('config') or {}
    if any(config.get(k) for k in ('slideLayouts','narrationSlides','selectedSlideIndices','lessonBlockSuggestions')):
        raise ValueError('Há escolhas vinculadas à posição dos slides. Revise-as antes de reorganizar, sem removê-las automaticamente.')
    if any((session.get(k) or {}).get('consumedAt') for k in ('storyboardSpendApproval','generationBudgetApproval','pilotStoryboardApproval')):
        raise ValueError('Existe aprovação já consumida; não serão resetadas chamadas ou cobranças.')

def plan_for(session,raw):
    if not isinstance(raw,dict) or set(raw)!={'version','draftId','sourceTextSha256','modules','fallbackByOriginalModule'}:
        raise ValueError('Use o mapa JSON de distribuição aprovado, sem campos adicionais.')
    if raw['version']!=1 or raw['draftId']!=session['id']:
        raise ValueError('O mapa não pertence a este rascunho.')
    if raw['sourceTextSha256']!=hashlib.sha256(str(session.get('contentText') or '').encode()).hexdigest():
        raise ValueError('O material original mudou ou não corresponde à prévia aprovada.')
    modules=raw['modules']
    if not isinstance(modules,list) or not 2<=len(modules)<=50:
        raise ValueError('O mapa precisa de 2 a 50 módulos.')
    expected={i['id'] for s in source_sections(session.get('contentText')) for i in s['items']}
    refs=[];titles=[]
    for m in modules:
        if not isinstance(m,dict) or set(m)!={'title','sourceRefs'} or not isinstance(m['title'],str) or not 1<=len(m['title'].strip())<=180:
            raise ValueError('Cada módulo precisa de título e referências de origem.')
        if not isinstance(m['sourceRefs'],list) or not m['sourceRefs'] or any(not isinstance(r,str) for r in m['sourceRefs']):
            raise ValueError('Módulo sem referências válidas.')
        refs.extend(m['sourceRefs']);titles.append(m['title'].strip())
    if len(set(titles))!=len(titles) or len(refs)!=len(set(refs)) or set(refs)!=expected:
        raise ValueError('O mapa deve cobrir cada item original uma única vez, sem omissões ou referências inventadas.')
    original=(session.get('structure') or {}).get('modules') or []
    fallback=raw['fallbackByOriginalModule']
    if (not isinstance(fallback,dict) or set(fallback)!={str(i+1) for i in range(len(original))}
        or any(type(v)!=int or not 1<=v<=len(modules) for v in fallback.values())):
        raise ValueError('Confira o destino das atividades e dos slides sem referência de origem.')
    return copy.deepcopy(raw)

def rows(structure):
    return [{'number':i+1,'title':m['title'],'slides':len(m['slides']),
        'activities':sum(x.get('type') in ACTIVITIES or bool(x.get('assessmentRequest')) for x in m['slides'])}
        for i,m in enumerate(structure['modules'])]

def preview(session,raw):
    mutable(session);plan=plan_for(session,raw)
    structure=copy.deepcopy(session['structure']);original=structure['modules']
    before=[s for m in original for s in m.get('slides') or []]
    ids=[s.get('id') for s in before]
    if not before or len(before)>3000 or any(not isinstance(i,str) or not i for i in ids) or len(set(ids))!=len(ids):
        raise ValueError('Os slides precisam de IDs únicos e válidos para preservar suas atividades.')
    modules=[{'id':'distributed_'+digest([session['id'],i,m['title']])[:20],
        'title':m['title'],'slides':[]} for i,m in enumerate(plan['modules'])]
    ref_module={r:i for i,m in enumerate(plan['modules']) for r in m['sourceRefs']}
    warnings=[];seen_refs=set()
    for mi,module in enumerate(original):
        for slide in module.get('slides') or []:
            refs=slide.get('sourceRefs') or []
            if any(r not in ref_module for r in refs):raise ValueError('Slide com referência não reconhecida; nada foi movido.')
            seen_refs.update(refs)
            if slide.get('type') in ACTIVITIES or slide.get('assessmentRequest'):
                # Legacy activities can carry generic sourceRefs unrelated to
                # their actual topic. Preserve the explicit activity destination.
                target=plan['fallbackByOriginalModule'][str(mi+1)]-1
            elif refs:
                votes=Counter(ref_module[r] for r in refs);target=max(votes,key=votes.get)
                if len(votes)>1:
                    warnings.append({'slideId':slide['id'],'mainModule':target+1,'relatedModules':[n+1 for n in votes if n!=target]})
            else:target=plan['fallbackByOriginalModule'][str(mi+1)]-1
            if slide.get('type')=='title':target=0
            elif slide.get('type')=='summary':target=len(modules)-1
            modules[target]['slides'].append(copy.deepcopy(slide))
    if seen_refs!=set(ref_module):raise ValueError('A estrutura não cobre todos os itens do mapa; revise a origem antes de aplicar.')
    if any(not m['slides'] for m in modules):raise ValueError('A distribuição deixaria módulo sem slides; revise o mapa.')
    structure['modules']=modules;structure['totalSlides']=len(before)
    structure['distributionSourceModuleMetadata']=[{k:v for k,v in m.items() if k!='slides'} for m in original]
    structure['distributionCrossReferences']=warnings
    after=[s for m in modules for s in m['slides']]
    assert {s['id']:s for s in before}=={s['id']:s for s in after}
    assert len(after)==len(before)
    result={'previewId':digest([fingerprint(session),plan,structure]),'planHash':digest(plan),
        'modules':rows(structure),'totalSlides':len(after),'sourceItems':len(ref_module),
        'activities':sum(r['activities'] for r in rows(structure)),'crossReferences':warnings,
        'applied':False,'generated':False,'aiCalls':0,
        'notice':'Mantém slides, IDs, textos e atividades integralmente. As quantidades são dos slides existentes, não dos agrupamentos editoriais. Slides com referências cruzadas permanecem inteiros no módulo principal. A cópia completa do original será salva atomicamente antes da reorganização. Nenhuma geração ou custo é autorizado.'}
    return structure,result

def receipt(session,already=False):
    record=session[SNAPSHOT]
    return {'applied':True,'alreadyApplied':already,'modules':rows(session['structure']),
        'totalSlides':session['structure']['totalSlides'],'backupUrl':'/api/agent/sessions/'+session['id']+'/module-distribution-backup',
        'backupHash':record['originalHash'],'aiCalls':0,'generated':False,'mediaGenerated':False}

async def apply(db,session,raw,preview_id,confirm):
    if confirm is not True:raise HTTPException(400,'Confirme a reorganização com cópia do original, sem gerar.')
    if session.get(SNAPSHOT):
        record=session[SNAPSHOT]
        if (record['planHash']==digest(raw) and record['previewId']==preview_id
            and record['appliedStructureHash']==digest(session.get('structure'))):return receipt(session,True)
        raise HTTPException(409,'Já existe uma reorganização ou o rascunho mudou; a cópia original não será sobrescrita.')
    proposal,review=preview(session,raw)
    if review['previewId']!=preview_id:raise HTTPException(409,'A prévia mudou. Nenhuma alteração foi aplicada.')
    original=copy.deepcopy({k:v for k,v in session.items() if k!='_id'})
    if len(str(original).encode())*2>12_000_000:raise ValueError('Rascunho muito grande para cópia atômica; nada foi aplicado.')
    config=copy.deepcopy(session.get('config') or {});config['modules']=len(proposal['modules'])
    stamp=datetime.now(timezone.utc).isoformat()
    record={'version':1,'at':stamp,'planHash':review['planHash'],'previewId':preview_id,
        'originalHash':digest(jsonable_encoder(original)),'original':original,'appliedStructureHash':digest(proposal)}
    guard=copy.deepcopy(original);guard[SNAPSHOT]={'$exists':False}
    changes={'structure':proposal,'config':config,SNAPSHOT:record,'updatedAt':stamp}
    # Invalidates unconsumed approvals, without deleting any paid operation/history.
    for key in ('generationBudgetApproval','storyboardSpendApproval','didacticSourceApproval','didacticApproval','comicApproval','slideLayoutApproval'):
        if key in session:changes[key]=None
    saved=await db.agent_sessions.update_one(guard,{'$set':changes})
    if saved.matched_count!=1:raise HTTPException(409,'O rascunho mudou durante a confirmação; nada foi sobrescrito.')
    return receipt({**session,**changes})

def backup(session):
    record=session.get(SNAPSHOT)
    if not record:raise HTTPException(404,'Ainda não há cópia original desta reorganização.')
    original=jsonable_encoder(record['original'])
    if digest(original)!=record['originalHash']:raise HTTPException(409,'A cópia não passou na verificação de integridade.')
    return {'version':1,'kind':'original-agent-draft','sha256':record['originalHash'],
        'savedAt':record['at'],'draft':copy.deepcopy(original)}
