"""Literal, preview-gated edits to authored text; no providers or new activities."""
import copy
import html
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from fastapi import HTTPException

TEXT_KEYS = {'name','title','description','content','text','label','prompt','instructions',
             'category','explanation','reinforcement','learningObjective','notes',
             'narrative','context','feedback','dialogue','caption','alt','altText',
             'narrationScript','scriptLibras','purpose','summary','scenarioTitle'}
STRUCTURES = {'assessmentConfig','quizConfig','scenarioData','guidedActivity','questions',
              'options','alternatives','items','targets','nodes','choices','characters',
              'dialogues','deliverables','metadata','assessmentActivity','quizQuestions'}


def parse_request(message):
    """A narrow explicit command avoids model inference and paid calls."""
    message = str(message or '').strip()
    verb=re.search(r'(?i)\b(substitu\w*|troqu\w*|corri(?:j|g)\w*)\b',message)
    if not verb:
        return None
    message=message[verb.start():]
    match = re.match(r'(?is)^(?:substitu\w*|troqu\w*|corri(?:j|g)\w*)\s+(?:a\s+palavra\s+|o\s+texto\s+)?(.+?)\s+(?:por|para)\s+(.+?)\s*$', message)
    if not match:
        return {'clarify': True}
    old, new = match.groups()
    scope = re.search(r'(?i)\s+(?:em|no|na)\s+(?:todo\s+o\s+curso|todo\s+o\s+conte[uú]do|este\s+curso|curso|slide\s+atual|slide\s+\d+)\s*[.!]?$', new)
    slide = None
    if scope:
        scope_text = scope.group(0)
        if re.search(r'(?i)slide', scope_text):
            number = re.search(r'\d+', scope_text)
            slide = int(number.group())-1 if number else 'current'
        new = new[:scope.start()]
    token = r'(?:"[^"]+"|“[^”]+”|\x27[^\x27]+\x27|[\wÀ-ÿ-]+)'
    if not re.fullmatch(token+r'(?:\s*(?:,|\be\b)\s*'+token+r')*', old.strip(), re.I):
        return {'clarify': True}
    terms = [s.strip('"“”\x27') for s in re.findall(token, old)]
    # Unquoted conjunctions are separators, not replacement terms.
    terms = [s for s in terms if s.lower() != 'e']
    new = new.strip()
    quoted=re.fullmatch(r'["“\x27](.*)["”\x27][.!]?',new,re.S)
    if quoted:new=quoted.group(1)
    elif re.search(r'\s|["“”\x27]',new):return {'clarify':True}
    else:new=new.rstrip('.!')
    if not terms or len(terms)>8 or any(not t or len(t)>180 for t in terms) or not new or len(new)>400 or '<' in new or '>' in new:
        return {'clarify': True}
    return {'terms': list(dict.fromkeys(terms)), 'replacement': new, 'slide': slide}


def replacer(terms, replacement):
    pattern = '|'.join((r'(?<!\w)' if t[0].isalnum() else '')+re.escape(t)+(r'(?!\w)' if t[-1].isalnum() else '') for t in sorted(terms,key=len,reverse=True))
    regex = re.compile(pattern,re.I)
    return lambda value: regex.subn(lambda _:replacement,value)


def text_tree(value, replace):
    """Only documented textual leaves; never IDs, answers, media URLs or styles."""
    result=copy.deepcopy(value); count=0
    def walk(node):
        nonlocal count
        if isinstance(node,list):
            for item in node:walk(item)
        elif isinstance(node,dict):
            for key,item in node.items():
                if key in TEXT_KEYS and isinstance(item,str):
                    node[key],n=replace(item);count+=n
                elif key in STRUCTURES or key=='media':walk(item)
    walk(result)
    return result,count


def changed_texts(before,after):
    if isinstance(before,str) and isinstance(after,str):return [(before,after)] if before!=after else []
    pairs=[]
    if isinstance(before,dict) and isinstance(after,dict):
        for key in before:
            if key in after:pairs.extend(changed_texts(before[key],after[key]))
    elif isinstance(before,list) and isinstance(after,list):
        for a,b in zip(before,after):pairs.extend(changed_texts(a,b))
    return pairs


