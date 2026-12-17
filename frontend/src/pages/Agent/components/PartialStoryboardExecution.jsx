import React,{useState,useRef} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
const brl=v=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(v);
export default function PartialStoryboardExecution({sessionId,data,onStarted}){
 const [consent,setConsent]=useState(false),[ceiling,setCeiling]=useState(String(data.quote.brl??'').replace('.',','));
 const [error,setError]=useState(''),[busy,setBusy]=useState(false);const lock=useRef(false);
 const existing=data.partialExecution;
 if(!existing&&(!data.partialBatches||!data.quote.complete))return null;
 async function start(){
  if(lock.current||existing?.consumed||(!existing&&!consent))return;
  lock.current=true;setBusy(true);setError('');
  try{
   const post=async(path,body)=>{const r=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify(body)});const v=await r.json();if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:'Retomada bloqueada, sem repetição.');return v;};
   const approval=existing||await post('approve-partial-storyboard',{revision:data.revision,ceilingBrl:Number(ceiling.replace(',','.')),confirm:true});
   await post('start-partial-storyboard',{approvalId:approval.approvalId});
   setConsent(false);await onStarted();
  }catch(e){setError(e.message);setConsent(false)}finally{lock.current=false;setBusy(false)}
 }
 return <section aria-label="Retomada parcial protegida" className="border border-cyan-600 rounded p-4 space-y-3">
  <h3 className="font-semibold">Gerar somente os IDs faltantes · aprovação separada</h3>
  <p>Preserva os slides recuperados, a resposta original e o rascunho completo. Uma única tentativa por etapa, com reserva antes do envio. Sem mídias, geração de imagens, áudio, conclusão dos cenários ou repetição automática.</p>
  {existing&&<p>Aprovação {existing.consumed?'já utilizada':'salva'} · teto {brl(existing.ceilingBrl)} · {existing.reservedCalls} envios reservados · provisão acumulada {brl(existing.reservedBrl)}. Não é fatura.</p>}
  {!existing&&<><label>Teto da retomada parcial em reais<input aria-label="Teto da retomada parcial em reais" inputMode="decimal" value={ceiling} onChange={e=>{setCeiling(e.target.value);setConsent(false)}} className="block bg-slate-900 border rounded p-2"/></label>
   <label className="flex gap-2"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>Autorizo somente os IDs faltantes, dentro deste teto, sem reenviar os recuperados nem gerar mídias.</label></>}
  {!existing?.consumed&&<button type="button" disabled={busy||(!existing&&!consent)} onClick={start} className="border border-cyan-500 rounded p-3">{existing?'Iniciar aprovação parcial salva — sem duplicar':'Aprovar teto e gerar somente IDs faltantes'}</button>}
  {existing?.consumed&&<p>Acompanhe a etapa Storyboard. Reabrir esta consulta não reinicia a tentativa. Uma falha exige revisão das respostas salvas, sem nova chamada automática.</p>}
  {error&&<p role="alert">{error}</p>}
 </section>;
}
