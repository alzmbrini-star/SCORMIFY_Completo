"""Ordered pilot extensions: isolated paid work, then a separately confirmed append."""
import base64,copy,json,re,uuid
from datetime import datetime,timezone
from decimal import Decimal
from fastapi import HTTPException
from services.didactic_structuring import digest,MODE
from services import agent_pilot as pilots,pedagogical_review as pedagogy

def project_revision(p):
    return digest({k:p.get(k) for k in ('id','course','updatedAt','pilotContinuationHistory','agentSessionId','companyId','userId')})

def organized(source):
    if (source.get('config') or {}).get('contentMode')!=MODE:raise ValueError('A continuação requer originais da Estruturação Didática DOCX/PDF.')
    if source.get('projectId') or source.get('step') in pilots.BUSY:raise ValueError('Aguarde o rascunho completo ficar disponível, sem curso vinculado.')
    if len(source.get('didacticSources') or [])!=1 or any(s.get('pptxLayoutVersion') for s in source.get('didacticSources') or []):
        raise ValueError('Nesta versão, selecione unidades numeradas de um único DOCX/PDF; layouts PPTX e jornadas dependentes não são mesclados.')
    proposal=copy.deepcopy(source)
    if not (source.get('config') or {}).get('pedagogyComposition'):
        proposal['structure']=pedagogy.grouping_preview(source);proposal['storyboard']=None
    proposal['config']={**source['config'],'pedagogyComposition':True}
    return proposal

def catalog(project,base,source):
    if base.get('projectId')!=project['id'] or project.get('agentSessionId')!=base.get('id') or not base.get('pilot'):
        raise ValueError('O curso precisa estar vinculado ao piloto original.')
    if base['pilot'].get('sourceSessionId')!=source.get('id'):raise ValueError('Rascunho de origem incompatível.')
    if base.get('companyId')!=project.get('companyId') or source.get('companyId')!=project.get('companyId'):raise ValueError('Origem e destino precisam pertencer à mesma empresa.')
    plan=organized(source);rows=[]
    for row,module in zip(pilots.catalog(plan),plan['structure']['modules']):
        match=re.match(r'^(?:unidade|módulo|modulo|aula|capítulo|capitulo)\s+(\d+)\b',module['title'],re.I)
        if match:rows.append({**row,'unit':int(match[1]),'refs':[r for sl in module['slides'] for r in sl.get('didacticSourceBlocks') or []]})
    if [r['unit'] for r in rows]!=list(range(1,len(rows)+1)) or not rows:raise ValueError('Revise a numeração das unidades: ela deve ser única e consecutiva, começando em 1.')
    initial={r for m in base['structure']['modules'] for sl in m['slides'] for r in sl.get('didacticSourceBlocks') or []}
    completed={r['unit'] for r in rows if initial.intersection(r['refs'])}
    if sorted(completed)!=list(range(1,len(completed)+1)) or not completed:raise ValueError('O piloto inicial precisa cobrir o começo da sequência.')
    for entry in project.get('pilotContinuationHistory') or []:completed.update(entry['moduleNumbers'])
    return plan,rows,[r for r in rows if r['unit']>max(completed)],sorted(completed)

