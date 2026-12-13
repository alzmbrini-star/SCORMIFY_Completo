import React,{useState,useRef} from 'react';
import axios from 'axios';
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription} from '../ui/dialog';
import {authHeaders} from '../../contexts/AuthContext';
import {getApiUrl} from '../../utils/apiUrl';
import {resolveAssetUrls} from '../../utils/htmlUtils';

export default function SourceVisualComposition({project,onSaved}) {
 const [open,setOpen]=useState(false),[review,setReview]=useState(null),[consent,setConsent]=useState(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false),local=useRef(''),latest=useRef(project);latest.current=project;
 const url=getApiUrl()+'/api/projects/'+project.id+'/original-slides-visual';
 async function prepare(index=0){
  if(lock.current)return;lock.current=true;setBusy(true);setConsent(false);setError('');
  const snapshot=JSON.stringify(latest.current);
  try{
   const {data}=await axios.get(url,{headers:authHeaders(),params:{previewIndex:index}});
   if(JSON.stringify(latest.current)!==snapshot)throw Error('O curso mudou. Prepare outra revisão.');
   local.current=snapshot;setReview(data);
  }catch(e){setError(e.response?.data?.detail||e.message);setReview(null);}
  finally{lock.current=false;setBusy(false);}
 }
 async function apply(){
  if(lock.current||!consent||!review)return;
  if(JSON.stringify(latest.current)!==local.current){setError('O curso mudou. Prepare outra revisão.');setReview(null);setConsent(false);return;}
  lock.current=true;setBusy(true);setError('');
  try{
   await axios.post(url,{confirm:true,fingerprint:review.fingerprint},{headers:authHeaders()});
   await onSaved();setOpen(false);
  }catch(e){setError(e.response?.data?.detail||e.message);setConsent(false);setReview(null);}
  finally{lock.current=false;setBusy(false);}
 }
 return <>
  <div className="px-3 py-2 border-b text-sm flex gap-3 items-center"><button type="button" className="border rounded px-3 py-2" onClick={()=>{setOpen(true);setReview(null);setConsent(false);setError('');}}>Revisar composição dos originais — sem IA</button><span>Textos legíveis e imagens sem recorte; mantém os slides e as propostas.</span></div>
  <Dialog open={open} onOpenChange={v=>{if(!busy)setOpen(v);}}><DialogContent className="!max-w-[1440px] w-[96vw] max-h-[94vh] overflow-y-auto">
   <DialogHeader><DialogTitle>Composição visual dos originais</DialogTitle><DialogDescription>Revisão separada do rascunho. Nenhuma chamada de IA, geração de mídia ou cobrança.</DialogDescription></DialogHeader>
   <button type="button" className="border rounded p-3" disabled={busy} onClick={()=>prepare()}>Preparar revisão dos originais — sem aplicar</button>
   {review&&<>
    <p>{review.sourceCount} slides serão mantidos. As {review.pendingCount} propostas ficam intactas no rascunho.</p>
    <label>Slide da revisão<select aria-label="Slide da composição dos originais" className="block w-full p-2 border rounded bg-slate-950" value={review.previewIndex} disabled={busy} onChange={e=>prepare(Number(e.target.value))}>{review.rows.map((r,i)=><option key={r.id} value={i}>Slide {r.slide} · {r.panels} trecho(s) · {r.title}</option>)}</select></label>
    <iframe title="Prévia da composição dos originais" sandbox="allow-scripts" srcDoc={resolveAssetUrls(review.html)} className="w-full h-[580px] border rounded-lg"/>
    <p className="text-sm">Fontes maiores, painéis de leitura com avanço manual e imagens proporcionais. Capturas de páginas mantêm os textos incorporados; use Ampliar imagem. Texto e arquivos originais não são reescritos. IDs, quantidade, tempos e propostas são preservados. Haverá backup antes da aplicação.</p>
    <label className="flex gap-2"><input type="checkbox" disabled={busy} checked={consent} onChange={e=>setConsent(e.target.checked)}/>Revisei e aprovo aplicar a composição a todos os slides originais, preservando as propostas.</label>
   </>}
   {error&&<p role="alert" className="text-red-400">{error}</p>}
   {busy&&<p role="status">Aguarde a operação atual; não clique novamente.</p>}
   <div className="flex gap-3 justify-end"><button type="button" disabled={busy} onClick={()=>setOpen(false)}>Cancelar sem aplicar</button><button type="button" className="border rounded p-3" disabled={busy||!consent||!review} onClick={apply}>Confirmar composição em todos os originais — sem IA</button></div>
  </DialogContent></Dialog>
 </>;
}
