import React,{useState,useRef} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
export default function SavedFlashcardsRepair({sessionId,rows=[],onChanged}){
 const eligible=rows.filter(r=>r.status==='received'&&r.review?.rows?.length===1&&r.review.rows[0].type==='flashcard');
 const [text,setText]=useState(''),[preview,setPreview]=useState(null),[closeReport,setCloseReport]=useState(null),[message,setMessage]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const lock=useRef(false);
 async function request(path,body){
  const r=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path,{method:body?'POST':'GET',headers:authHeaders(body?{'Content-Type':'application/json'}:{}),...(body?{body:JSON.stringify(body)}:{})});
  const v=await r.json();if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:'Operação bloqueada, sem geração.');return v;
 }
 async function action(work){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{await work()}catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}}
 return <section className="border rounded p-4 space-y-3" aria-label="Flashcards salvos e encerramento sem geração">
 <h3>Correção local dos seis flashcards · sem IA</h3>
 <p>Preserva o primeiro cartão recebido; os cinco versos adicionais precisam ser trechos literais da fonte anterior ao recurso. Salva um checkpoint separado, sem sobrescrever respostas ou slides existentes. Não retoma geração, não gera mídias e não modifica reservas.</p>
 {eligible.map(row=><div key={row.batch} className="space-y-3"><p>Lote {row.batch} · {row.titles.join(' · ')}</p>
 <label>Composição aprovada dos seis flashcards (JSON)<textarea aria-label="Composição aprovada dos seis flashcards" value={text} maxLength={20000} rows={7} onChange={e=>{setText(e.target.value);setPreview(null)}} className="w-full border rounded bg-slate-900 p-3 font-mono text-sm" placeholder='Cole somente resourceLayout: {"kind":"cards","title":"...","intro":"...","items":[...]}'/></label>
 <button type="button" disabled={busy||!text} onClick={()=>action(async()=>{const v=await request('saved-flashcards-preview',{batch:row.batch,layout:JSON.parse(text)});setPreview(v)})}>Validar seis flashcards — sem IA</button>
 {preview?.batch===row.batch&&<><p>{preview.savedSlides} slides existentes preservados · 1 recurso corrigido com 6 cartões · R$ 0,00 de chamadas adicionais.</p><p>{preview.warning}</p><ol>{preview.correctedSlide.resourceLayout.items.map((item,i)=><li key={i} className="border rounded p-3 my-2"><strong>{item.front}</strong><p>{item.back}</p></li>)}</ol>
 <button type="button" disabled={busy} onClick={()=>action(async()=>{const v=await request('confirm-saved-flashcards',{batch:preview.batch,layout:preview.correctedSlide.resourceLayout,revision:preview.revision,confirm:true});setMessage(`${v.cards} flashcards salvos em 1 recurso; ${v.preservedSlides} slides anteriores preservados. Sem IA ou retomada.`);setPreview(null);if(onChanged)await onChanged()})}>Confirmar seis flashcards — preservar originais</button></>}
 </div>)}
 <hr/><h3>Encerrar estado expirado · sem retomar</h3>
 <button type="button" disabled={busy} onClick={()=>action(async()=>setCloseReport(await request('partial-storyboard-diagnostic')))}>Conferir encerramento — somente leitura</button>
 {closeReport&&<><p>Estado: {closeReport.run.status} · {closeReport.run.active?'execução ativa; encerramento bloqueado':'sem reserva de execução ativa'}. {closeReport.savedSlides} slides salvos; reservas e teto serão mantidos.</p>
 <button type="button" disabled={busy||closeReport.run.active||closeReport.run.status!=='running'} onClick={()=>action(async()=>{await request('close-expired-partial-storyboard',{revision:closeReport.revision,confirm:true});setMessage('Estado expirado encerrado. Sem retomada; slides, respostas, aprovação e reservas preservados.');setCloseReport(null);if(onChanged)await onChanged()})}>Encerrar somente tarefa expirada — sem gerar</button></>}
 {busy&&<p role="status">Conferindo operação local protegida…</p>}{message&&<p role="status">{message}</p>}{error&&<p role="alert">{error}</p>}
 </section>;
}
