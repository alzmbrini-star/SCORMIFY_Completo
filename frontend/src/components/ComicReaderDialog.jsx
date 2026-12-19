import React, {useState} from 'react';
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription} from './ui/dialog';
import {Button} from './ui/button';
import {authHeaders} from '../contexts/AuthContext';
import {getApiUrl} from '../utils/apiUrl';
import {resolveAssetUrls} from '../utils/htmlUtils';
import {prepareComicImages} from '../utils/comicImages';

export default function ComicReaderDialog({projectId,onClose,onSaved,onBeforeReview}) {
  const [preview,setPreview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[index,setIndex]=useState(0),[confirm,setConfirm]=useState(false),[saved,setSaved]=useState(null);
  async function request(path,body) {
    const response=await fetch(getApiUrl()+'/api/projects/'+encodeURIComponent(projectId)+'/comic-reader/'+path,{method:body?'POST':'GET',headers:authHeaders({'Content-Type':'application/json'}),...(body?{body:JSON.stringify(body)}:{})});
    const data=await response.json();if(!response.ok)throw Error(data.detail||'Não foi possível concluir a revisão.');return data;
  }
  async function prepare(){setBusy(true);setError('');try{await onBeforeReview?.();setPreview(await request('preview'));setIndex(0);setConfirm(false);}catch(e){setError(e.message);}finally{setBusy(false);}}
  async function apply(){setBusy(true);setError('');try{const data=await request('apply',{fingerprint:preview.fingerprint,confirm});setSaved(data);await onSaved?.();onClose?.();}catch(e){setError(e.message);}finally{setBusy(false);}}
  return <Dialog open onOpenChange={open=>{if(!open&&!busy)onClose();}}><DialogContent className="!max-w-[96vw] w-[96vw] h-[94vh] flex flex-col overflow-hidden"><DialogHeader><DialogTitle>HQ · leitura em etapas e exportação leve</DialogTitle><DialogDescription>Reaproveita imagens e textos. Não gera conteúdo, mídias ou cobranças. Só aplica depois da confirmação.</DialogDescription></DialogHeader>
    <div className="overflow-y-auto min-h-0 flex-1 space-y-3">
      {!preview&&<Button disabled={busy} onClick={prepare}>Preparar prévia — sem aplicar</Button>}
      {preview&&<><p>{preview.originalSlides} slides atuais → {preview.resultSlides} páginas principais · {preview.chapters.length} sequências compatíveis. {preview.notice}</p>
        {preview.chapters.length>0&&<><label>Sequência da prévia · HQ em 16:9 <select className="bg-slate-900 border rounded p-2 ml-3" value={index} onChange={e=>setIndex(Number(e.target.value))}>{preview.chapters.map((row,i)=><option key={i} value={i}>Originais {row.sources.join(', ')} · {row.title}</option>)}</select></label><div className="mx-auto" style={{width:'min(100%, 113.7778vh)'}}><iframe key={index} title="Prévia da leitura HQ" sandbox="allow-scripts" srcDoc={resolveAssetUrls(prepareComicImages(preview.chapters[index].html))} style={{width:'100%',height:'auto',aspectRatio:'16 / 9'}} className="block border rounded-xl bg-white"/></div></>}
        <p className="text-sm text-amber-200">A exportação usa cópias WebP de alta qualidade (88), com até 1440 px e sem ampliar imagens menores. Não é compressão sem perdas. Os originais ficam intactos. A nova quantidade de páginas mantém todas as perguntas e explicações nas etapas internas; a prática não ganha nota formal. Exporte novamente HTML/SCORM após aplicar. Os balões ficam dentro dos cenários. Confira a posição na prévia: não há detecção automática de rostos.</p>
        {!saved&&preview.chapters.length>0&&<><label className="flex gap-3"><input type="checkbox" checked={confirm} disabled={busy} onChange={e=>setConfirm(e.target.checked)}/>Confirmo o agrupamento revisado, as perguntas separadas e a versão leve, mantendo cópia do curso anterior.</label><Button disabled={busy||!confirm} onClick={apply}>Aplicar HQ e versão leve — sem gerar</Button></>}
        {saved&&<p role="status" className="text-emerald-300">Aplicado e salvo. Cópia anterior preservada: {saved.backupId}. Exporte novamente para receber este visual.</p>}
        {!preview.chapters.length&&<p>Não há HQs compatíveis pendentes. Nenhum conteúdo foi alterado.</p>}
      </>}
      {error&&<p role="alert" className="text-red-400">{error}</p>}
    </div><Button variant="outline" disabled={busy} onClick={onClose}>Fechar</Button>
  </DialogContent></Dialog>;
}
