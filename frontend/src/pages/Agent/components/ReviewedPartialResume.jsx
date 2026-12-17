import React,{useState,useRef} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
const brl=value=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(value);
export default function ReviewedPartialResume({sessionId}){
 const [preview,setPreview]=useState(null),[resume,setResume]=useState(null),[message,setMessage]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[consent,setConsent]=useState(false),[ceiling,setCeiling]=useState('');
 const lock=useRef(false);
 async function request(path,body){
  const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path,{method:body?'POST':'GET',headers:authHeaders(body?{'Content-Type':'application/json'}:{}),...(body?{body:JSON.stringify(body)}:{})});
  const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'Operação bloqueada; não reinicie a geração.');return value;
 }
 async function action(work){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{await work()}catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}}
 return <section className="border rounded p-4 space-y-3" aria-label="Correção dos quadros e retomada revisada">
 <h3>Respostas HQ recebidas · correção sem IA</h3><p>Divide um único quadro com duas ou três falas em quadros consecutivos da mesma cena. Preserva as falas, legendas, textos, perguntas e respostas. Não gera imagens e não altera o original recebido.</p>
 <button type="button" disabled={busy} onClick={()=>action(async()=>{setResume(null);setConsent(false);setPreview(await request('saved-panel-split-preview'))})}>Conferir redistribuição dos quadros — sem gerar</button>
 {preview&&<><p>{preview.savedSlides+preview.validReceivedSlides} slides já válidos preservados. {preview.corrections.reduce((n,c)=>n+c.changes.length,0)} correções propostas.</p>
 {preview.corrections.map(batch=><div key={batch.batch}>{batch.changes.map(change=><details key={change.id}><summary>{change.corrected.title}</summary>{change.corrected.comicLesson.panels.map((panel,i)=><div key={i} className="border rounded p-3 my-2"><strong>Quadro {i+1}</strong><p>{panel.scene}</p>{panel.dialogues.map((line,j)=><p key={j}><strong>{line.speaker}: {line.text}</strong></p>)}<small>{panel.caption}</small></div>)}</details>)}</div>)}
 {!!preview.corrections.length&&<button type="button" disabled={busy} onClick={()=>action(async()=>{const v=await request('confirm-saved-panel-split',{revision:preview.revision,confirm:true});setMessage(`${v.correctedSlides} slides corrigidos, sem IA. Originais e contadores preservados.`);setPreview(null);setResume(null)})}>Confirmar e salvar somente a redistribuição — sem IA</button>}</>}
 <hr/><h3>Retomar após revisão · mesmo teto acumulado</h3><button type="button" disabled={busy} onClick={()=>action(async()=>{const v=await request('reviewed-partial-resume-preview');setResume(v);setCeiling(String(v.additionalBrl).replace('.',','));setConsent(false)})}>Conferir faltantes e mesmo teto — sem gerar</button>
 {resume&&<><p>{resume.savedSlides} slides salvos · {resume.missingSlides} faltantes · até {resume.maximumCalls} novos envios. Provisão adicional {brl(resume.additionalBrl)}; acumulada {brl(resume.totalBrl)}; teto total mantido {brl(resume.ceilingBrl)}. Parcelas arredondadas não aumentam o teto.</p>
 <p>Uma tentativa por lote nunca enviado. A aprovação existente, suas reservas e respostas ficam preservadas. Uma falha interrompe sem repetição automática. Sem mídias.</p>
 <label>Limite adicional em reais<input aria-label="Limite adicional da retomada revisada" value={ceiling} onChange={e=>{setCeiling(e.target.value);setConsent(false)}} className="block bg-slate-900 border p-2"/></label>
 <label className="flex gap-2"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>Confirmo somente os lotes nunca enviados, dentro do limite adicional e do teto total existente, sem repetir chamadas ou gerar mídias.</label>
 <button type="button" disabled={busy||!consent||!ceiling} onClick={()=>action(async()=>{const v=await request('start-partial-storyboard',{approvalId:resume.approvalId,resumeRevision:resume.revision,confirmReviewed:true,additionalCeilingBrl:Number(ceiling.replace(',','.'))});setMessage(v.message);setResume(null);setConsent(false)})}>Confirmar e gerar somente os faltantes revisados</button></>}
 {busy&&<p role="status">Conferindo operação protegida…</p>}{message&&<p role="status">{message}</p>}{error&&<p role="alert">{error}</p>}
 </section>;
}