class TextHTML(HTMLParser):
    def __init__(self,source,replace):
        super().__init__(convert_charrefs=False)
        self.source=source;self.replace=replace;self.patches=[];self.count=0
        self.stack=[];self.script_id='';self.skipped=False;self.examples=[]
        self.offsets=[0]
        for match in re.finditer('\n',source):self.offsets.append(match.end())
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','svg'):
            self.stack.append(tag)
            if tag=='script':self.script_id=dict(attrs).get('id','')
    def handle_endtag(self,tag):
        if self.stack and tag==self.stack[-1]:self.stack.pop();self.script_id=''
    def handle_data(self,data):
        if self.stack:
            if self.stack[-1]=='script' and self.script_id=='assessment-data':
                try:
                    original=json.loads(data)
                    updated,n=text_tree(original,self.replace)
                    self.examples.extend(changed_texts(original,updated))
                except (ValueError,TypeError):self.skipped=True;return
                changed=json.dumps(updated,ensure_ascii=False).replace('<','\\u003c')
            else:
                if self.replace(data)[1]:self.skipped=True
                return
        else:
            changed,n=self.replace(data)
            if n:self.examples.append((data,changed))
            # Literal text cannot introduce executable markup.
            if n:changed=html.escape(changed,quote=False)
        if n:
            line,col=self.getpos();start=self.offsets[line-1]+col
            self.patches.append((start,start+len(data),changed));self.count+=n
    def output(self):
        result=self.source
        for start,end,value in reversed(self.patches):result=result[:start]+value+result[end:]
        return result


def make_plan(project,request,current_slide_id=None):
    replace=replacer(request['terms'],request['replacement'])
    patches=[];rows=[];warnings=[];images=0
    slides=(project.get('course') or {}).get('slides') or []
    index=request.get('slide')
    if index=='current':index=next((i for i,s in enumerate(slides) if s.get('id')==current_slide_id),-1)
    if index is not None and (not isinstance(index,int) or not 0<=index<len(slides)):
        raise HTTPException(400,'Selecione um slide válido antes de preparar a correção.')
    def add(path,old,new,count,label,examples=None):
        if not count or new==old:return
        patches.append({'path':path,'before':old,'after':new})
        # Preview authored phrases, not IDs, player source, or JSON internals.
        pairs=list(dict.fromkeys(examples if examples is not None else changed_texts(old,new)))
        excerpts=[]
        for before,after in pairs:
            found=re.search('|'.join(re.escape(t) for t in request['terms']),before,re.I)
            start=max(0,found.start()-70) if found else 0
            excerpts.append((before[start:start+350],after[start:start+350]))
        rows.append({'field':label,'count':count,'before':'\n'.join(a for a,b in excerpts)[:2400],'after':'\n'.join(b for a,b in excerpts)[:2400]})
    if index is None:
        for key in ('name','description'):
            if isinstance(project.get(key),str):
                new,n=replace(project[key]);add(key,project[key],new,n,'Curso · '+key)
        metadata=(project.get('course') or {}).get('metadata')
        if isinstance(metadata,dict):
            new,n=text_tree(metadata,replace);add('course.metadata',metadata,new,n,'Metadados textuais do curso')
    for i,slide in enumerate(slides):
        if index is not None and index!=i:continue
        prefix=f'course.slides.{i}';label=f'Slide {i+1}'
        for key in TEXT_KEYS:
            if isinstance(slide.get(key),str):
                new,n=replace(slide[key]);add(prefix+'.'+key,slide[key],new,n,label+' · '+key)
        for key in ('quizQuestions',):
            if isinstance(slide.get(key),list):
                new,n=text_tree(slide[key],replace);add(prefix+'.'+key,slide[key],new,n,label+' · questões')
        if slide.get('quizQuestionIds'):warnings.append(label+': referências ao Banco não são alteradas; revise o Banco separadamente.')
        if slide.get('backgroundImage'):images+=1
        for j,element in enumerate(slide.get('elements') or []):
            path=f'{prefix}.elements.{j}';el_label=f'{label} · elemento {j+1}'
            if element.get('type')=='image':images+=1
            for key,value in element.items():
                if key in TEXT_KEYS and isinstance(value,str):
                    examples=None
                    if key=='content' and '<' in value:
                        parser=TextHTML(value,replace);parser.feed(value);new,n=parser.output(),parser.count;examples=parser.examples
                    else:new,n=replace(value)
                    add(path+'.'+key,value,new,n,el_label+' · '+key,examples)
                elif key in STRUCTURES and isinstance(value,(dict,list)):
                    new,n=text_tree(value,replace);add(path+'.'+key,value,new,n,el_label+' · '+key)
                elif key=='htmlContent' and isinstance(value,str):
                    parser=TextHTML(value,replace);parser.feed(value)
                    add(path+'.'+key,value,parser.output(),parser.count,el_label+' · cópia do player HTML',parser.examples)
                    if parser.skipped:warnings.append(el_label+': scripts/estilos não editáveis foram preservados.')
    if images:warnings.append(f'{images} imagens/fundos preservados: texto dentro dos pixels não é pesquisado nem corrigido automaticamente (inclui Gamma/PPT).')
    if len(patches)>500 or len(json.dumps(patches,ensure_ascii=False).encode())>1_200_000:
        raise HTTPException(413,'Prévia muito grande. Peça a correção por slide.')
    return {'patches':patches,'rows':rows,'warnings':list(dict.fromkeys(warnings)),
            'occurrences':sum(r['count'] for r in rows)}


