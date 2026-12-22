"""Pure pilot selection, isolated snapshots and provider-free BRL projections."""
import copy
import json
import math
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
from fastapi import HTTPException
from services.didactic_structuring import digest, MODE
from services.agent_remaining_cost import quote as media_quote, money, rounded

BUSY={'analyzing','structuring','storyboarding','generating_course','generating_media'}


def source_revision(s):
    value={k:s.get(k) for k in ('id','userId','companyId','contentText','fileName','config',
        'structure','storyboard','mediaConfig','didacticSources','documentExtraction','updatedAt','step','projectId')}
    if s.get('pedagogyPolicyVersion') is not None:value['pedagogyPolicyVersion']=s['pedagogyPolicyVersion']
    return digest(value)


def catalog(s):
    modules=(s.get('structure') or {}).get('modules') or []
    if not modules or len(modules)>200:raise ValueError('Prepare uma estrutura válida antes de selecionar módulos.')
    return [{'key':str(i)+':'+digest(m)[:16], 'number':i+1,'title':m.get('title') or 'Módulo '+str(i+1),
             'slides':len(m.get('slides') or []),
             'activities':sum(bool(x.get('assessmentRequest')) or x.get('type') in ('quiz','scenario','game','case_study','simulator') for x in m.get('slides') or [])}
            for i,m in enumerate(modules)]


def scoped(s, keys):
    if s.get('pilot'):raise ValueError('Abra o rascunho completo para escolher outra seleção; não crie pilotos de pilotos.')
    if s.get('projectId') or s.get('step') in BUSY:raise ValueError('Use uma estrutura de rascunho sem geração em andamento ou curso vinculado.')
    rows=catalog(s)
    if not isinstance(keys,list) or not keys or len(keys)!=len(set(keys)) or any(not isinstance(k,str) for k in keys):
        raise ValueError('Selecione pelo menos um módulo, sem duplicatas.')
    selected=[r for r in rows if r['key'] in keys]
    if len(selected)!=len(keys):raise ValueError('A estrutura mudou. Reabra a seleção dos módulos.')
    child={k:copy.deepcopy(s[k]) for k in ('userId','companyId','contentText','fileName','documentExtraction',
        'didacticSources','analysis','config','useBrandLibrary','brandLibraryMode','pedagogyPolicyVersion') if k in s}
    child['pedagogyPolicyVersion']=1
    child['structure']=copy.deepcopy(s['structure'])
    child['structure']['modules']=[copy.deepcopy(s['structure']['modules'][r['number']-1]) for r in selected]
    flat=[x for m in child['structure']['modules'] for x in m.get('slides') or []]
    ids=[x.get('id') for x in flat]
    if not flat or len(flat)>1000 or any(not isinstance(i,str) or not i for i in ids) or len(set(ids))!=len(ids):
        raise ValueError('A seleção precisa ter de 1 a 1.000 slides com IDs únicos. Revise a estrutura.')
    if child['structure'].get('guidedPath'):
        raise ValueError('Jornadas guiadas com dependências entre unidades exigem revisão específica; use o curso completo por enquanto.')
    child['structure'].pop('sourceCoverage',None)
    child['structure'].pop('learningComplements',None)
    child['structure']['totalSlides']=len(flat)
    config=child.setdefault('config',{})
    config['modules']=len(selected);config['simulatorObjectImages']=False
    # Index-based full-course layout approvals must never target another pilot slide.
    config.pop('slideLayouts',None)
    config.pop('astryxLayoutGradients',None)
    config.pop('astryxGradientIntensities',None)
    config.pop('astryxGradientModel',None)
    for field in ('narrationSlides','selectedSlideIndices'):config.pop(field,None)
    title='PILOTO · '+str(config.get('title') or s['structure'].get('courseTitle') or s['structure'].get('title') or 'Curso')
    config['title']=title
    child['structure']['courseTitle']=title;child['structure']['title']=title
    if config.get('contentMode')==MODE:
        refs={r for slide in flat for r in (slide.get('didacticSourceBlocks') or [])+(slide.get('sourceRefs') or [])}
        child['didacticSources']=[{**src,'blocks':[b for b in src['blocks'] if b['id'] in refs]} for src in child.get('didacticSources') or []]
        child['didacticSources']=[src for src in child['didacticSources'] if src['blocks']]
        # Original files/assets remain shared read-only; no reupload/render/copy.
    board=(s.get('storyboard') or {}).get('slides') or []
    positions={slide.get('id'):i for i,slide in enumerate(board)}
    reusable=all(i in positions for i in ids) and len(positions)==len(board)
    child['storyboard']={**copy.deepcopy(s['storyboard']), 'slides':[copy.deepcopy(board[positions[i]]) for i in ids]} if reusable else None
    child['mediaConfig']={str(n):copy.deepcopy((s.get('mediaConfig') or {}).get(str(positions[i]),{})) for n,i in enumerate(ids)} if reusable else {}
    child['step']='storyboarded' if reusable else 'structured'
    child['pilot']={'version':1,'sourceSessionId':s['id'],'sourceRevision':source_revision(s),
        'moduleKeys':[r['key'] for r in selected],'moduleNumbers':[r['number'] for r in selected],
        'selectedModules':len(selected),'originalModules':len(rows),'selectedSlides':len(flat),
        'originalSlides':sum(r['slides'] for r in rows),'slideIds':ids,
        'structureHash':digest(child['structure']),'reusedStoryboard':len(flat) if reusable else 0}
    return child,selected


