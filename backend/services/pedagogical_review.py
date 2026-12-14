"""Source-backed grouping and pedagogical readiness, never a learner score."""
import copy,html,json,re
from bs4 import BeautifulSoup
from services.didactic_structuring import digest

VERSION=1
UNIT=re.compile(r'^(?:unidade|módulo|modulo|capítulo|capitulo|aula)\s+\d+\b',re.I)
CONTINUATION=re.compile(r'^(?:conteúdos?(?: e funcionalidades)?|conteudo(?:s)?(?: e funcionalidades)?|funcionalidades|prática proposta|pratica proposta|exemplos?|orientações|orientacoes|objetivos?|passo a passo)\s*[:—–-]?$',re.I)
ENDING=re.compile(r'^(?:projeto integrador|entregas do participante|critérios didáticos|criterios didaticos|orientações para o instrutor|orientacoes para o instrutor|base de referência|base de referencia|encerramento)\b',re.I)
META=re.compile(r'^(?:carga(?: horária| horaria| sugerida)?|duração|duracao|objetivos?|público|publico)\s*[:—–-]?\s',re.I)

def words(text):return re.findall(r'\b[\wÀ-ÿ]+\b',text or '')

def text(value):
    doc=BeautifulSoup(str(value or ''),'html.parser')
    for node in doc(['script','style','template']):node.decompose()
    return doc.get_text(' ',strip=True)

def source_groups(source):
    """Do not split subordinate headings into independent units."""
    groups=[];current=None;unit_open=False;level=None;seen_unit=False
    has_units=any(b.get('kind')=='heading' and UNIT.match(b.get('text','').strip()) for b in source['blocks'])
    for block in source['blocks']:
        title=block.get('text','').strip();heading=block.get('kind')=='heading'
        explicit=heading and bool(UNIT.match(title))
        sub=heading and bool(CONTINUATION.match(title))
        own_level=block.get('headingLevel')
        major=heading and (ENDING.match(title) or (level is not None and own_level is not None and own_level<=level))
        new=not current or (heading and not sub and (explicit or not unit_open or major) and
            (explicit or level is None or own_level is None or own_level<=level))
        if new:
            seen_unit=seen_unit or explicit
            current={'title':title if heading else source['filename'].rsplit('.',1)[0],'blockIds':[],
                'role':'orientation' if has_units and not seen_unit else 'teaching'};groups.append(current)
            unit_open=explicit;level=own_level
        current['blockIds'].append(block['id'])
    return groups

def consolidate_lessons(module):
    """Compose neighboring original blocks, without paraphrasing or dropping IDs."""
    teaching=[s for s in module['slides'] if s.get('didacticSourceBlocks')]
    activities=[s for s in module['slides'] if not s.get('didacticSourceBlocks')]
    result=[];batch=[];size=0
    def flush():
        nonlocal batch,size
        if not batch:return
        refs=[r for s in batch for r in s['didacticSourceBlocks']]
        result.append({**copy.deepcopy(batch[0]),'id':'lesson_'+digest(refs)[:24],
            'didacticSourceBlocks':refs,'sourceRefs':refs,
            'purpose':'\n\n'.join(s.get('sourceExcerpt','') for s in batch),
            'sourceExcerpt':'\n\n'.join(s.get('sourceExcerpt','') for s in batch),
            'estimatedDuration':max(30,sum(s.get('estimatedDuration',15) for s in batch))})
        batch=[];size=0
    for slide in teaching:
        value=slide.get('sourceExcerpt') or ''
        if slide.get('pptxLayout'):flush();result.append(copy.deepcopy(slide));continue
        if batch and size+len(value)>2600:flush()
        batch.append(slide);size+=len(value)
    flush();module['slides']=result+activities
    return module

def grouping_preview(session):
    if session.get('pilot'):raise ValueError('Agrupe no rascunho completo antes de selecionar outro piloto; a amostra atual não será ampliada.')
    from services.didactic_structuring import build_structure
    sources=session.get('didacticSources') or []
    if not sources:raise ValueError('A revisão de agrupamento requer originais da Estruturação Didática.')
    # Native PPTX composition and previously authored source lessons remain intact.
    if any(s.get('pptxLayoutVersion') for s in sources):raise ValueError('Mantenha os limites e layouts nativos do PPTX; esta sugestão é para textos DOCX/PDF.')
    if any(s.get('pedagogyTeaching') for m in session['structure']['modules'] for s in m['slides']):raise ValueError('Há explicações já revisadas. Não substitua essa organização automaticamente.')
    groups=[g for source in sources for g in source_groups(source)]
    proposal=build_structure(sources,{**(session.get('config') or {}),'pedagogyComposition':True},groups)
    proposal['modules']=[consolidate_lessons(m) for m in proposal['modules']]
    # Repeated read-only previews must have the same confirmation hash.
    for module in proposal['modules']:
        for slide in module['slides']:
            if slide.get('derivedActivity'):
                slide['id']='activity_'+digest([module['id'],slide['derivedActivity'],slide['sourceRefs']])[:24]
    proposal['totalSlides']=sum(len(m['slides']) for m in proposal['modules'])
    expected=[b['id'] for source in sources for b in source['blocks']]
    actual=[r for m in proposal['modules'] for s in m['slides'] for r in s.get('didacticSourceBlocks') or []]
    if actual!=expected:raise ValueError('A organização não preservou todos os blocos na ordem original.')
    return proposal

