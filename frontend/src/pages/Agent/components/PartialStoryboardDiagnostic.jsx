import React,{useState,useRef} from 'react';
import {Dialog,DialogContent,DialogTitle,DialogDescription} from '../../../components/ui/dialog';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
import ReviewedPartialResume from './ReviewedPartialResume';
import SavedFlashcardsRepair from './SavedFlashcardsRepair';
const brl=v=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(v);
const labels={saved:'Salvo e validado',received:'Resposta recebida preservada',reserved_without_response:'Reservado · sem resposta salva localizada',not_sent:'Sem envio registrado',review:'Recebido · revisão necessária'};
export default function PartialStoryboardDiagnostic({sessionId}){
 const [open,setOpen]=useState(false),[data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 const lock=useRef(false);
 async function read(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');setOpen(true);
  try{const r=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/partial-storyboard-diagnostic',{method:'GET',headers:authHeaders()});const v=await r.json();if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:'Consulta indisponível. Nenhuma geração iniciada.');setData(v)}
  catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 async function recover(){
  if(lock.current||!data||data.run.active)return;lock.current=true;setBusy(true);setError('');setMessage('');
  try{const r=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/recover-received-partial-storyboard',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({revision:data.revision,confirm:true})});const v=await r.json();if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:'Recuperação bloqueada, sem geração.');setMessage(`${v.recoveredSlides} slides recebidos recuperados · ${v.completedBatches} lotes completos. Nenhuma chamada à IA, alteração de orçamento ou retomada da geração.`);lock.current=false;await read()}
  catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 return <><button type="button" onClick={read} disabled={busy} className="border border-cyan-500 rounded p-3">Diagnóstico da retomada — sem gerar</button>
 <Dialog open={open} onOpenChange={setOpen}><DialogContent className="!max-w-[1100px] !w-[94vw] max-h-[90vh] overflow-y-auto"><DialogTitle>Diagnóstico protegido da retomada</DialogTitle><DialogDescription>Consulta privada. Não reinicia tarefas, não envia à IA, não reserva valores e não gera mídias.</DialogDescription>
 {busy&&<p role="status">Conferindo registros salvos…</p>}{error&&<p role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
 {data&&<><p>{data.savedSlides} de {data.totalSlides} slides concluídos e salvos · {data.recoverableSlides} slides válidos em respostas recebidas · {data.reservedWithoutResponse} envios reservados sem resposta salva localizada.</p>
 <SavedFlashcardsRepair sessionId={sessionId} rows={data.rows} onChanged={read}/>
 <ReviewedPartialResume sessionId={sessionId}/>
 <p>{data.reservedCalls} envios reservados · provisão acumulada {brl(data.reservedBrl)} · teto {brl(data.ceilingBrl)}. Não é fatura nem estorno.</p>
 <p>Estado registrado: {data.run.status||'desconhecido'} · {data.run.active?'reserva de execução ainda ativa; recuperação bloqueada':'sem reserva de execução ativa; não haverá retomada automática'}.</p><p className="text-xs">Última renovação: {data.run.updatedAt} · validade: {data.run.leaseUntil}. Uma reserva ativa não comprova avanço.</p>
 <ol className="space-y-3">{data.rows.map(row=><li key={row.batch} className="border rounded p-3"><strong>Lote {row.batch} · {labels[row.status]}</strong><p>{row.titles.join(' · ')}</p>{row.issue&&<p role="alert">{row.issue}</p>}
 {row.review&&<><p>{row.review.recoveredSlides} válidos · {row.review.missingSlides} ausentes · {row.review.reviewSlides} para revisão. {row.canComplete?'Pode completar o checkpoint local sem gerar.':'Não será marcado como lote concluído.'}</p><details><summary>Conferir resposta salva — somente texto</summary>{row.review.rows.map(slide=><section key={slide.id}><h4>{slide.title} · {slide.status}</h4>{slide.issue&&<p>{slide.issue}</p>}<p className="whitespace-pre-wrap">{slide.text}</p>{slide.received&&<pre className="whitespace-pre-wrap text-xs max-h-80 overflow-auto">{JSON.stringify(slide.received,null,2)}</pre>}</section>)}</details></>}
 </li>)}</ol>
 {data.recoverableSlides>0&&<button type="button" disabled={busy||data.run.active} onClick={recover} className="border border-cyan-500 p-3 rounded">Recuperar apenas respostas recebidas — sem IA</button>}
 <p>Resposta ausente não será inventada nem reenviada. Originais, checkpoints existentes, estrutura, aprovação e contadores ficam preservados. Recuperar não conclui nem gera os slides que ainda faltam.</p></>}
 <div className="sticky bottom-0 bg-slate-950 py-3 flex gap-3 justify-end"><button type="button" disabled={busy} onClick={read}>Atualizar diagnóstico — sem gerar</button><button type="button" onClick={()=>setOpen(false)}>Fechar sem gerar</button></div></DialogContent></Dialog></>;
}