def prepare(project,base,source,keys,exchange,rates,environ,mode='continue'):
    plan,all_rows,remaining,completed=catalog(project,base,source)
    if not isinstance(keys,list) or not keys or any(not isinstance(k,str) for k in keys) or len(set(keys))!=len(keys):raise ValueError('Selecione uma sequência de módulos, sem duplicatas.')
    if mode not in ('continue','track'):raise ValueError('Escolha continuar o piloto ou montar uma trilha independente.')
    candidates=all_rows if mode=='track' else remaining
    chosen=[r for r in candidates if r['key'] in keys]
    if len(chosen)!=len(keys):raise ValueError('Seleção inválida: para continuar, escolha somente unidades posteriores; para outro recorte, monte uma trilha independente.')
    child,_=pilots.scoped(plan,[r['key'] for r in chosen])
    scope=str(max(completed)) if mode=='continue' else digest([pilots.source_revision(source),[r['key'] for r in chosen]])
    ident=str(uuid.uuid5(uuid.NAMESPACE_URL,'scormify-continuation:'+str(project['id'])+':'+mode+':'+scope))
    child['id']=ident
    child['config']['title']=('CONTINUAÇÃO' if mode=='continue' else 'TRILHA')+' · '+', '.join('Unidade '+str(r['unit']) for r in chosen)
    child['structure']['title']=child['structure']['courseTitle']=child['config']['title']
    child['pilot']['structureHash']=digest(child['structure'])
    child['continuation']={'version':1,'mode':mode,'targetProjectId':project['id'],'baseSessionId':base['id'],'sourceSessionId':source['id'],
        'sourceRevision':pilots.source_revision(source),'moduleNumbers':[r['unit'] for r in chosen],
        'sourceRefs':[ref for r in chosen for ref in r['refs']],'completedBefore':completed}
    estimate=pilots.estimate(child,exchange,rates,environ)
    from services.pedagogy_drafting import quote
    report=pedagogy.report(child)
    teaching=[{**quote(child,m['id'],exchange,environ),'moduleTitle':m['title']} for m in report['modules'] if m['needsTeaching']]
    complete=estimate['complete'] and all(q['complete'] for q in teaching)
    subtotal=Decimal(str(estimate['knownSubtotalBrl']))+sum((Decimal(str(q['estimatedBrl'])) for q in teaching if q['estimatedBrl'] is not None),Decimal(0))
    view={'targetProjectId':project['id'],'preservedSlides':len(project['course']['slides']),
        'estimate':estimate,'teachingQuotes':teaching,'complete':complete,'totalBrl':float(subtotal) if complete else None,'knownSubtotalBrl':float(subtotal),
        'nextUnit':chosen[0]['unit'],'moduleNumbers':child['continuation']['moduleNumbers'],'mode':mode,
        'omittedUnits':[r['unit'] for r in candidates if r not in chosen],
        'notice':'Prévia de escopo, não curso gerado. Texto pedagógico, Storyboard e mídias exigem aprovações próprias. O orçamento é preliminar e será revisado antes de cada etapa. A inclusão final exige nova prévia e confirmação; o curso atual permanece intacto.',
        'generated':False,'aiCalls':0}
    view['modules']=[{**r,'outline':copy.deepcopy(plan['structure']['modules'][r['number']-1]['slides'])} for r in chosen]
    view['previewId']=digest({'source':pilots.source_revision(source),'target':project_revision(project),'keys':[r['key'] for r in chosen],'child':child['structure']})
    return child,view

def teaching_scope(session,proposal):
    """Permit reviewed teaching in a new continuation only, never wider scope."""
    c=session.get('continuation') or {}
    if c.get('version')!=1 or session.get('projectId'):raise ValueError('A proposta não é um rascunho novo de continuação.')
    if [m['id'] for m in proposal['modules']]!=[m['id'] for m in session['structure']['modules']]:raise ValueError('Os módulos selecionados mudaram.')
    refs=[r for m in proposal['modules'] for sl in m['slides'] for r in sl.get('didacticSourceBlocks') or []]
    if refs!=c['sourceRefs']:raise ValueError('A proposta mudou a cobertura original da continuação.')
    pilot=copy.deepcopy(session['pilot']);pilot.update(structureHash=digest(proposal),slideIds=[s['id'] for m in proposal['modules'] for s in m['slides']])
    pilot['selectedSlides']=len(pilot['slideIds'])
    return pilot

def generation_guard(session):
    if not session or not session.get('continuation'):return
    pilots.assert_scope(session)
    teaching_scope({**session,'projectId':None},session['structure'])
    # Keep asynchronous video/audio providers and cross-course controllers out of this first append contract.
    config=session.get('config') or {}
    if config.get('narrationEnabled') or config.get('visualCourseMode') not in (None,'standard') or config.get('practicePauses') or config.get('lessonBlockSuggestions'):
        raise ValueError('Continuação: use lições DOCX/PDF, Quiz, Avaliação com Imagens e Cenário; áudio/vídeo e controladores globais não entram nesta versão.')
    if any(s.get('type') in ('game','simulator','case_study') or s.get('guidedActivity') for m in session['structure']['modules'] for s in m['slides']):raise ValueError('Atividade não compatível com a inclusão sequencial desta versão.')
    for media in (session.get('mediaConfig') or {}).values():
        if media.get('type','none') not in ('none','ai_image','didactic_upload') or media.get('narration') or media.get('narrationEnabled'):
            raise ValueError('Selecione imagens ou conteúdo original; vídeos e narrações assíncronos não são aprovados para esta continuação.')