def assert_scope(s):
    pilot=s.get('pilot')
    if not pilot:return
    ids=[x.get('id') for m in (s.get('structure') or {}).get('modules') or [] for x in m.get('slides') or []]
    if digest(s.get('structure'))!=pilot.get('structureHash') or ids!=pilot.get('slideIds'):
        raise ValueError('A estrutura do piloto mudou. Selecione os módulos novamente no rascunho completo.')
    if s.get('storyboard') and [x.get('id') for x in s['storyboard'].get('slides') or []]!=pilot.get('slideIds'):
        raise ValueError('O Storyboard não corresponde à seleção do piloto. Nenhum módulo adicional será gerado.')
    if (s.get('config') or {}).get('simulatorObjectImages') is not False:
        raise ValueError('Imagens durante o Storyboard não estão habilitadas no piloto; aprove mídias separadamente.')


def storyboard_revision(s):
    assert_scope(s)
    return digest({k:s.get(k) for k in ('structure','config','contentText','didacticSources','pilot')})


def provisional_media(s, flat, exchange, rates):
    """Quote planning scope, not nonexistent HQ lessons. Never fabricate panels."""
    virtual=copy.deepcopy(s)
    ready=bool((s.get('storyboard') or {}).get('slides'))
    virtual['storyboard']=s.get('storyboard') or {'slides':flat}
    comic=(s.get('config') or {}).get('visualCourseMode')=='comic_course'
    if ready or not comic:
        return media_quote(virtual,exchange,rates,s.get('mediaConfig') or {},True)
    config=s.get('config') or {}
    if config.get('contentMode','create')!='create':
        raise ValueError('HQ: a projeção exige criação de curso novo, sem reescrever originais protegidos.')
    if config.get('slideLayouts') or config.get('astryxLayoutGradients') or config.get('lessonBlockSuggestions'):
        raise ValueError('HQ: desative layouts alternativos e pequenos blocos antes de revisar o piloto.')
    from services.comic_course import options
    options(config)
    for i,slide in enumerate(flat):
        if slide.get('type')=='content':
            if any(slide.get(k) for k in ('sourceImageOnly','guidedActivity','assessmentActivity')):
                raise ValueError('HQ: atividade ou original protegido não pode virar quadrinho.')
            selected=(s.get('mediaConfig') or {}).get(str(i),{})
            if selected.get('type','ai_image') not in ('ai_image','none') or selected.get('didacticImagePrompt'):
                raise ValueError('HQ: revise as cenas no Storyboard e escolha Imagem IA por quadro ou Sem mídia.')
    # The real media/generation validators remain strict. Only this read-only
    # pre-storyboard projection uses the schema's maximum of three panels.
    virtual['config'].pop('visualCourseMode',None)
    result=media_quote(virtual,exchange,rates,s.get('mediaConfig') or {},True)
    content=sum(slide.get('type')=='content'
        and not any(slide.get(k) for k in ('guidedActivity','assessmentActivity','sourceImageOnly'))
        and (s.get('mediaConfig') or {}).get(str(i),{}).get('type','none' if slide.get('didacticSourceBlocks') else 'ai_image')=='ai_image'
        for i,slide in enumerate(flat))
    row=next(r for r in result['items'] if r['kind']=='content_image')
    base=row['quantity'];row['quantityRange']={'min':base+content,'max':base+2*content}
    row['quantity']=base+2*content
    row['label']='Ilustrações HQ · provisão de até 3 quadros por conteúdo e capa selecionada'
    row['basis']='Antes do Storyboard: faixa de 2 a 3 quadros por conteúdo; total usa o máximo. Recalcular após revisar os quadros reais.'
    fx=money(exchange.get('rate')) if exchange.get('available') else None
    for item in result['items']:
        price=money(item.get('unitUsd'))
        usd=Decimal(0) if not item['quantity'] else price*item['quantity'] if price is not None else None
        item['usd']=rounded(usd,'0.000001') if usd is not None else None
        item['brl']=float((usd*fx).quantize(Decimal('.01'),rounding=ROUND_CEILING)) if usd is not None and fx else None
    result['estimatedUsd']=rounded(sum(Decimal(str(i['usd'])) for i in result['items']),'0.000001') if result['complete'] else None
    result['estimatedBrl']=rounded(sum(Decimal(str(i['brl'])) for i in result['items'])) if result['complete'] else None
    result['suggestedReserveBrl']=rounded(Decimal(str(result['estimatedBrl']))*Decimal('.20')) if result['complete'] else None
    result.update(planningOnly=True,comicPanelRange={'min':2,'max':3},reused={'storyboardSlides':0,'assessmentQuestions':0})
    result['id']=digest(result)
    return result


