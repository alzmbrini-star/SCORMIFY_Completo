import React,{useEffect,useRef,useState} from 'react';
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription} from '../../../components/ui/dialog';
import {Button} from '../../../components/ui/button';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';

const brl=v=>v==null?'A confirmar':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(v);
async function request(session,path,data,signal){
 const response=await fetch(getApiUrl()+'/api/agent/sessions/'+session+'/'+path,{method:data?'POST':'GET',headers:authHeaders(data?{'Content-Type':'application/json'}:{}),...(data?{body:JSON.stringify(data)}:{}),signal});
 const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'Não foi possível revisar o piloto.');return value;
}

export function PilotBudget({estimate}){
 if(!estimate)return null;
 const e=estimate;
 return <section aria-label="Orçamento do piloto em reais" className="space-y-4 border rounded-xl p-4 bg-slate-950/60">
  <h3 className="text-lg font-semibold">Orçamento do piloto · reais</h3>
  <div className="flex justify-between gap-4"><span>Storyboard · provisão de texto</span><strong>{brl(e.storyboard.brl)}</strong></div>
  <p className="text-sm text-slate-300">{e.storyboard.quantity} chamada(s) no máximo. {e.reusedStoryboard>0?`${e.reusedStoryboard} slides de Storyboard já salvos e reaproveitados.`:e.storyboard.basis}</p>
  <h4 className="font-semibold">Mídias e atividades · simulação preliminar</h4>
  <ul className="space-y-2 text-sm">{e.media.items.filter(i=>i.quantity>0).map(i=><li key={i.kind} className="flex justify-between gap-4"><span>{i.label} · {i.quantityRange?`${i.quantityRange.min}–${i.quantityRange.max} imagens (total usa o máximo)`:i.quantity}</span><span>{brl(i.brl)}</span></li>)}</ul>
  {e.media.planningOnly&&<p className="text-sm text-amber-200">HQ antes do Storyboard: projeção de 2 a 3 quadros por conteúdo, sem criar ou validar cenas inexistentes. O orçamento será recalculado após revisar os quadros reais.</p>}
  <div className="border-t pt-3 flex justify-between gap-4"><span>{e.complete?'Total estimado':'Subtotal conhecido · orçamento incompleto'}</span><strong>{brl(e.complete?e.estimatedBrl:e.knownSubtotalBrl)}</strong></div>
  {!e.complete&&<p role="status" className="text-amber-300 text-sm">A confirmar: {(e.missing||[]).join('; ')}. Valores ausentes não são gratuitos.</p>}
  <p className="text-xs text-slate-300">{e.exchange.available?`Dólar de referência: ${brl(e.exchange.rate)} · ${e.exchange.asOfDate} · ${e.exchange.source}`:'Cotação em reais indisponível; consulte novamente.'}</p>
  <p className="text-sm text-slate-300">{e.stageNotice} Esta consulta não aprova gastos. A criação do rascunho é sem geração. Texto, mídias e impostos podem ter custos distintos; estimativa não é fatura.</p>
 </section>;
}