async def handle(database,project,user,data,request=None):
    from routes.auth import has_any_role
    if not has_any_role(user,'editor','company_admin','super_admin'):
        raise HTTPException(403,'Correção de textos requer permissão de edição.')
    owner=user.get('user_id') or user.get('id')
    if not owner:raise HTTPException(403,'Usuário indisponível.')
    pid=project['id'];action=data.get('textEditAction')
    now=datetime.now(timezone.utc)
    if action:
        preview=project.get('editorTextPreview') or {}
        if not isinstance(data.get('previewId'),str) or preview.get('id')!=data['previewId'] or preview.get('userId')!=owner:
            raise HTTPException(409,'Prévia não encontrada. Prepare uma nova correção.')
        if action=='cancel':
            if preview.get('state')!='pending':raise HTTPException(409,'Esta prévia não está pendente; cancelar não desfaz uma correção já salva.')
            changed=await database.projects.update_one({'id':pid,'editorTextPreview.id':preview['id'],'editorTextPreview.userId':owner,'editorTextPreview.state':'pending'},{'$set':{'editorTextPreview.state':'cancelled'}})
            if not changed.modified_count:raise HTTPException(409,'A prévia mudou. Atualize antes de continuar.')
            return {'reply':'Correção cancelada. Nenhum texto foi alterado.','ops':[]}
        if action!='confirm' or data.get('confirm') is not True:raise HTTPException(400,'Confirme explicitamente a prévia.')
        if preview.get('state')=='applied':return {'reply':'Esta correção já foi aplicada; nada foi duplicado.','ops':[],'refreshRequired':True}
        if preview.get('state')!='pending' or preview.get('expiresAt','')<now.isoformat():raise HTTPException(409,'Prévia expirada/cancelada. Prepare outra antes de confirmar.')
        query={'id':pid,'editorTextPreview.id':preview['id'],'editorTextPreview.state':'pending','editorTextPreview.userId':owner,
               'course':project.get('course'),'name':project.get('name')}
        # Validate the exact originals, including IDs and geometry, against the
        # version used for preview, not only the current requested text.
        import hashlib
        revision=hashlib.sha256(json.dumps({'course':project.get('course'),'name':project.get('name'),'description':project.get('description')},sort_keys=True,default=str).encode()).hexdigest()
        if revision!=preview.get('revision'):raise HTTPException(409,'O curso mudou após a prévia. Gere outra para preservar as edições recentes.')
        if 'description' in project:query['description']=project['description']
        updates={p['path']:p['after'] for p in preview['patches']}
        updates.update({'editorTextPreview.state':'applied','updatedAt':now.isoformat(),
                        'editorTextUndo':{'previewId':preview['id'],'userId':owner,'createdAt':now.isoformat(),'patches':preview['patches']}})
        changed=await database.projects.update_one(query,{'$set':updates})
        if not changed.modified_count:raise HTTPException(409,'O curso mudou ou a correção já foi confirmada. Atualize a tela; não reenvie automaticamente.')
        return {'reply':'Correção aplicada no mesmo conteúdo, sem recriar avaliações, alterar imagens ou gerar mídias. Reexporte HTML/SCORM para distribuir a versão corrigida.',
                'ops':[{'type':'correct_text','fields':len(preview['patches'])}],'refreshRequired':True}
    if request.get('clarify'):
        return {'reply':'Para preparar uma prévia, diga: Substitua "texto antigo" por "texto correto" em todo o curso (ou no slide atual). Para vários termos: Substitua SCPRMIFY e SCOPRMIFY por SCORMIFY em todo o curso. Nada foi alterado.','ops':[]}
    plan=make_plan(project,request,data.get('currentSlideId'))
    if not plan['patches']:
        return {'reply':'Nenhuma ocorrência textual editável encontrada. Textos em imagens ou no Banco separado exigem revisão própria. Nada foi alterado.','ops':[],'textPreview':{'rows':[],'warnings':plan['warnings'],'occurrences':0}}
    import hashlib
    preview={**plan,'id':str(uuid.uuid4()),'userId':owner,'state':'pending','expiresAt':(now+timedelta(minutes=30)).isoformat(),
             'revision':hashlib.sha256(json.dumps({'course':project.get('course'),'name':project.get('name'),'description':project.get('description')},sort_keys=True,default=str).encode()).hexdigest()}
    await database.projects.update_one({'id':pid},{'$set':{'editorTextPreview':preview}})
    return {'reply':f'Prévia: {plan["occurrences"]} ocorrências em {len(plan["patches"])} campos (incluindo cópias do player). Revise os trechos e confirme. Nenhum texto foi alterado; não usa IA nem créditos.',
            'ops':[],'textPreview':{k:preview[k] for k in ('id','rows','warnings','occurrences','expiresAt')}}
