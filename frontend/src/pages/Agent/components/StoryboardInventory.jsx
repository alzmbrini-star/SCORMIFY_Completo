import React,{useState,useRef} from 'react';
import {Dialog,DialogContent,DialogTitle,DialogDescription} from '../../../components/ui/dialog';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
const brl=v=>v==null?'Indisponível':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(v);
const labels={reusable:'Salvo e aproveitável · sem novo envio',missing:'Faltante',review_required:'Salvo · exige revisão',response_saved_review:'Resposta recebida · revisar sem reenvio'};
export default function StoryboardInventory({sessionId}){
 const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[data,setData]=useState(null),[error,setError]=useState('');
 const lock=useRef(false);
 async function inspect(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');setData(null);setOpen(true);
  try{
   const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/storyboard-inventory',{method:'GET',headers:authHeaders()});
   const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'Não foi possível consultar o inventário. Nenhuma geração foi iniciada.');
   setData(value);
  }catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 return <><button type="button" onClick={inspect} disabled={busy} className="border border-cyan-600 rounded p-3" data-testid="storyboard-inventory">Consultar lotes salvos e orçamento — sem gerar</button>
  <Dialog open={open} onOpenChange={setOpen}><DialogContent className="!max-w-[1100px] !w-[94vw] max-h-[90vh] overflow-y-auto min-w-0">
   <div className="pr-8"><DialogTitle>Inventário e orçamento do Storyboard</DialogTitle><DialogDescription>Somente leitura. Não altera a estrutura, não reserva saldo e não inicia IA.</DialogDescription></div>
   {busy&&<p role="status">Conferindo lotes e cotação, sem gerar…</p>}{error&&<p role="alert">{error}</p>}
   {data&&<><p>{data.totalSlides} slides · {data.totalBatches} lotes: {data.reusableBatches} aproveitáveis, {data.missingBatches} faltantes e {data.reviewBatches} para revisão.</p>
    <section aria-label="Orçamento somente dos lotes faltantes" className="border rounded p-4 space-y-3">
     <h3 className="font-semibold">{data.quote.complete?'Provisão máxima dos lotes faltantes':'Orçamento incompleto · não aprovar geração'}</h3><strong className="text-xl">{brl(data.quote.brl)}</strong>
     <p>Até {data.quote.maximumCalls} chamadas de texto · modelo {data.quote.model}. Nenhum gasto aprovado.</p><p className="text-sm">{data.quote.basis}</p>
     {data.quote.issues.map((issue,i)=><p role="status" key={i} className="text-amber-200">{issue}</p>)}
     <p className="text-xs">{data.quote.exchange.available?`Câmbio: ${data.quote.exchange.rate} R$/US$ · ${data.quote.exchange.asOfDate} · ${data.quote.exchange.source}`:'Cotação indisponível'}</p>
    </section>
    <ol className="space-y-2">{data.rows.map(row=><li key={row.batch} className="border rounded p-3"><strong>Lote {row.batch} · {labels[row.status]}</strong><p>{row.slides.map(s=>`${s.number}. ${s.title}`).join(' · ')}</p>{row.reason&&<p className="text-amber-200">{row.reason}</p>}</li>)}</ol><p className="text-sm">{data.notice}</p></>}
   <div className="sticky bottom-0 bg-slate-950 py-3 flex justify-end"><button type="button" onClick={()=>setOpen(false)} className="border rounded px-4 py-2">Fechar sem gerar</button></div>
  </DialogContent></Dialog></>;
}
