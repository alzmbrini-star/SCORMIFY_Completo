import React,{useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
const API=getApiUrl(),brl=value=>value==null?'A confirmar':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(value);
export default function DidacticOrganizationAIReview({sessionId,onSaved}){
 const [quote,setQuote]=useState(null),[preview,setPreview]=useState(null),[ceiling,setCeiling]=useState(''),[confirm,setConfirm]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function load(){setBusy(true);setError('');try{const r=await fetch(API+'/api/agent/sessions/'+sessionId+'/didactic-organization-quote',{headers:authHeaders()});const data=await r.json();if(!r.ok)throw new Error(data.detail||'Orçamento indisponível.');setQuote(data.quote);setPreview(data.preview);setConfirm(false);}catch(e){setError(e.message);}finally{setBusy(false);}}
 async function propose(){setBusy(true);setError('');try{const r=await fetch(API+'/api/agent/sessions/'+sessionId+'/didactic-organization-propose',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({confirm,quoteId:quote.id,ceilingBrl:Number(ceiling.replace(',','.'))})});const data=await r.json();if(!r.ok)throw new Error(data.detail||'A proposta não foi concluída.');setPreview(data.preview);setQuote(null);}catch(e){setError(e.message);setQuote(null);}finally{setBusy(false);}}
 async function apply(){setBusy(true);setError('');try{const r=await fetch(API+'/api/agent/sessions/'+sessionId+'/didactic-organization-apply',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({confirm:true,previewId:preview.id})});const data=await r.json();if(!r.ok)throw new Error(data.detail||'A prévia mudou.');setPreview(null);setQuote(null);onSaved(data.structure);}catch(e){setError(e.message);}finally{setBusy(false);}}
 return <details className="border border-violet-700 p-3 rounded" data-testid="didactic-ai-organization">
  <summary className="cursor-pointer font-semibold">Proposta opcional de módulos com IA — orçamento e revisão</summary>
  <p className="mt-2">A IA recebe títulos e trechos de abertura para sugerir nomes e limites de módulos. Não pode escrever o conteúdo-base: o servidor remonta os blocos originais. Até 80 blocos e a provisão de tokens informada; propostas que omitem, repetem ou reordenam blocos são rejeitadas. A opção local editável continua gratuita em créditos IA.</p>
  <button type="button" disabled={busy} onClick={load} className="underline my-2">Consultar orçamento da proposta IA — sem chamar IA</button>
  {error&&<p role="alert" className="text-red-300">{error}</p>}
  {quote&&<div className="space-y-2">
   <p>Estimativa: {brl(quote.estimatedBrl)} · {quote.model}</p><p className="text-xs text-slate-400">{quote.basis}</p>
   {!quote.complete&&<p role="alert" className="text-amber-200">{quote.reason}</p>}
   {quote.previousAttemptMayBeBillable&&<p className="text-amber-200">Houve tentativa anterior que pode ter consumido créditos. Esta aprovação autoriza uma NOVA tentativa, não uma repetição gratuita.</p>}
   <label className="block">Limite desta proposta (R$)<input aria-label="Limite da proposta de organização em reais" value={ceiling} onChange={e=>setCeiling(e.target.value)} inputMode="decimal" className="bg-slate-800 border rounded p-1 ml-2 w-24" /></label>
   <label className="block"><input type="checkbox" checked={confirm} onChange={e=>setConfirm(e.target.checked)}/> Autorizo uma única proposta por IA, sem aplicar ao rascunho automaticamente.</label>
   <button type="button" disabled={busy||!quote.complete||!confirm||!ceiling} onClick={propose} className="border border-violet-500 p-2 rounded">Aprovar custo e pedir UMA proposta IA — sem aplicar</button>
  </div>}
  {preview&&<div className="space-y-2">
   <p className="text-violet-200">Proposta pronta, ainda não aplicada. Confira TODOS os módulos e seus blocos originais.</p>
   <div className="max-h-80 overflow-auto">{preview.structure.modules.map(m=><details key={m.id} className="border-b border-slate-700 p-2"><summary>{m.title} · {m.slides.filter(s=>s.didacticSourceBlocks).length} lições originais</summary>{m.slides.filter(s=>s.didacticSourceBlocks).map(s=><p key={s.id} className="whitespace-pre-wrap p-2 text-xs">{s.sourceExcerpt||'Recurso visual original'} · {s.sourceRefs.join(', ')}</p>)}</details>)}</div>
   <button type="button" disabled={busy} onClick={apply} className="border border-emerald-500 p-2 rounded">Aplicar proposta revisada — manter todos os blocos originais</button>
  </div>}
 </details>;
}
