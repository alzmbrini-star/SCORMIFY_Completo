import React,{useState,useRef} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
export default function PartialStoryboardRecovery({sessionId,fingerprint,row,onSaved}){
 const [preview,setPreview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false);
 const report=preview?.snapshot||row.partialReview;
 if(!report)return null;
 async function recover(confirm){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');
  try{
   const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/recover-partial-storyboard/'+row.batch,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({fingerprint,sourceDigest:row.partialResponseDigest,confirm,previewId:confirm?preview?.previewId:undefined})});
   const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Recuperação bloqueada; nada foi reenviado.');
   if(confirm){setPreview(null);await onSaved()}else setPreview(data);
  }catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 return <section aria-label={'Recuperação parcial do lote '+row.batch} className="mt-3 rounded border border-cyan-700 p-3 space-y-3">
  <h4 className="font-semibold">{row.partialConfirmed?'Recuperação parcial salva':'Revisão parcial da resposta original'}</h4>
  <p>{report.recoveredSlides} slides válidos · {report.missingSlides} ausentes · {report.reviewSlides} recebidos para revisão.</p>
  <p>Não conclui o lote nem altera o rascunho. O original fica intacto; somente os slides válidos são copiados para um registro separado, sem IA, mídias ou reserva de custos.</p>
  {report.rows.map(slide=><details key={slide.id} className="rounded border p-2"><summary>{slide.title} · {slide.status==='valid'?'Válido':slide.status==='missing'?'Ausente':'Revisão necessária'}</summary>
   {slide.issue&&<p role="alert">{slide.issue}</p>}<p className="whitespace-pre-wrap">{slide.text}</p>
   {slide.received&&<pre className="max-h-96 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(slide.received,null,2)}</pre>}
  </details>)}
  {error&&<p role="alert">{error}</p>}
  {!row.partialConfirmed&&<button type="button" disabled={busy} onClick={()=>recover(Boolean(preview))} className="border border-cyan-500 rounded p-3">{preview?'Confirmar recuperação parcial — preservar original':'Preparar recuperação parcial — sem IA'}</button>}
  {row.partialConfirmed&&<p>A retomada permanece bloqueada: confira as pendências e aprove um novo plano antes de qualquer envio. Os slides recuperados não serão reenviados automaticamente.</p>}
 </section>;
}