export default function PilotModulesPanel({sessionId,structure}){
 const [modules,setModules]=useState([]),[keys,setKeys]=useState([]),[preview,setPreview]=useState(null);
 const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[consent,setConsent]=useState(false),[error,setError]=useState(''),[created,setCreated]=useState(null);
 const lock=useRef(false),revision=useRef(0);
 useEffect(()=>{const abort=new AbortController();revision.current++;setPreview(null);setKeys([]);setConsent(false);setCreated(null);
  request(sessionId,'pilot-options',null,abort.signal).then(data=>setModules(data.modules)).catch(e=>{if(e.name!=='AbortError')setError(e.message);});return()=>abort.abort();
 },[sessionId,structure]);
 const change=key=>{revision.current++;setKeys(old=>old.includes(key)?old.filter(k=>k!==key):[...old,key]);setPreview(null);setConsent(false);setCreated(null);};
 async function prepare(){
  if(lock.current||!keys.length)return;lock.current=true;setBusy(true);setError('');setConsent(false);setCreated(null);const current=revision.current;
  try{const value=await request(sessionId,'pilot-preview',{moduleKeys:keys});if(current!==revision.current)throw Error('A seleção mudou; prepare outra prévia.');setPreview(value);setOpen(true);}
  catch(e){setError(e.message);setPreview(null);}finally{lock.current=false;setBusy(false);}
 }
 async function create(){
  if(lock.current||!consent||!preview)return;lock.current=true;setBusy(true);setError('');
  try{setCreated(await request(sessionId,'pilot-create',{moduleKeys:keys,previewId:preview.previewId,confirm:true}));}
  catch(e){setError(e.message);setPreview(null);setConsent(false);}finally{lock.current=false;setBusy(false);}
 }
 const count=modules.filter(m=>keys.includes(m.key)).reduce((sum,m)=>sum+m.slides,0);
 return <section className="space-y-4 rounded-xl border border-cyan-800 bg-cyan-950/20 p-4" aria-label="Selecionar módulos do piloto">
  <h3 className="font-semibold text-lg">Escolha uma amostra antes de produzir tudo</h3>
  <p>O rascunho completo permanece intacto. Somente os módulos marcados entram no piloto separado; nenhuma geração começa nesta revisão.</p>
  <fieldset disabled={busy} className="grid md:grid-cols-2 gap-3"><legend className="sr-only">Módulos incluídos no piloto</legend>{modules.map(m=><label key={m.key} className="flex gap-3 border rounded-xl p-3"><input type="checkbox" checked={keys.includes(m.key)} onChange={()=>change(m.key)}/><span><strong>Módulo {m.number} · {m.title}</strong><span className="block text-sm text-slate-300">{m.slides} slides · {m.activities} atividades</span></span></label>)}</fieldset>
  <p role="status">{keys.length} módulo(s) · {count} slides selecionados de {modules.reduce((sum,m)=>sum+m.slides,0)} no rascunho completo.</p>
  <Button disabled={busy||!keys.length} onClick={prepare}>{busy?'Consultando…':'Preparar prévia e orçamento — sem gerar'}</Button>
  {error&&<p role="alert" className="text-red-400">{error}</p>}
  <Dialog open={open} onOpenChange={v=>{if(!busy)setOpen(v);}}><DialogContent className="!max-w-[1400px] w-[96vw] max-h-[94vh] overflow-y-auto">
   <DialogHeader><DialogTitle>Revisão do piloto · sem gerar</DialogTitle><DialogDescription>Amostra da estrutura existente, não uma prévia visual do curso final. Gerar Storyboard e mídias exige aprovação posterior.</DialogDescription></DialogHeader>
   {preview&&<><p>{preview.pilot.selectedModules} de {preview.pilot.originalModules} módulos · {preview.pilot.selectedSlides} de {preview.pilot.originalSlides} slides.</p>
    <div className="grid lg:grid-cols-2 gap-6 min-w-0"><section aria-label="Conteúdo selecionado" className="space-y-4 min-w-0">{preview.modules.map(m=><article key={m.key} className="border rounded-xl p-4"><h3 className="font-semibold">Módulo {m.number} · {m.title}</h3><ol className="list-decimal pl-6 space-y-3 mt-3">{m.outline.map((slide,i)=><li key={slide.id||i}><strong>{slide.title}</strong><span className="block text-sm text-slate-300">{slide.type}{slide.purpose?' · '+slide.purpose:''}</span></li>)}</ol></article>)}</section><PilotBudget estimate={preview.estimate}/></div>
    <label className="flex gap-2"><input type="checkbox" disabled={busy||!!created} checked={consent} onChange={e=>setConsent(e.target.checked)}/>Confirmo criar somente um rascunho piloto separado, sem gerar conteúdo ou mídias e sem aprovar gastos.</label>
    <div className="flex gap-3 justify-end"><Button variant="outline" disabled={busy} onClick={()=>setOpen(false)}>Fechar sem gerar</Button><Button disabled={busy||!consent||!!created} onClick={create}>Criar rascunho piloto — sem gerar</Button></div>
   </>}
   {created&&<p role="status" className="rounded-xl border border-emerald-600 p-4">Piloto salvo sem geração. <a className="underline font-semibold" target="_blank" rel="noopener noreferrer" href={created.url}>Abrir rascunho piloto</a>. O rascunho completo não foi alterado.</p>}
   {error&&<p role="alert" className="text-red-400">{error}</p>}
  </DialogContent></Dialog>
 </section>;
}

export function PilotStoryboardGate({sessionId,onGenerate,loading}){
 const [review,setReview]=useState(null),[consent,setConsent]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false);
 async function refresh(){if(lock.current)return;lock.current=true;setBusy(true);setConsent(false);setError('');try{setReview(await request(sessionId,'pilot-review'));}catch(e){setError(e.message);}finally{lock.current=false;setBusy(false);}}
 async function generate(){if(lock.current||!review||!consent)return;lock.current=true;setBusy(true);setError('');try{
  await request(sessionId,'pilot-approve-storyboard',{quoteId:review.estimate.id,ceilingBrl:review.estimate.storyboard.brl,confirm:true});
  await onGenerate();setReview(null);setConsent(false);
 }catch(e){setError(e.message);setReview(null);setConsent(false);}finally{lock.current=false;setBusy(false);}}
 return <section className="border rounded-xl p-4 space-y-4" aria-label="Aprovação do Storyboard piloto">
  <h3 className="font-semibold">Piloto isolado · aprovação do Storyboard</h3>
  <Button variant="outline" disabled={busy||loading} onClick={refresh}>Consultar orçamento do Storyboard piloto — sem gerar</Button>
  {review&&<><PilotBudget estimate={review.estimate}/>{review.attemptUsed?<p role="alert">Esta tentativa já foi iniciada. Não haverá nova chamada automática. Confira os lotes salvos antes de autorizar outra produção.</p>:<>
   <label className="flex gap-2"><input type="checkbox" checked={consent} disabled={busy||loading||!review.estimate.storyboard.complete} onChange={e=>setConsent(e.target.checked)}/>Autorizo uma execução do Storyboard somente dos módulos selecionados, com provisão de {brl(review.estimate.storyboard.brl)}. Não aprovo mídias.</label>
   <Button disabled={busy||loading||!consent||!review.estimate.storyboard.complete} onClick={generate}>Aprovar orçamento e gerar Storyboard do piloto</Button>
  </>}</>}
  {error&&<p role="alert" className="text-red-400">{error}</p>}
 </section>;
}