def estimate(s, exchange, rates, environ):
    assert_scope(s)
    flat=[x for m in s['structure']['modules'] for x in m.get('slides') or []]
    ready=bool((s.get('storyboard') or {}).get('slides'))
    local=(s.get('config') or {}).get('contentMode')==MODE
    quantity=0 if ready or local else sum(not x.get('sourceImageOnly') for x in flat)
    model=environ.get('OPENAI_TEXT_MODEL','gpt-4o')
    missing=[];tariff=None;input_cap=0
    if model=='gpt-4o':
        tariff={'model':model,'inputUsdPerMillion':2.5,'outputUsdPerMillion':10,
            'source':'https://developers.openai.com/api/docs/models/gpt-4o','checkedAt':'2026-12-14'}
        import tiktoken
        encoder=tiktoken.get_encoding('o200k_base')
        input_cap=math.ceil((len(encoder.encode(str(s.get('contentText') or '')+json.dumps(s['structure'],ensure_ascii=False)))+16000)/1000)*1000
        if quantity and input_cap>100000:missing.append('Contexto do Storyboard acima do limite do piloto; reduza/divida o material.')
    elif quantity:missing.append('Tarifa do modelo de Storyboard '+model)
    if quantity and not environ.get('OPENAI_API_KEY'):missing.append('Provedor de texto OpenAI não configurado')
    if quantity and any(x.get('type')=='simulator' for x in flat):
        from services.llm_config import simulator_generation_config
        provider,_,sim_model=simulator_generation_config()
        if provider!='openai' or sim_model!=model:missing.append('Tarifa do provedor próprio dos simuladores')
    fx=money(exchange.get('rate')) if exchange.get('available') else None
    unit=(Decimal(input_cap)*Decimal('2.5')+Decimal(16000)*Decimal(10))/Decimal(1000000) if tariff else None
    usd=Decimal(0) if quantity==0 else unit*quantity if unit is not None else None
    brl=float((usd*fx).quantize(Decimal('.01'),rounding=ROUND_CEILING)) if usd is not None and fx is not None else None
    text={'quantity':quantity,'model':model,'inputTokenCap':input_cap,'outputTokenCap':16000,
        'unitUsd':float(unit) if unit is not None else None,'usd':rounded(usd,'0.000001') if usd is not None else None,
        'brl':brl,'tariff':tariff,'complete':not missing and fx is not None,
        'missing':missing+([] if fx is not None else ['Cotação USD/BRL indisponível']),
        'basis':'Provisão máxima de uma chamada por slide a desenvolver; lotes podem usar menos. Sem retries pagos. Não é nota fiscal; câmbio e tributos podem variar.'}
    # Provisional only: real media is re-quoted after reviewing the Storyboard.
    media=provisional_media(s,flat,exchange,rates)
    complete=text['complete'] and media['complete']
    subtotal=(Decimal(str(brl)) if brl is not None else Decimal(0))+sum((Decimal(str(row['brl'])) for row in media['items'] if row.get('brl') is not None),Decimal(0))
    result={'storyboard':text,'media':media,'exchange':exchange,'complete':complete,
        'knownSubtotalBrl':float(subtotal),'estimatedBrl':float(subtotal) if complete else None,
        'missing':text['missing']+media.get('missingPrices',[]),'reusedStoryboard':len((s.get('storyboard') or {}).get('slides') or []),
        'stageNotice':'O orçamento de mídia é preliminar; será recalculado e aprovado separadamente depois do Storyboard.'}
    result['id']=digest({'revision':storyboard_revision(s),'text':text,'media':media['id'],
        'fx':{'rate':exchange.get('rate'),'asOfDate':exchange.get('asOfDate')}})
    return result


