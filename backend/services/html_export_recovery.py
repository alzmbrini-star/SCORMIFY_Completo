"""Provider-free HTML export leases, media hydration and progress."""
import asyncio
import hashlib
import json
import re
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPORT = ContextVar('html_export_report', default=None)
WORKER = uuid.uuid4().hex
ACTIVE = {}
LEASE_SECONDS = 120
ASSET = re.compile(r'(?:https?://[^\s"\'<>\\]+)?/api/projects/([A-Za-z0-9_-]+)/assets/([A-Za-z0-9_.-]+)(?=[?"\'<>\\]|$)(?:\?[^\s"\'<>\\]*)?')


def now(): return datetime.now(timezone.utc).isoformat()


def source_revision(project):
    return hashlib.sha256(json.dumps(project.get('course') or {}, sort_keys=True,
                                    ensure_ascii=False, default=str).encode()).hexdigest()


def attempt_fields():
    return {'htmlAttempt': uuid.uuid4().hex, 'htmlWorker': WORKER, 'heartbeatAt': now(),
            'leaseUntil': (datetime.now(timezone.utc)+timedelta(seconds=LEASE_SECONDS)).isoformat()}


def public_status(job):
    result={k:job.get(k) for k in ('id','status','progress','message','result','heartbeatAt','exportOptions','sourceRevision')}
    ident=job['id']
    active=ident in ACTIVE and not ACTIVE[ident].done()
    expired=not job.get('leaseUntil') or job['leaseUntil'] < now()
    interrupted=job.get('status')=='processing' and not active and expired
    if interrupted:
        result.update(status='interrupted',message='A tarefa foi interrompida ou perdeu o acompanhamento. Pode recuperar o HTML usando as mídias salvas, sem gerar mídias.')
    result['recoverable']=not active and (interrupted or job.get('status') in ('failed','interrupted','error'))
    return result


async def report(progress, message):
    callback=REPORT.get()
    if callback: await callback({'progress':progress,'message':message})


def image_progress_bridge(slide_index, slide_total):
    """Ordered, bounded worker-thread notifications; never starts another job."""
    callback = REPORT.get()
    if not callback:
        return None
    loop = asyncio.get_running_loop()
    labels = {'preparing': 'preparando cópia sem perdas', 'cached': 'reutilizando cópia pronta',
              'ready': 'imagem pronta', 'original': 'usando original preservado'}
    def notify(index, total, state):
        done = index if state in ('ready', 'original') else index - 1
        progress = 35 + int(40 * (slide_index + done / max(1, total)) / max(1, slide_total))
        message = f'Slide {slide_index+1} de {slide_total} · imagem {index} de {total} deste bloco: {labels[state]}'
        future = asyncio.run_coroutine_threadsafe(callback({'progress': progress, 'message': message}), loop)
        try:
            future.result(timeout=5)
        except Exception:
            future.cancel()  # Failed progress reporting must not abort encoding.
    return notify


async def hydrate_assets(project, db, assets_dir):
    """Restore only referenced own-project files, never the historical library.

    Canonicalization is export-copy-only. In particular, display query strings
    and absolute own-project URLs must not turn into filenames or HTTP loops.
    """
    pid=project['id'];names=set()
    def visit(value):
        if isinstance(value,dict):return {k:visit(v) for k,v in value.items()}
        if isinstance(value,list):return [visit(v) for v in value]
        if not isinstance(value,str):return value
        def replace(match):
            owner,name=match.groups()
            if owner!=pid or '..' in name:return match[0]
            names.add(name)
            return f'/api/projects/{pid}/assets/{name}'
        return ASSET.sub(replace,value)
    project={**project,'course':visit(project.get('course') or {})}
    from services.asset_store import restore_asset_to_path
    for index,name in enumerate(sorted(names)):
        await report(20+int(14*index/max(1,len(names))),f'Recuperando mídia {index+1} de {len(names)}: {name}')
        local=Path(assets_dir)/name
        if not local.is_file() or local.stat().st_size==0:
            try: ready=await asyncio.wait_for(restore_asset_to_path(db,pid,name,local),timeout=45)
            except asyncio.TimeoutError:
                raise ValueError(f'Tempo esgotado ao recuperar a mídia {name}. O curso foi preservado; recupere a tarefa novamente.') from None
            if not ready:
                raise ValueError(f'A mídia {name} não está disponível para o HTML. Nenhuma mídia foi regenerada.')
    return project
