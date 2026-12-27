import React,{useState,useRef} from 'react';
import {Dialog,DialogContent,DialogTitle,DialogDescription} from '../../../components/ui/dialog';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
import ComicResponseRepair from './ComicResponseRepair';
import PartialStoryboardRecovery from './PartialStoryboardRecovery';
import PartialStoryboardExecution from './PartialStoryboardExecution';
import PartialStoryboardDiagnostic from './PartialStoryboardDiagnostic';
import SavedTimelineEditorial from './SavedTimelineEditorial';
const brl=v=>v==null?'Indisponível':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(v);
const labels={reusable:'Salvo e aproveitável · sem novo envio',missing:'Faltante',review_required:'Salvo · exige revisão',response_saved_review:'Resposta recebida · revisar sem reenvio',partial_saved:'Recuperação parcial salva · sem reenvio'};
export default function StoryboardInventory({sessionId,onStarted}){
 const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[data,setData]=useState(null),[error,setError]=useState('');
 const lock=useRef(false);
 const [consent,setConsent]=useState(false),[ceiling,setCeiling]=useState('');
 const [saveNotice,setSaveNotice]=useState('');
 async function inspect(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');setData(null);setConsent(false);setOpen(true);
  try{
   const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/storyboard-inventory',{method:'GET',headers:authHeaders()});
   const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'Não foi possível consultar o inventário. Nenhuma geração foi iniciada.');
   setData(value);setCeiling(value.quote.brl==null?'':String(value.quote.brl).replace('.',','));
  }catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 async function saveReceived(row,timeline=false){
  const previewId=(timeline?row.receivedTimelinePreview:row.flashcardEnvelopePreview)?.previewId;
  if(lock.current||!previewId)return;
  lock.current=true;setBusy(true);setError('');setSaveNotice('');
  let saved=false;
  try{
   const path=timeline?'confirm-received-timeline':'confirm-received-flashcard-envelope';
   const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path+'/'+row.batch,{
    method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({previewId,confirm:true})});
   const value=await response.json();
   if(!response.ok||value.saved!==true)throw Error(typeof value.detail==='string'?value.detail:'Não foi possível confirmar o salvamento. Consulte o inventário sem gerar.');
   const label=timeline?`Linha do tempo salva com ${value.steps} etapas no rascunho.`:`${value.cards} cartões salvos no rascunho.`;
   saved=true;setSaveNotice(label+' A resposta original foi preservada e a geração não foi retomada.');
  }catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
  if(saved)await inspect();
 }
 async function start(){
  if(data?.quote.executionSupported===false){setError('Retomada parcial bloqueada até aprovar um plano sem reenvios.');return;}
  if(lock.current||!consent||!data||!onStarted)return;lock.current=true;setBusy(true);setError('');
  try{
   const post=async(path,body)=>{const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify(body)});const result=await response.json();if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'Não foi possível iniciar a execução protegida.');return result;};
   const approval=await post('approve-storyboard-spend',{revision:data.revision,ceilingBrl:Number(ceiling.replace(',','.')),confirm:true});
   await post('generate-storyboard-budgeted',{approvalId:approval.approvalId});
   setConsent(false);setOpen(false);await onStarted();
  }catch(e){setError(e.message);setConsent(false)}finally{lock.current=false;setBusy(false)}
 }
 async function resume(conceptual=false){
  if(data?.quote.executionSupported===false){setError('Retomada parcial bloqueada até aprovar um plano sem reenvios.');return;}
  if(lock.current||!data?.execution?.canResume||!onStarted)return;lock.current=true;setBusy(true);setError('');
  try{
   const path=conceptual?'complete-conceptual-storyboard-budgeted':'resume-storyboard-budgeted';
   const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({approvalId:data.execution.approvalId,...(conceptual?{confirmConceptual:true}:{})})});
   const result=await response.json();if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'Retomada bloqueada. Nenhum reenvio automático.');
   setOpen(false);await onStarted();
  }catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 return <><PartialStoryboardDiagnostic sessionId={sessionId}/><button type="button" onClick={inspect} disabled={busy} className="border border-cyan-600 rounded p-3" data-testid="storyboard-inventory">Consultar lotes salvos e orçamento — sem gerar</button>
  <Dialog open={open} onOpenChange={setOpen}><DialogContent className="!max-w-[1100px] !w-[94vw] max-h-[90vh] overflow-y-auto min-w-0">
   <div className="pr-8"><DialogTitle>Inventário e orçamento do Storyboard</DialogTitle><DialogDescription>A consulta é somente de leitura: não altera a estrutura, não reserva saldo e não inicia IA.</DialogDescription></div>
   {busy&&<p role="status">Conferindo lotes e cotação, sem gerar…</p>}{error&&<p role="alert">{error}</p>}
   {saveNotice&&<p role="status">{saveNotice}</p>}
   {data&&<><p>{data.totalSlides} slides · {data.totalBatches} lotes: {data.reusableBatches} aproveitáveis, {data.missingBatches} faltantes e {data.reviewBatches} para revisão.</p>
    {!!data.partialBatches&&<p>{data.partialBatches} lote(s) parcialmente recuperado(s) · {data.recoveredSlides} slides válidos preservados separadamente. Não significa Storyboard concluído.</p>}
    <section aria-label="Orçamento somente dos lotes faltantes" className="border rounded p-4 space-y-3">
     <h3 className="font-semibold">{data.quote.complete?'Provisão máxima dos lotes faltantes':'Orçamento incompleto · não aprovar geração'}</h3><strong className="text-xl">{brl(data.quote.brl)}</strong>
     <p>Até {data.quote.maximumCalls} chamadas de texto · modelo {data.quote.model}. Esta consulta não aprova gastos.</p><p className="text-sm">{data.quote.basis}</p>
     {data.quote.issues.map((issue,i)=><p role="status" key={i} className="text-amber-200">{issue}</p>)}
     <p className="text-xs">{data.quote.exchange.available?`Câmbio: ${data.quote.exchange.rate} R$/US$ · ${data.quote.exchange.asOfDate} · ${data.quote.exchange.source}`:'Cotação indisponível'}</p>
     {data.quote.executionSupported===false&&<p>A consulta não autoriza geração. Use a aprovação separada da retomada parcial abaixo; os slides recebidos não entram no novo envio.</p>}
    </section>
    <ol className="space-y-2">{data.rows.map(row=><li key={row.batch} className="border rounded p-3"><strong>Lote {row.batch} · {labels[row.status]}</strong><p>{row.slides.map(s=>`${s.number}. ${s.title}`).join(' · ')}</p>{row.reason&&<p className="text-amber-200">{row.reason}</p>}
     {row.comicReviewError&&<p role="alert">{row.comicReviewError}</p>}
     {row.partialReviewError&&<p role="alert">{row.partialReviewError}</p>}
     {row.flashcardEnvelopeIssue&&<p role="status">{row.flashcardEnvelopeIssue}</p>}
     {row.receivedTimelineIssue&&<p role="status">{row.receivedTimelineIssue}</p>}
     {row.receivedTimelineDiagnosis&&<details className="mt-3 rounded border border-cyan-700 p-3"><summary>Diagnóstico da resposta da linha do tempo — só leitura</summary>
      <h4 className="font-semibold">{row.receivedTimelineDiagnosis.title}</h4>
      <p>Formato: {row.receivedTimelineDiagnosis.format} · {row.receivedTimelineDiagnosis.length} caracteres. Conferido com o envio original.</p>
      {row.receivedTimelineDiagnosis.jsonLocation&&<p>O leitor de JSON parou na linha {row.receivedTimelineDiagnosis.jsonLocation.line}, coluna {row.receivedTimelineDiagnosis.jsonLocation.column}.</p>}
      {row.receivedTimelineDiagnosis.recoverable?<><p>Prévia somente de leitura. Não salva etapas nem autoriza retomada.</p>
       <ol className="list-decimal pl-5 space-y-2">{row.receivedTimelineDiagnosis.preview.map(step=><li key={step.label}><strong>{step.label}</strong><p>{step.text}</p></li>)}</ol></>:<p>{row.receivedTimelineDiagnosis.issue}</p>}
     </details>}
     <SavedTimelineEditorial key={row.batch} row={row} sessionId={sessionId} onSaved={async()=>{
      setSaveNotice('Cinco etapas salvas em uma substituição editorial. O original foi preservado e a geração não foi retomada.');
      await inspect();
     }}/>
     {row.receivedTimelinePreview&&<details className="mt-3 rounded border border-cyan-700 p-3"><summary>{row.receivedTimelinePreview.timeline.length===5?'Prévia das cinco etapas recebidas — sem gerar':'Prévia das três etapas recebidas — sem gerar'}</summary>
      <h4 className="font-semibold">{row.receivedTimelinePreview.title}</h4>
      <p>As etapas ficam na ordem original, com navegação anterior, próxima e acesso direto. Nada é acrescentado ao texto.</p>
      <ol className="list-decimal pl-5 space-y-2">{row.receivedTimelinePreview.timeline.map(step=><li key={step.label}><strong>{step.label}</strong><p>{step.text}</p></li>)}</ol>
      {row.receivedTimelinePreview.previewId&&<button type="button" disabled={busy} onClick={()=>saveReceived(row,true)} className="mt-3 rounded border border-cyan-500 p-2">Salvar linha do tempo — sem retomar</button>}
     </details>}
     {row.flashcardEnvelopePreview&&<details className="mt-3 rounded border border-cyan-700 p-3"><summary>Prévia dos flashcards recebidos — sem gerar</summary>
      <h4 className="font-semibold">{row.flashcardEnvelopePreview.title}</h4>
      <p>Encontrados {row.flashcardEnvelopePreview.deck.items.length} cartões completos na resposta vinculada: {row.flashcardEnvelopePreview.format}. Esta prévia não salva o lote, não inicia a retomada e não usa créditos.</p>
      <p>{row.flashcardEnvelopePreview.deck.intro}</p>
      <ol className="list-decimal pl-5 space-y-2">{row.flashcardEnvelopePreview.deck.items.map((card,i)=><li key={i}><strong>{card.front}</strong><p>{card.back}</p></li>)}</ol>
      {row.flashcardEnvelopePreview.previewId&&<button type="button" disabled={busy} onClick={()=>saveReceived(row)} className="mt-3 rounded border border-cyan-500 p-2">Salvar os cartões recebidos — sem retomar</button>}
     </details>}
     <PartialStoryboardRecovery sessionId={sessionId} fingerprint={data.inputFingerprint} row={row} onSaved={inspect}/>
     {row.comicReview&&<details className="mt-3"><summary>Conferir resposta HQ salva — sem gerar</summary>{row.comicReview.map((slide,i)=><section key={i} className="my-3 rounded border p-3 space-y-2">
      <h4 className="font-semibold">{slide.title}</h4><p>{slide.ordinaryWords} palavras no bloco comum · {slide.teachingWords??'—'} no ensino com quadrinhos · {slide.valid?'Contrato validado para recuperação':'Revisão necessária'}</p>
      {slide.issue&&<p role="alert" className="text-amber-200">{slide.issue}</p>}<p className="whitespace-pre-wrap">{slide.text}</p>
      {slide.comicLesson&&<pre className="max-h-96 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(slide.comicLesson,null,2)}</pre>}
     </section>)}</details>}
     <ComicResponseRepair sessionId={sessionId} fingerprint={data.inputFingerprint} row={row} onSaved={inspect}/>
    </li>)}</ol><p className="text-sm">{data.notice}</p><PartialStoryboardExecution sessionId={sessionId} data={data} onStarted={onStarted||(()=>window.location.reload())}/></>}
   {!data?.partialBatches&&!data?.partialExecution&&<>
   {data?.execution?.consumed&&<section className="border rounded p-4 space-y-3"><h3>Aprovação existente · teto {brl(data.execution.ceilingBrl)}</h3><p>{data.execution.reservedCalls} etapas reservadas · provisão acumulada {brl(data.execution.reservedBrl)} (não é fatura). A retomada mantém os mesmos contadores, reaproveita respostas recebidas e só envia etapas ainda não executadas. Sem mídias ou repetições.</p>{onStarted&&data.execution.canResume&&<><button type="button" disabled={busy} onClick={()=>resume()} className="border border-cyan-500 rounded p-3">Retomar aprovação existente — sem repetir envios</button>{data.rows.some(r=>r.status==='response_saved_review'&&r.slides.some(s=>s.type==='simulator'))&&<div className="border rounded p-3 space-y-2"><p>Alternativa: aprovar a versão conceitual do simulador com as regras salvas, sem tentar outra ilustração. Apenas o resumo faltante poderá ser enviado à IA, dentro da mesma aprovação. Não altera a estrutura nem a configuração original.</p><button type="button" disabled={busy} onClick={()=>resume(true)} className="border border-amber-500 rounded p-3">Concluir com simulador conceitual e resumo — mesmo teto</button></div>}</>}</section>}
   {onStarted&&data?.quote.complete&&!data?.execution?.consumed&&data.missingBatches>0&&<section className="border border-amber-600 rounded p-4 space-y-3" aria-label="Aprovação separada da geração protegida"><h3>Executar somente os faltantes · aprovação separada</h3><p>A consulta acima não gera. Este controle autoriza uma única execução com reserva antes de cada envio, sem repetições e sem gerar mídias. Uma falha pode ter custo; os resultados recebidos ficam salvos e não são reenviados automaticamente.</p><label>Teto em reais<input aria-label="Teto do Storyboard em reais" value={ceiling} onChange={e=>{setCeiling(e.target.value);setConsent(false)}} inputMode="decimal" className="block border bg-slate-900 p-2"/></label><label className="flex gap-2"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>Autorizo somente os lotes faltantes dentro deste teto, sem repetir chamadas ou gerar mídias.</label><button type="button" disabled={busy||!consent||!ceiling} onClick={start} className="border border-amber-600 rounded p-3">Aprovar teto e gerar somente faltantes</button></section>}
   </>}
   <div className="sticky bottom-0 bg-slate-950 py-3 flex justify-end"><button type="button" onClick={()=>setOpen(false)} className="border rounded px-4 py-2">Fechar sem gerar</button></div>
  </DialogContent></Dialog></>;
}
