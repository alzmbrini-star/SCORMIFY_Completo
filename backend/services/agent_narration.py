"""Pure, exact saved-script plan shared by pricing and Agent audio queues."""
import hashlib

MODEL = 'eleven_multilingual_v2'
MAX_CHARACTERS = 10000


def saved_script(value):
    if value is None:return ''
    if not isinstance(value,str):raise ValueError('O roteiro de narração deve ser texto salvo.')
    if len(value)>MAX_CHARACTERS:
        raise ValueError('Roteiro acima de 10.000 caracteres: revise antes de aprovar; nenhum corte automático.')
    return value if value.strip() else ''


def plan(storyboard,config,media=None):
    """One task per source slide; explicit per-slide selection overrides global."""
    media=media or {};selection=config.get('narrationSlides') or {};result=[]
    for index,slide in enumerate(storyboard.get('slides') or []):
        narr=(media.get(str(index)) or {}).get('narration') or {}
        enabled=(narr.get('enabled') is True if 'enabled' in narr else
                 bool(config.get('narrationEnabled') and (not selection or selection.get(str(index)))))
        if not enabled:continue
        text=saved_script(narr['selectedScript'] if narr.get('enabled') is True and 'selectedScript' in narr else slide.get('narrationScript'))
        if not text:continue
        result.append({'sourceIndex':index,'sourceSlideId':slide.get('id'),'slideTitle':slide.get('title',f'Slide {index+1}'),
            'text':text,'voiceId':narr.get('voiceId') or config.get('narrationVoiceId') or '',
            'modelId':MODEL,'scriptHash':hashlib.sha256(text.encode()).hexdigest(),'status':'pending'})
    return result


def queued_tasks(pending):
    """Adapt the already ID-remapped saved-script queue, never scrape HTML."""
    tasks=[];seen=set()
    for entry in pending:
        ident=entry.get('slideId')
        if not ident or ident in seen:raise ValueError('Fila de narração duplicada ou sem vínculo ao slide; revise sem gerar.')
        seen.add(ident);text=saved_script(entry.get('script'))
        if text:
            tasks.append({k:v for k,v in dict(entry,text=text).items() if k!='script'})
    return tasks


def synthesis_args(task,fallback_voice,voice_settings):
    text=saved_script(task.get('text'));voice=task.get('voiceId') or fallback_voice
    if (not text or not voice or task.get('modelId')!=MODEL
            or task.get('scriptHash')!=hashlib.sha256(text.encode()).hexdigest()):
        raise ValueError('Fila sem roteiro salvo verificável ou voz; nenhuma chamada de áudio enviada.')
    return {'text':text,'voice_id':voice,'model_id':MODEL,'voice_settings':voice_settings,'request_options':{'max_retries':0}}
