import React,{useRef,useState} from 'react';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';

export default function ComicResponseRepair({sessionId,fingerprint,row,onSaved}){
 const [open,setOpen]=useState(false),[text,setText]=useState('{}'),[preview,setPreview]=useState(null),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 const lock=useRef(false);
 const missing=(row.comicReview||[]).filter(s=>s.missingComicLesson);
 if(!missing.length||row.comicCompletionConfirmed)return null;
 async function send(confirm=false){
  if(lock.current)return;lock.current=true;setBusy(true);setNotice('');
  try{
   const lessons=JSON.parse(text);
   const response=await fetch(getApiUrl()+`/api/agent/sessions/${encodeURIComponent(sessionId)}/comic-response-review/${row.batch}`,{
    method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({fingerprint,sourceDigest:row.comicResponseDigest,lessons,confirm,previewId:preview?.previewId})});
   const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Proposta inválida; nada foi sobrescrito.');
   if(confirm){setOpen(false);setPreview(null);onSaved?.();}else{setPreview(data);setNotice('Confira os campos complementados. A resposta original e os custos permanecem intactos.');}
  }catch(e){setNotice(e.message||'Não foi possível confirmar a proposta.');}finally{lock.current=false;setBusy(false);}
 }
 return <div className="mt-3 space-y-3 rounded border border-amber-700 p-3">
  <button type="button" onClick={()=>setOpen(!open)} className="rounded border px-3 py-2">{open?'Ocultar complementação':'Completar quadros ausentes — sem IA'}</button>
  {open&&<>
   <p className="text-sm">Cole uma proposta escrita de comicLesson por ID, somente para os campos ausentes. Não substitui texto, personagens, questões ou quadros já recebidos. Nenhuma chamada de IA ou mídia; o original continua arquivado. Esta confirmação não gera o Storyboard.</p>
   <ul>{missing.map(s=><li key={s.id}><strong>{s.title}</strong> · ID: <code>{s.id}</code></li>)}</ul>
   <label className="block">Proposta escrita dos quadros ausentes<textarea aria-label="Proposta escrita dos quadros ausentes" rows={10} maxLength={50000} value={text} onChange={e=>{setText(e.target.value);setPreview(null);}} disabled={busy} className="block w-full rounded bg-slate-900 p-3 font-mono text-xs"/></label>
   <button type="button" disabled={busy} onClick={()=>send(false)} className="rounded border px-3 py-2">Validar complementação — sem IA</button>
   {notice&&<p role="status" className="text-amber-200">{notice}</p>}
   {preview&&<><div className="space-y-3">{preview.review.map((s,i)=><section key={i} className="rounded border p-3"><h4 className="font-semibold">{s.title}</h4><p>{s.text}</p>{s.comicLesson&&<pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(s.comicLesson,null,2)}</pre>}</section>)}</div>
    <button type="button" disabled={busy} onClick={()=>send(true)} className="rounded border border-emerald-600 px-3 py-2">Confirmar campos HQ ausentes — preservar original</button></>}
  </>}
 </div>;
}
