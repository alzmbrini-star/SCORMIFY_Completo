import React, {useCallback,useState} from 'react';
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription} from './ui/dialog';
import {Button} from './ui/button';
import {authHeaders} from '../contexts/AuthContext';
import {getApiUrl} from '../utils/apiUrl';
import {resolveAssetUrls} from '../utils/htmlUtils';
import {prepareComicImages} from '../utils/comicImages';
import ComicCompositionPanel from './ComicCompositionPanel';

export default function ComicReaderDialog({projectId,onClose,onSaved,onBeforeReview}) {
  const [preview,setPreview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[index,setIndex]=useState(0),[confirm,setConfirm]=useState(false),[saved,setSaved]=useState(null);
  const [readingMode,setReadingMode]=useState(false),[revision,setRevision]=useState(null),[readingReview,setReadingReview]=useState(null);
  const [compositionMode,setCompositionMode]=useState(false);
  const request=useCallback(async (path,body)=>{
    const response=await fetch(getApiUrl()+'/api/projects/'+encodeURIComponent(projectId)+'/comic-reader/'+path,{method:body?'POST':'GET',headers:authHeaders({'Content-Type':'application/json'}),...(body?{body:JSON.stringify(body)}:{})});
    const data=await response.json();if(!response.ok)throw Error(data.detail||'Não foi possível concluir a revisão.');return data;
  },[projectId]);
  async function prepare(){setBusy(true);setError('');try{await onBeforeReview?.();setPreview(await request('preview'));setIndex(0);setConfirm(false);}catch(e){setError(e.message);}finally{setBusy(false);}}
  async function apply(){setBusy(true);setError('');try{const data=await request('apply',{fingerprint:preview.fingerprint,confirm});setSaved(data);await onSaved?.();onClose?.();}catch(e){setError(e.message);}finally{setBusy(false);}}
  async function readRevision(file) {
    setError('');setRevision(null);setReadingReview(null);setConfirm(false);
    if(!file)return;
    setBusy(true);
    try {
      if(file.size>800000)throw Error('O arquivo de revisão é grande demais.');
      const data=JSON.parse(await file.text());
      if(data?.projectId!==projectId||!Array.isArray(data?.rows))throw Error('Escolha o arquivo de revisão deste curso.');
      setRevision(data);
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function previewReading() {
    setError('');setBusy(true);setConfirm(false);setReadingReview(null);
    try {setReadingReview(await request('reading-preview',revision));}
    catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function applyReading() {
    setError('');setBusy(true);
    try {
      await request('reading-apply',{fingerprint:readingReview.fingerprint,confirm,revision});
      await onSaved?.();onClose?.();
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const changes=readingReview?.chapters?.filter(row=>row.changed)||[];
  return <Dialog open onOpenChange={open=>{if(!open&&!busy)onClose();}}><DialogContent className="!max-w-[96vw] w-[96vw] h-[94vh] flex flex-col overflow-hidden"><DialogHeader><DialogTitle>HQ · leitura em etapas e exportação leve</DialogTitle><DialogDescription>Reaproveita imagens e textos. Não gera conteúdo, mídias ou cobranças. Só aplica depois da confirmação.</DialogDescription></DialogHeader>
    <div className="overflow-y-auto min-h-0 flex-1 space-y-3">
      <Button variant="outline" disabled={busy} onClick={()=>{setCompositionMode(false);setReadingMode(!readingMode);setError('');setConfirm(false);}}>
        {readingMode?'Voltar ao agrupamento da HQ':'Importar revisão das explicações'}
      </Button>
      <Button className="ml-2" variant="outline" disabled={busy} onClick={()=>{setReadingMode(false);setCompositionMode(!compositionMode);setError('');setConfirm(false);}}>
        {compositionMode?'Voltar ao leitor':'Composição assimétrica'}
      </Button>
      {compositionMode?<ComicCompositionPanel projectId={projectId} request={request} onSaved={onSaved} onClose={onClose} busy={busy} setBusy={setBusy}/>
       :readingMode?<div className="space-y-4 rounded border p-4">
        <p>Use o arquivo JSON da revisão aprovada. Somente as telas Entenda da versão salva serão revistas. Salve edições pendentes antes de prosseguir.</p>
        <label className="block">Arquivo de revisão (.json)<input type="file" accept=".json,application/json" className="block mt-2" disabled={busy} onChange={e=>readRevision(e.target.files?.[0])}/></label>
        <Button disabled={busy||!revision} onClick={previewReading}>Conferir revisão — sem aplicar</Button>
        {readingReview&&<>
          <p role="status">{changes.length} sequências com textos revisados. Imagens, balões, perguntas, notas e interações não serão alterados.</p>
          {readingReview.chapters.map(row=><details key={row.slide} className="rounded border p-3">
            <summary>Slide {row.slide} · {row.changed?'revisado':'já atualizado'} · {row.titles[0]}</summary>
            <ul className="list-disc pl-6">{row.titles.map((title,i)=><li key={i}>{title}</li>)}</ul>
          </details>)}
          {changes.length>0&&<>
            <label className="flex gap-3"><input type="checkbox" checked={confirm} disabled={busy} onChange={e=>setConfirm(e.target.checked)}/>Confirmo os textos e títulos revisados. A versão anterior será preservada.</label>
            <Button disabled={busy||!confirm} onClick={applyReading}>Aplicar somente as explicações — sem gerar</Button>
          </>}
        </>}
      </div>:<>
      {!preview&&<Button disabled={busy} onClick={prepare}>Preparar prévia — sem aplicar</Button>}
      {preview&&<><p>{preview.originalSlides} slides atuais → {preview.resultSlides} páginas principais · {preview.chapters.length} sequências compatíveis. {preview.notice}</p>
        {preview.chapters.length>0&&<><label>Sequência da prévia · HQ em 16:9 <select className="bg-slate-900 border rounded p-2 ml-3" value={index} onChange={e=>setIndex(Number(e.target.value))}>{preview.chapters.map((row,i)=><option key={i} value={i}>Originais {row.sources.join(', ')} · {row.title}</option>)}</select></label><div className="mx-auto" style={{width:'min(100%, 113.7778vh)'}}><iframe key={index} title="Prévia da leitura HQ" sandbox="allow-scripts" srcDoc={resolveAssetUrls(prepareComicImages(preview.chapters[index].html))} style={{width:'100%',height:'auto',aspectRatio:'16 / 9'}} className="block border rounded-xl bg-white"/></div></>}
        <p className="text-sm text-amber-200">A exportação usa cópias WebP de alta qualidade (88), com até 1440 px e sem ampliar imagens menores. Não é compressão sem perdas. Os originais ficam intactos. A nova quantidade de páginas mantém todas as perguntas e explicações nas etapas internas; a prática não ganha nota formal. Exporte novamente HTML/SCORM após aplicar. Os balões ficam dentro dos cenários. Confira a posição na prévia: não há detecção automática de rostos.</p>
        {!saved&&preview.chapters.length>0&&<><label className="flex gap-3"><input type="checkbox" checked={confirm} disabled={busy} onChange={e=>setConfirm(e.target.checked)}/>Confirmo o agrupamento revisado, as perguntas separadas e a versão leve, mantendo cópia do curso anterior.</label><Button disabled={busy||!confirm} onClick={apply}>Aplicar HQ e versão leve — sem gerar</Button></>}
        {saved&&<p role="status" className="text-emerald-300">Aplicado e salvo. Cópia anterior preservada: {saved.backupId}. Exporte novamente para receber este visual.</p>}
        {!preview.chapters.length&&<p>Não há HQs compatíveis pendentes. Nenhum conteúdo foi alterado.</p>}
      </>}
      </>}
      {error&&<p role="alert" className="text-red-400">{error}</p>}
    </div><Button variant="outline" disabled={busy} onClick={onClose}>Fechar</Button>
  </DialogContent></Dialog>;
}