def preview(s,keys,exchange,rates,environ):
    child,selected=scoped(s,keys)
    result={'modules':[{**r,'outline':copy.deepcopy(s['structure']['modules'][r['number']-1].get('slides') or [])} for r in selected],
        'pilot':child['pilot'],'estimate':estimate(child,exchange,rates,environ),
        'generated':False,'mediaGenerated':False,'aiCalls':0}
    result['previewId']=digest({'source':source_revision(s),'keys':child['pilot']['moduleKeys']})
    return child,result


async def create(db,s,keys,preview_id,user_id):
    child,_=scoped(s,keys)
    expected=digest({'source':source_revision(s),'keys':child['pilot']['moduleKeys']})
    if preview_id!=expected:raise HTTPException(409,'A estrutura ou seleção mudou. Prepare outra prévia.')
    fresh=await db.agent_sessions.find_one({'id':s['id'],'userId':user_id},{'_id':0})
    if not fresh or source_revision(fresh)!=source_revision(s):raise HTTPException(409,'O rascunho mudou; nada foi substituído.')
    ident=str(uuid.uuid5(uuid.NAMESPACE_URL,'scormify-pilot:'+user_id+':'+expected))
    stamp=datetime.now(timezone.utc).isoformat()
    child.update(id=ident,_id=ident,createdAt=stamp,updatedAt=stamp,projectId=None)
    await db.agent_sessions.update_one({'_id':ident},{'$setOnInsert':child},upsert=True)
    saved=await db.agent_sessions.find_one({'_id':ident},{'_id':0})
    if saved.get('userId')!=user_id or (saved.get('pilot') or {}).get('sourceRevision')!=source_revision(s):
        raise HTTPException(409,'O piloto salvo não corresponde a esta seleção.')
    return {'id':ident,'url':'/agent?draft='+ident,'pilot':saved['pilot'],'generated':False,'mediaGenerated':False}