def append_plan(target,stage,child,remaining,banks=None):
    c=child.get('continuation') or {}
    if c.get('targetProjectId')!=target['id'] or child.get('projectId')!=stage.get('id') or stage.get('agentSessionId')!=child['id'] or child.get('step')!='generated':raise ValueError('A continuação precisa estar gerada e vinculada a este curso.')
    if stage['id']==target['id'] or stage.get('companyId')!=target.get('companyId'):raise ValueError('Destino inválido.')
    generation_guard(child)
    if c.get('mode')!='continue':raise ValueError('Trilhas independentes não são adicionadas ao piloto. Exporte o curso separado para seu LMS.')
    if not c['moduleNumbers'] or c['moduleNumbers']!=[r['unit'] for r in remaining if r['unit'] in c['moduleNumbers']]:raise ValueError('A sequência mudou ou estes módulos já foram incluídos. Não haverá duplicação.')
    if stage.get('status') in ('generating','error') or any(stage.get(k) for k in ('heygenPending','klingPending','narrationPending')):raise ValueError('Aguarde os conteúdos da continuação ficarem concluídos.')
    old=target['course']['slides'];new=stage['course'].get('slides') or []
    if not new:raise ValueError('Continuação sem slides; nada será incluído.')
    refs=[r for s in new for r in s.get('didacticSourceBlocks') or []]
    if refs!=c['sourceRefs']:raise ValueError('Os slides preparados não preservam a cobertura dos módulos selecionados.')
    if any(not (q.get('media') or {}).get('url') for s in new for e in s.get('elements') or [] if (e.get('agentAssessment') or {}).get('imagesEnabled') is True for q in (e.get('assessmentConfig') or {}).get('questions') or []):
        raise ValueError('Há questões de Avaliação com Imagens sem imagem. Reaproveite ou anexe os arquivos no curso preparado e revise antes de incluir; nada será gerado automaticamente.')
    ids=[s['id'] for s in old+new]
    if len(ids)!=len(set(ids)):raise ValueError('IDs de slides repetidos; nada será sobrescrito.')
    return {'previewId':digest({'target':project_revision(target),'stage':stage['course'],'scope':c,'banks':banks}),
        'existingSlides':len(old),'newSlides':len(new),'totalSlides':len(old)+len(new),'moduleNumbers':c['moduleNumbers'],
        'slides':[{'id':s['id'],'title':s.get('title',''),'contentType':s.get('contentType')} for s in new],
        'newQuestions':sum(len((e.get('assessmentConfig') or {}).get('questions') or []) for s in new for e in s.get('elements') or []),
        'stagingUrl':'/editor/'+stage['id'],'applied':False,'aiCalls':0,'costBrl':0}

async def load_banks(database,stage_id):
    banks={}
    for name in ('questions','assessment_questions'):
        banks[name]=await database[name].find({'projectId':stage_id},{'_id':0}).to_list(10001)
        if len(banks[name])>10000:raise ValueError('Banco acima do limite da inclusão.')
        banks[name].sort(key=lambda q:q['id'])
    return banks

async def review_append(database,target,stage,child,remaining):
    return append_plan(target,stage,child,remaining,await load_banks(database,stage['id']))

