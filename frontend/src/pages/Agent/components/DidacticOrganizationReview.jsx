import React,{useState,useEffect} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
import DidacticOrganizationAIReview from './DidacticOrganizationAIReview';
export default function DidacticOrganizationReview({sessionId,structure,onSaved}){
 const [modules,setModules]=useState([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{setModules(structure.modules.map(m=>({id:m.id,title:m.title})));},[structure,sessionId]);
 async function save(){
  setBusy(true);setError('');
  try{
   // Server computes the current structural revision; no browser hashing of original files.
   const check=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/didactic-structure-revision',{headers:authHeaders()});
   const state=await check.json();if(!check.ok)throw new Error(state.detail||'Estrutura indisponível.');
   if(JSON.stringify(state.structure)!==JSON.stringify(structure))throw new Error('A estrutura mudou. Reabra o rascunho antes de salvar.');
   const r=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/didactic-organize',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({revision:state.revision,modules})});
   const data=await r.json();if(!r.ok)throw new Error(data.detail||'Não foi possível salvar a organização.');
   onSaved(data.structure);
  }catch(e){setError(e.message);}finally{setBusy(false);}
 }
 return <section className="border border-cyan-700 rounded p-3 text-sm space-y-3" aria-label="Organização dos módulos">
  <h3 className="font-semibold text-cyan-300">Estruturação Didática · prévia sem IA</h3>
  <p>Organização inicial pela hierarquia e proximidade do texto. Renomeie ou reordene os módulos abaixo; nenhum bloco, imagem ou tabela será removido. Depois prepare o Storyboard para conferir a apresentação e a auditoria.</p>
  <DidacticOrganizationAIReview sessionId={sessionId} onSaved={onSaved}/>
  {!!structure.duplicates?.length&&<p className="text-amber-200">{structure.duplicates.length} possível(is) repetição(ões) identificada(s) e mantida(s). Não há consolidação automática.</p>}
  {(structure.blocking||[]).map((w,i)=><p role="alert" key={i} className="text-amber-300">{w}</p>)}
  <div className="max-h-72 overflow-auto space-y-2">{modules.map((m,i)=><div key={m.id} className="flex gap-2">
   <input aria-label={'Título do módulo '+(i+1)} value={m.title} maxLength={600} onChange={e=>setModules(modules.map((x,j)=>j===i?{...x,title:e.target.value}:x))} className="min-w-0 flex-1 bg-slate-800 border border-slate-600 rounded p-2" />
   <button type="button" aria-label={'Subir módulo '+(i+1)} disabled={!i} onClick={()=>{const next=[...modules];[next[i-1],next[i]]=[next[i],next[i-1]];setModules(next);}} className="border rounded px-2 disabled:opacity-30">↑</button>
   <button type="button" aria-label={'Descer módulo '+(i+1)} disabled={i===modules.length-1} onClick={()=>{const next=[...modules];[next[i],next[i+1]]=[next[i+1],next[i]];setModules(next);}} className="border rounded px-2 disabled:opacity-30">↓</button>
  </div>)}</div>
  {error&&<p role="alert" className="text-red-300">{error}</p>}
  <button type="button" onClick={save} disabled={busy} className="border border-cyan-500 px-3 py-2 rounded">{busy?'Salvando…':'Salvar títulos e ordem — sem alterar conteúdo'}</button>
 </section>;
}