def fingerprint(session):
    return digest({k:session.get(k) for k in ('structure','storyboard','didacticSources','config','pedagogyPolicyVersion')})

def report(session):
    board=(session.get('storyboard') or {}).get('slides') or []
    lookup={b['id']:b for src in session.get('didacticSources') or [] for b in src['blocks']}
    modules=[]
    for module in (session.get('structure') or {}).get('modules') or []:
        lessons=[s for s in module['slides'] if s.get('type') not in ('quiz','scenario','game','case_study','simulator') and not s.get('derivedActivity')]
        refs=[r for s in lessons for r in s.get('didacticSourceBlocks') or []]
        blocks=[lookup[r] for r in refs if r in lookup]
        prose=[b['text'] for b in blocks if b.get('text') and b.get('kind') not in ('heading','image') and not META.match(b['text'])]
        if not blocks:
            ids={s.get('id') for s in lessons}
            actual=[s for s in board if s.get('id') in ids or s.get('moduleName')==module.get('title')]
            prose=[text(e.get('htmlContent') or e.get('content') or e.get('text')) for s in actual for e in s.get('elements') or [] if e.get('type') in ('html','text') and not e.get('assessmentConfig')]
        authored=any(s.get('pedagogyTeaching') for s in lessons)
        count=sum(len(words(v)) for v in prose)
        explanation=authored or any(len(words(v))>=45 and len(re.findall(r'[.!?](?:\s|$)',v))>=2 for v in prose)
        visual=any(s.get('sourceImageOnly') or s.get('pptxLayout') for s in lessons)
        sparse=sum(len(words(s.get('sourceExcerpt') or s.get('purpose',''))) < 18 for s in lessons)
        reasons=[]
        if not authored and not visual and (count<45 or not explanation):reasons.append('Falta explicação desenvolvida; tópicos/objetivos não constituem uma aula.')
        if sparse>1:reasons.append('Há várias telas com frases ou metadados isolados; reveja o agrupamento.')
        if CONTINUATION.match(module.get('title','')):reasons.append('Este título pode complementar a unidade anterior; confira antes de selecionar um piloto.')
        modules.append({'id':module['id'],'title':module.get('title',''),'sourceWords':count,'teachingSlides':len(lessons),
            'sparseSlides':sparse,'authored':authored,'needsTeaching':bool(lessons) and module.get('pedagogyRole')!='orientation' and not authored and not visual and (count<45 or not explanation),
            'role':module.get('pedagogyRole','teaching'),
            'reasons':reasons,'visualNeedsHumanReview':visual})
    return {'version':VERSION,'revision':fingerprint(session),'modules':modules,'needsTeaching':sum(m['needsTeaching'] for m in modules),
        'notice':'Triagem heurística do material, não nota de aprendizagem ou garantia de qualidade. Confira explicação, exemplo, prática e aderência às fontes.',
        'policyEnforced':session.get('pedagogyPolicyVersion')==VERSION,'projectProtected':bool(session.get('projectId')),
        'continuationDraft':bool(session.get('continuation')) and not session.get('projectId')}

def require_ready(session):
    if session.get('pedagogyPolicyVersion')!=VERSION:return
    result=report(session)
    if result['needsTeaching']:
        names=', '.join(m['title'] for m in result['modules'] if m['needsTeaching'])
        raise ValueError('Revise a densidade pedagógica antes de gastar com atividades ou imagens: '+names[:500]+'. Use a revisão pedagógica na Estrutura; nenhuma geração foi iniciada.')