async def append(database,target,stage,child,remaining,preview_id,user_id):
    if any(h['sessionId']==child['id'] for h in target.get('pilotContinuationHistory') or []):return {'applied':True,'alreadyIncluded':True,'projectId':target['id']}
    banks=await load_banks(database,stage['id'])
    plan=append_plan(target,stage,child,remaining,banks)
    if plan['previewId']!=preview_id:raise HTTPException(409,'O curso, as perguntas ou a continuação mudou; prepare outra prévia. Nenhuma geração será repetida.')
    new=copy.deepcopy(stage['course']['slides'])
    question_ids={q['id']:'cont_'+digest([target['id'],child['id'],q['id']])[:32] for rows in banks.values() for q in rows}
    replacements={}
    serialized=json.dumps([new,banks],ensure_ascii=False)
    prefix='/api/projects/'+stage['id']+'/assets/'
    filenames=sorted(set(re.findall(re.escape(prefix)+r'([A-Za-z0-9_.-]+)',serialized)))
    assets=[]
    for filename in filenames:
        source=await database.project_assets.find_one({'project_id':stage['id'],'filename':filename},{'_id':0})
        if not source or not source.get('data') or source.get('gridfs_id') or filename.endswith('.html'):
            raise ValueError('Arquivo não disponível em armazenamento compatível: '+filename+'. A continuação está preservada; não gere novamente.')
        base64.b64decode(source['data'],validate=True) # Validate, never resample/re-encode the image.
        dest='cont_'+digest(child['id'])[:12]+'_'+filename
        if len(dest)>240:raise ValueError('Nome de arquivo acima do limite seguro.')
        replacements[prefix+filename]='/api/projects/'+target['id']+'/assets/'+dest
        record={**source,'project_id':target['id'],'filename':dest}
        query={'project_id':target['id'],'filename':dest}
        exists=await database.project_assets.find_one(query,{'_id':0})
        if exists and (exists.get('data')!=record['data'] or exists.get('content_type')!=record.get('content_type')):raise ValueError('Colisão de arquivos; nenhum existente será sobrescrito.')
        assets.append((query,record))
    def rewrite(value):
        if isinstance(value,dict):return {k:rewrite(v) for k,v in value.items()}
        if isinstance(value,list):return [rewrite(v) for v in value]
        if isinstance(value,str):
            if value in question_ids:return question_ids[value]
            for old,updated in sorted(replacements.items(),key=lambda p:-len(p[0])):value=value.replace(old,updated)
            for old,updated in question_ids.items():value=value.replace('"'+old+'"','"'+updated+'"')
        return value
    new=rewrite(new);records=[]
    for name,rows in banks.items():
        for row in rows:
            record=rewrite(row);record.update(projectId=target['id'],companyId=target.get('companyId'),_id=record['id'])
            existing=await database[name].find_one({'id':record['id']},{'_id':0})
            if existing and existing!={k:v for k,v in record.items() if k!='_id'}:raise ValueError('Colisão de questões; perguntas existentes não serão sobrescritas.')
            records.append((name,record))
    # Verify every traditional Quiz has its bank, before committing any slides.
    available={r['id'] for name,r in records if name=='questions'}
    if any(q not in available for s in new for e in s.get('elements') or [] for q in (e.get('quizConfig') or {}).get('questionIds') or []):raise ValueError('Faltam perguntas do Quiz tradicional; inclusão bloqueada.')
    for i,slide in enumerate(new,len(target['course']['slides'])):slide['order']=i
    combined=copy.deepcopy(target['course']['slides'])+new
    from bson import BSON
    if len(BSON.encode({'course':{**target['course'],'slides':combined}}))>14*1024*1024:raise ValueError('O curso excede o limite seguro de armazenamento; mantenha a continuação separada.')
    stamp=datetime.now(timezone.utc).isoformat();backup_id=target['id']+':'+plan['previewId']
    await database.pilot_continuation_backups.update_one({'_id':backup_id},{'$setOnInsert':{'projectId':target['id'],'course':target['course'],'history':target.get('pilotContinuationHistory') or [],'userId':user_id,'createdAt':stamp}},upsert=True)
    for query,record in assets:
        await database.project_assets.update_one(query,{'$setOnInsert':record},upsert=True)
        saved=await database.project_assets.find_one(query,{'_id':0})
        if not saved or saved.get('data')!=record['data']:raise HTTPException(409,'Arquivo alterado durante a inclusão; nada foi sobrescrito.')
    for name,record in records:
        await database[name].update_one({'_id':record['_id']},{'$setOnInsert':record},upsert=True)
        saved=await database[name].find_one({'_id':record['_id']},{'_id':0})
        if not saved or {k:v for k,v in saved.items() if k!='_id'}!={k:v for k,v in record.items() if k!='_id'}:raise HTTPException(409,'Colisão de perguntas durante a inclusão; nenhum slide foi alterado.')
    fresh=await database.projects.find_one({'id':stage['id']},{'_id':0})
    if not fresh or digest(fresh.get('course'))!=digest(stage['course']):raise HTTPException(409,'A continuação mudou durante a inclusão; prepare outra prévia.')
    if await load_banks(database,stage['id'])!=banks:raise HTTPException(409,'As perguntas mudaram durante a inclusão; prepare outra prévia.')
    history={'sessionId':child['id'],'stagingProjectId':stage['id'],'moduleNumbers':child['continuation']['moduleNumbers'],'sourceRefs':child['continuation']['sourceRefs'],
        'backupId':backup_id,'appendedSlides':[s['id'] for s in new],'createdAt':stamp,'userId':user_id}
    result=await database.projects.update_one({'id':target['id'],'course':target['course'],'updatedAt':target.get('updatedAt'),
        'pilotContinuationHistory':target.get('pilotContinuationHistory')},
        {'$set':{'course.slides':combined,'course.updatedAt':stamp,'updatedAt':stamp},'$push':{'pilotContinuationHistory':history}})
    if result.matched_count!=1:raise HTTPException(409,'O curso mudou; nenhuma edição foi sobrescrita. Atualize a prévia sem gerar novamente.')
    return {'applied':True,'alreadyIncluded':False,'projectId':target['id'],'totalSlides':len(combined),'backupId':backup_id}
