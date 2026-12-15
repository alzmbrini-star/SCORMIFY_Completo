"""Recover only already stored, completed narration files. No TTS or AI imports."""
import base64,copy,hashlib,json,re

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()

def attached(slide,url):
    return any(a.get('url')==url or a.get('src')==url for a in slide.get('audio') or [])

def prepare(project,records):
    slides=project.get('course',{}).get('slides') or [];tasks=project.get('narrationPending') or []
    if project.get('narrationPlanVersion')!=1:raise ValueError('Fila sem snapshot de roteiro; recuperação bloqueada.')
    by_file={r['filename']:r for r in records};rows=[];updates={};seen=set();proof=[]
    for task in tasks:
        if task.get('status')!='completed':continue
        text=task.get('text') or '';url=task.get('audioUrl') or ''
        if not text or hashlib.sha256(text.encode()).hexdigest()!=task.get('scriptHash'):raise ValueError('Roteiro salvo inconsistente; nenhum áudio será anexado.')
        hits=[(i,s) for i,s in enumerate(slides) if s.get('id')==task.get('slideId')]
        if not hits:
            hits=[(i,s) for i,s in enumerate(slides) if s.get('narrationScript')==text and s.get('title')==task.get('slideTitle')]
        if len(hits)!=1:raise ValueError('Slide de destino ausente ou ambíguo; nenhuma associação por posição.')
        index,slide=hits[0]
        if index in seen or slide.get('narrationScript')!=text:raise ValueError('Slide duplicado ou roteiro alterado; revise antes de recuperar.')
        seen.add(index)
        match=re.fullmatch(r'/api/audio/(narration_'+re.escape(project['id'])+r'_\d+\.mp3)',url)
        if not match:raise ValueError('Arquivo fora deste projeto; recuperação bloqueada.')
        record=by_file.get(match[1]) or {}
        if record.get('project_id')!=project['id'] or record.get('type')!='narration':raise ValueError('Arquivo não confirmado no armazenamento do curso.')
        try:data=base64.b64decode(record.get('audio_data') or '',validate=True)
        except Exception:raise ValueError('Arquivo armazenado inválido; nenhuma nova geração será solicitada.')
        if not data or len(data)!=record.get('file_size') or not (data.startswith(b'ID3') or data[0]==255):raise ValueError('MP3 armazenado vazio ou inconsistente.')
        proof.append([match[1],hashlib.sha256(data).hexdigest()])
        present=attached(slide,url)
        rows.append({'slide':index+1,'slideId':slide['id'],'title':slide.get('title'),'attached':present,'bytes':len(data)})
        if not present:
            existing=copy.deepcopy(slide.get('audio') or [])
            if any(a.get('type')=='narration' for a in existing):raise ValueError('Há outra narração no destino. Ela não será substituída automaticamente.')
            existing.append({'id':'recovered-'+hashlib.sha256(match[1].encode()).hexdigest()[:20],
                'type':'narration','src':url,'url':url,'filename':match[1],'volume':1.0,'startTime':0,
                'duration':len(data)/16000,'durationEstimated':True,'recoveredFromSavedFile':True})
            updates[f'course.slides.{index}.audio']=existing
    if not rows:raise ValueError('Nenhuma narração concluída e verificável para recuperar.')
    review={'id':fingerprint([project['id'],slides,tasks,proof]),'rows':rows,'missing':sum(not r['attached'] for r in rows),'generated':False}
    return review,updates

async def stored_records(database,project):
    names=[t.get('audioUrl','').rsplit('/',1)[-1] for t in project.get('narrationPending',[]) if t.get('status')=='completed']
    return [r async for r in database.tts_generations.find({'project_id':project['id'],'filename':{'$in':names},'type':'narration'},{'_id':0})]
