import React,{useRef,useState} from 'react';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';

const lineKey=({slideId,panel,line})=>JSON.stringify([slideId,panel,line]);

export default function ComicResponseRepair({sessionId,fingerprint,row,onSaved}){
 const [open,setOpen]=useState(false),[text,setText]=useState('{}'),[preview,setPreview]=useState(null),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 const [selected,setSelected]=useState({});
 const lock=useRef(false);
 const missing=(row.comicReview||[]).filter(s=>s.missingComicLesson);
 const lines=(row.comicReview||[]).flatMap(s=>(s.speakerIssues||[]).map(issue=>({...issue,title:s.title,names:s.speakerOptions||[]})));
 const fixingSpeakers=lines.length>0&&!missing.length;
 if((!missing.length&&!fixingSpeakers)||row.comicCompletionConfirmed)return null;
 async function send(confirm=false){
  if(lock.current)return;lock.current=true;setBusy(true);setNotice('');
  try{
   const correction=fixingSpeakers?{speakerFixes:lines.map(({slideId,panel,line})=>({slideId,panel,line,speaker:selected[lineKey({slideId,panel,line})]||''}))}:{lessons:JSON.parse(text)};
   const response=await fetch(getApiUrl()+`/api/agent/sessions/${encodeURIComponent(sessionId)}/comic-response-review/${row.batch}`,{
    method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({fingerprint,sourceDigest:row.comicResponseDigest,...correction,confirm,previewId:preview?.previewId})});
   const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Proposta inválida; nada foi sobrescrito.');
   if(confirm){setOpen(false);setPreview(null);onSaved?.();}else{setPreview(data);setNotice(fixingSpeakers?'Confira de quem é cada fala. A resposta original, os textos e o orçamento permanecem intactos.':'Confira os campos complementados. A resposta original e os custos permanecem intactos.');}
  }catch(e){setNotice(e.message||'Não foi possível confirmar a proposta.');}finally{lock.current=false;setBusy(false);}
 }
 return <div className="mt-3 space-y-3 rounded border border-amber-700 p-3">
  <button type="button" onClick={()=>setOpen(!open)} className="rounded border px-3 py-2">{fixingSpeakers?(open?'Ocultar revisão dos diálogos':'Corrigir nomes nos diálogos — sem IA'):(open?'Ocultar complementação':'Completar quadros ausentes — sem IA')}</button>
  {open&&<>
   {fixingSpeakers?<>
    <p className="text-sm">Escolha apenas quem diz cada fala sinalizada. O texto do balão, a cena, as perguntas e a resposta original não mudam. Preparar ou salvar a correção não retoma a geração nem usa créditos.</p>
    {lines.map(issue=><div key={lineKey(issue)} className="rounded border p-3 space-y-2">
     <p className="font-medium">{issue.title} · quadro {issue.panel+1} · fala {issue.line+1}</p>
     <p className="whitespace-pre-wrap">{issue.originalSpeaker}: {issue.text}</p>
     <label className="block">Nome aprovado · quadro {issue.panel+1}, fala {issue.line+1}<select aria-label={`Nome aprovado — ${issue.title}, quadro ${issue.panel+1}, fala ${issue.line+1}`} className="block rounded bg-slate-900 p-2" value={selected[lineKey(issue)]||''} disabled={busy} onChange={e=>{setSelected({...selected,[lineKey(issue)]:e.target.value});setPreview(null);setNotice('');}}>
      <option value="">Escolha no elenco</option>{issue.names.map(name=><option key={name}>{name}</option>)}
     </select></label>
    </div>)}
    <button type="button" disabled={busy||lines.some(l=>!selected[lineKey(l)])} onClick={()=>send(false)} className="rounded border px-3 py-2">Preparar prévia dos diálogos — sem gerar</button>
   </>:<>
   <p className="text-sm">Cole uma proposta escrita de comicLesson por ID, somente para os campos ausentes. Não substitui texto, personagens, questões ou quadros já recebidos. Nenhuma chamada de IA ou mídia; o original continua arquivado. Esta confirmação não gera o Storyboard.</p>
   <ul>{missing.map(s=><li key={s.id}><strong>{s.title}</strong> · ID: <code>{s.id}</code></li>)}</ul>
   <label className="block">Proposta escrita dos quadros ausentes<textarea aria-label="Proposta escrita dos quadros ausentes" rows={10} maxLength={50000} value={text} onChange={e=>{setText(e.target.value);setPreview(null);}} disabled={busy} className="block w-full rounded bg-slate-900 p-3 font-mono text-xs"/></label>
   <button type="button" disabled={busy} onClick={()=>send(false)} className="rounded border px-3 py-2">Validar complementação — sem IA</button>
   </>}
   {notice&&<p role="status" className="text-amber-200">{notice}</p>}
   {preview&&(fixingSpeakers?<div aria-label="Prévia dos diálogos corrigidos" role="region" className="space-y-3 rounded border border-cyan-700 p-3">
    <h4 className="font-semibold">Prévia dos diálogos corrigidos</h4>
    <p>O lote passou na validação. Nenhuma correção foi aplicada.</p>
    {preview.speakerChanges?.map(change=><div key={lineKey(change)}><strong>{change.originalSpeaker} → {change.speaker}</strong><p>{change.text}</p></div>)}
    <button type="button" disabled={busy} onClick={()=>send(true)} className="rounded border border-emerald-600 px-3 py-2">Salvar apenas os nomes revisados — sem retomar</button>
   </div>:<><div className="space-y-3">{preview.review.map((s,i)=><section key={i} className="rounded border p-3"><h4 className="font-semibold">{s.title}</h4><p>{s.text}</p>{s.comicLesson&&<pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(s.comicLesson,null,2)}</pre>}</section>)}</div>
    <button type="button" disabled={busy} onClick={()=>send(true)} className="rounded border border-emerald-600 px-3 py-2">Confirmar campos HQ ausentes — preservar original</button></>)}
  </>}
 </div>;
}
