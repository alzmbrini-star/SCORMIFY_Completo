"""Serial, restart-aware local extraction. Immutable originals live in GridFS.
The browser only polls; no provider/LLM/conversion billing is involved.
"""
import asyncio,hashlib,json
from datetime import datetime,timezone
from services.didactic_structuring import extract,public_source,build_structure
_gate=asyncio.Semaphore(1)

def now():return datetime.now(timezone.utc).isoformat()
def complete_sources(session):
    values=session.get('didacticPendingSources') or []
    return bool(values) and len(values)==session.get('didacticExpectedFiles') and all(isinstance(v,dict) and all(isinstance(v.get(k),str) and v[k] for k in ('id','filename','rawFileId','sha256','occurrence')) for v in values)

def status(session):
    value=session.get('didacticImportStatus')
    if value in ('uploading','queued','processing'):
        try:age=(datetime.now(timezone.utc)-datetime.fromisoformat(session['didacticImportHeartbeat'])).total_seconds()
        except (KeyError,ValueError,TypeError):age=999
        if age>90:
            complete=complete_sources(session)
            return {'status':'interrupted','message':'Processamento interrompido. Retome os originais já salvos sem IA.' if complete else 'O envio não terminou. Reenvie os arquivos; nenhum curso foi alterado.','canResume':complete}
    if value=='completed':
        return {'status':'completed','structure':session['structure'],'config':session['config'],'analysis':session['analysis'],'fileName':session['fileName']}
    return {'status':value or 'not_started','message':session.get('didacticImportMessage') or '',
            'canResume':value=='failed' and complete_sources(session),
            'files':[{'id':p['id'],'filename':p['filename']} for p in session.get('didacticPendingSources',[]) if isinstance(p,dict) and p.get('id') and p.get('filename')]}

async def read_original(database,pending):
    from bson import ObjectId
    from motor.motor_asyncio import AsyncIOMotorGridFSBucket
    stream=await AsyncIOMotorGridFSBucket(database,bucket_name='didactic_sources').open_download_stream(ObjectId(pending['rawFileId']))
    raw=await stream.read(10_000_001)
    if len(raw)>10_000_000 or hashlib.sha256(raw).hexdigest()!=pending['sha256']:raise ValueError('O original salvo não passou na verificação de integridade.')
    return raw

async def run(database,session_id,token,reader=None,image_saver=None):
    reader=reader or read_original
    if image_saver is None:
        from services.docx_assets import save_source_images
        image_saver=save_source_images
    session=await database.agent_sessions.find_one({'id':session_id,'didacticImportToken':token,'projectId':None})
    if not session or session.get('didacticImportStatus')!='queued':return
    query={'id':session_id,'didacticImportToken':token,'projectId':None}
    claimed=await database.agent_sessions.update_one({**query,'didacticImportStatus':'queued'},
        {'$set':{'didacticImportStatus':'processing','didacticImportHeartbeat':now()}})
    if not claimed.modified_count:return
    async def heartbeat():
        while True:
            await database.agent_sessions.update_one(query,{'$set':{'didacticImportHeartbeat':now()}})
            await asyncio.sleep(10)
    beat=asyncio.create_task(heartbeat())
    try:
        async with _gate:
            sources=[];images=[]
            for n,pending in enumerate(session['didacticPendingSources'],1):
                await database.agent_sessions.update_one(query,{'$set':{'didacticImportStatus':'processing',
                    'didacticImportMessage':f'Extraindo arquivo {n} de {len(session["didacticPendingSources"])}: {pending["filename"]}. Sem IA ou conversor pago.'}})
                raw=await reader(database,pending)
                try:source=await asyncio.to_thread(extract,pending['filename'],raw)
                except Exception as exc:raise ValueError('Não foi possível preservar o arquivo ('+type(exc).__name__+'). Confira o original e reenvie; nada será descartado para continuar.') from exc
                suffix='_'+pending['occurrence'];source['id']+=suffix
                for block in source['blocks']:
                    block['id']+=suffix;block['origin']['sourceId']=source['id']
                    if block.get('relatedBlockId'):block['relatedBlockId']+=suffix
                for image in source['images']:image['sourceBlockId']+=suffix
                images.extend(source['images'])
                if sum(len(i['data']) for i in images)>60_000_000:raise ValueError('Imagens excedem 60 MB. Divida os materiais.')
                source['rawFileId']=pending['rawFileId'];sources.append(public_source(source));del raw
            if len(json.dumps(sources,ensure_ascii=False).encode())>4_000_000:raise ValueError('Inventário maior que 4 MB. Divida os materiais, sem truncar.')
            metadata=await image_saver(database,images,session.get('userId'),session.get('companyId'))
            config=dict(session['didacticImportConfig']);structure=build_structure(sources,config);config['title']=structure['title']
            if structure['totalSlides']>500:raise ValueError('Mais de 500 telas propostas. Divida o material para revisar com segurança.')
            values={'didacticSources':sources,'documentExtraction':metadata,'config':config,'structure':structure,'storyboard':None,
                'didacticSourceApproval':None,'generationBudgetApproval':None,'mediaConfig':{},'didacticIllustrations':[],
                'contentText':'\n\n'.join(b['text'] for s in sources for b in s['blocks']),'fileName':'; '.join(s['filename'] for s in sources),
                'analysis':{'title':structure['title'],'summary':'Estruturação do material original; atividades derivadas separadas.'},
                'step':'structured','didacticImportStatus':'completed','didacticImportMessage':'Originais preservados e estrutura pronta para revisão.','updatedAt':now()}
            await database.agent_sessions.update_one(query,{'$set':values})
    except Exception as exc:
        await database.agent_sessions.update_one(query,{'$set':{'didacticImportStatus':'failed','didacticImportMessage':str(exc)[:500],
            'step':session.get('didacticImportPreviousStep','created'),'updatedAt':now()}})
    finally:
        beat.cancel();await asyncio.gather(beat,return_exceptions=True)
