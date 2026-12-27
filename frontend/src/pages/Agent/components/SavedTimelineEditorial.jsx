import React,{useRef,useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';

export default function SavedTimelineEditorial({sessionId,row,onSaved}){
 const [proposal,setProposal]=useState(''),[preview,setPreview]=useState(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false);
 const diagnosis=row.receivedTimelineDiagnosis;
 if(!diagnosis||diagnosis.recoverable||diagnosis.length>120||!['texto ou Markdown fora do JSON','resposta vazia'].includes(diagnosis.format))return null;
 async function submit(confirm){
  if(lock.current|| (confirm&&!preview))return;
  lock.current=true;setBusy(true);setError('');
  try{
   const steps=confirm?preview.timeline:JSON.parse(proposal);
   if(!Array.isArray(steps)||steps.length!==5)throw Error('Informe uma lista JSON com exatamente cinco etapas.');
   if(!confirm)setPreview(null);
   const body=confirm?{steps,previewId:preview.previewId,confirm:true}:{steps};
   const path=confirm?'confirm-editorial-timeline':'preview-editorial-timeline';
   const reply=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path+'/'+row.batch,{
    method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify(body)});
   const result=await reply.json();
   if(!reply.ok)throw Error(typeof result.detail==='string'?result.detail:'Não foi possível validar a substituição editorial.');
   if(confirm){
    if(result.saved!==true||result.steps!==5)throw Error('O salvamento não foi confirmado. Consulte o inventário sem gerar.');
    await onSaved();
   }else{setPreview(result);}
  }catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 return <details className="mt-3 rounded border border-cyan-700 p-3">
  <summary>Propor cinco etapas editoriais — sem IA</summary>
  <p>Substituição separada para a resposta sem conteúdo. O original e os outros lotes não mudam.</p>
  <label className="block my-2">Etapas editoriais (JSON)
   <textarea className="block w-full rounded border bg-slate-950 p-2" rows={5} maxLength={7500} value={proposal}
    onChange={e=>{setProposal(e.target.value);setPreview(null);setError('');}} disabled={busy}
    placeholder='[{"label":"Título","text":"Explicação","example":"Aplicação no atendimento"}]'/>
  </label>
  <button type="button" onClick={()=>submit(false)} disabled={busy||!proposal.trim()} className="rounded border p-2">Validar prévia editorial — sem salvar</button>
  {error&&<p role="alert">{error}</p>}
  {preview&&<section className="mt-3 space-y-2">
   <h4>{preview.title} · substituição editorial</h4>
   <ol className="list-decimal pl-5">{preview.timeline.map(step=><li key={step.label}><strong>{step.label}</strong><p>{step.text}</p><p>{step.example}</p></li>)}</ol>
   <button type="button" disabled={busy} onClick={()=>submit(true)} className="rounded border p-2">Salvar cinco etapas — preservar original</button>
  </section>}
 </details>;
}