def source_input(session,module_id):
    module=next((m for m in session['structure']['modules'] if m['id']==module_id),None)
    if not module:raise ValueError('Módulo não encontrado na estrutura atual.')
    refs=[r for s in module['slides'] for r in s.get('didacticSourceBlocks') or []]
    lookup={b['id']:b for src in session.get('didacticSources') or [] for b in src['blocks']}
    if not refs or any(r not in lookup for r in refs):raise ValueError('Esta redação requer blocos originais rastreáveis da Estruturação Didática.')
    if any(s.get('pptxLayout') for s in module['slides']):raise ValueError('Não reescreva a composição nativa do PPTX com esta ferramenta.')
    return module,[{'id':r,'kind':lookup[r]['kind'],'text':lookup[r].get('text') or lookup[r].get('contextText') or ''} for r in refs]

def validate_teaching(response,blocks):
    rows=response.get('lessons') if isinstance(response,dict) else None
    if not isinstance(rows,list) or not 1<=len(rows)<=6:raise ValueError('A proposta deve ter de uma a seis lições.')
    expected=[b['id'] for b in blocks];actual=[]
    def sentence(value,minimum,maximum=2400):
        if not isinstance(value,str) or not minimum<=len(words(value)) or len(value)>maximum:raise ValueError('Explicação, exemplo ou prática insuficiente ou acima do limite.')
        return value.strip()
    clean=[]
    for row in rows:
        if not isinstance(row,dict):raise ValueError('Lição inválida; nenhuma alteração será aplicada.')
        refs=row.get('sourceRefs');paragraphs=row.get('explanation')
        if not isinstance(refs,list) or not refs or any(r not in expected for r in refs):raise ValueError('Referências de origem inválidas.')
        if not isinstance(paragraphs,list) or not 2<=len(paragraphs)<=4:raise ValueError('Use de dois a quatro parágrafos de explicação por lição.')
        paragraphs=[sentence(p,15,1800) for p in paragraphs]
        if sum(len(words(p)) for p in paragraphs)<60:raise ValueError('A explicação não tem desenvolvimento pedagógico suficiente.')
        checks=row.get('checkpoints')
        if not isinstance(checks,list) or not 2<=len(checks)<=4:raise ValueError('A prática precisa de critérios de autoconferência.')
        limitations=row.get('limitations')
        if not isinstance(limitations,list) or len(limitations)>5:raise ValueError('Informe os limites da fonte.')
        clean.append({'title':sentence(row.get('title'),2,180),'sourceRefs':refs,'explanation':paragraphs,
            'example':sentence(row.get('example'),20),'practice':sentence(row.get('practice'),15),
            'checkpoints':[sentence(c,3,500) for c in checks],'limitations':[sentence(v,3,600) for v in limitations]})
        actual.extend(refs)
    if actual!=expected:raise ValueError('A proposta omitiu, duplicou ou reordenou blocos; nenhuma alteração será aplicada.')
    return clean

def render_teaching(teaching,original):
    # Only server-rendered escaped prose. No generated HTML, controls or scripts.
    e=html.escape
    return '<section class="pedagogy-teaching-v1"><p><small>Explicação didática proposta e revisada · baseada nas fontes abaixo</small></p><h2>'+e(teaching['title'])+'</h2>'+''.join('<p>'+e(p)+'</p>' for p in teaching['explanation'])+'<aside><h3>Exemplo fictício</h3><p>'+e(teaching['example'])+'</p></aside><section><h3>Prática orientada · sem nota</h3><p>'+e(teaching['practice'])+'</p><details><summary>Conferir meu raciocínio</summary><ul>'+''.join('<li>'+e(c)+'</li>' for c in teaching['checkpoints'])+'</ul></details></section>'+(''.join('<p><strong>Limite da fonte:</strong> '+e(v)+'</p>' for v in teaching['limitations']))+'<details class="pedagogy-original"><summary>Consultar conteúdo original integral</summary>'+original+'</details></section>'

def apply_teaching(session,module_id,lessons):
    module,blocks=source_input(session,module_id);clean=validate_teaching({'lessons':lessons},blocks)
    lookup={b['id']:b for src in session['didacticSources'] for b in src['blocks']}
    proposal=copy.deepcopy(session['structure']);target=next(m for m in proposal['modules'] if m['id']==module_id)
    activities=[s for s in target['slides'] if not s.get('didacticSourceBlocks')]
    teaching=[]
    for row in clean:
        refs=row['sourceRefs'];excerpt='\n\n'.join(lookup[r]['text'] for r in refs if lookup[r]['text'])
        teaching.append({'id':'teaching_'+digest(row)[:24],'type':'content','title':row['title'],'purpose':excerpt,'sourceExcerpt':excerpt,
            'didacticSourceBlocks':refs,'sourceRefs':refs,'pedagogyTeaching':row,'estimatedDuration':max(60,sum(len(words(p)) for p in row['explanation']))})
    target['slides']=teaching+activities;proposal['totalSlides']=sum(len(m['slides']) for m in proposal['modules'])
    return proposal
