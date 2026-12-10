import React,{useState,useEffect} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
const API=getApiUrl();
export default function DidacticSourceReview({sessionId,storyboard,onApproved}){
 const [audit,setAudit]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{let alive=true;onApproved(false);fetch(API+'/api/agent/sessions/'+sessionId+'/didactic-audit',{headers:authHeaders()}).then(async r=>{const data=await r.json();if(!r.ok)throw new Error(data.detail||'Auditoria indisponível.');if(alive){setAudit(data);onApproved(data.approved);}}).catch(e=>{if(alive)setError(e.message);});return()=>{alive=false;};},[sessionId,storyboard,onApproved]);
 function download(blob,name){const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 async function original(source){try{const r=await fetch(API+'/api/agent/sessions/'+sessionId+'/didactic-original/'+source.id,{headers:authHeaders()});if(!r.ok)throw new Error('Original indisponível.');download(await r.blob(),source.filename);}catch(e){setError(e.message);}}
 function exportPlan(){
  const modules=new Map();
  storyboard.slides.forEach(slide=>{const key=slide.sourceModuleId||slide.moduleName;if(!modules.has(key))modules.set(key,{id:key,titulo:slide.moduleName,objetivo:'',licoes:[]});modules.get(key).licoes.push(slide);});
  download(new Blob([JSON.stringify({curso:{titulo:storyboard.title||'Estruturação Didática',modulos:Array.from(modules.values())},origens:audit.sources},null,2)],{type:'application/json'}),'estruturacao-didatica.json');
 }
 async function approve(){setBusy(true);setError('');try{const r=await fetch(API+'/api/agent/sessions/'+sessionId+'/didactic-source-approval',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({confirm:true,revision:audit.revision})});const data=await r.json();if(!r.ok)throw new Error(data.detail||'Não foi possível confirmar.');onApproved(true);setAudit({...audit,approved:true});}catch(e){setError(e.message);}finally{setBusy(false);}}
 return <section className="border border-cyan-700 rounded p-4 space-y-3 text-sm" aria-label="Auditoria da Estruturação Didática">
  <h3 className="font-semibold text-cyan-300">Original preservado · atividades derivadas separadas</h3>
  <p>Confira os blocos de origem e a prévia visual. Não há geração de conteúdo-base por IA. As telas de Quiz, avaliação com imagens e cenário mostram o plano e a fonte; perguntas, feedbacks e mídias serão concluídos após o orçamento em Mídia. Não são transcrições do autor.</p>
  <p>Não aprove se houver erro de OCR, omissão ou vínculo incorreto. Para corrigir o material-base, reenvie o original. Ajustes que mudem a prévia exigem nova confirmação.</p>
  {!!storyboard.duplicates?.length&&<p className="text-amber-200">{storyboard.duplicates.length} repetição(ões) sinalizada(s) e mantida(s); nada foi consolidado automaticamente.</p>}
  {error&&<p role="alert" className="text-red-300">{error}</p>}
  {!audit&&<p role="status">Carregando auditoria…</p>}
  {audit&&<>
   {(audit.blocking||[]).map((w,i)=><p key={i} role="alert" className="text-amber-300">{w}</p>)}
   {audit.sources.map(source=><details key={source.id} className="border border-slate-600 rounded p-2">
    <summary>{source.filename} · {source.blocks.length} blocos · {source.images.length} imagens</summary>
    <button type="button" className="underline my-2" onClick={()=>original(source)}>Baixar original: {source.filename}</button>
    {source.warnings.map((w,i)=><p className="text-amber-200" key={i}>{w}</p>)}
    <div className="max-h-80 overflow-auto">{source.blocks.map(b=><article key={b.id} className="p-2 border-t border-slate-700">
     <p className="text-xs text-cyan-300">{b.id} · bloco {b.origin.position}{b.origin.page?' · página '+b.origin.page:''}{b.origin.slide?' · slide '+b.origin.slide:''} · {b.kind}</p>
     <p className="whitespace-pre-wrap">{b.text}</p>
     {b.asset&&<p>Recurso original: {b.asset}. Confira sua posição na prévia visual.</p>}
    </article>)}</div>
   </details>)}
   <button type="button" onClick={exportPlan} className="underline mr-4">Baixar estrutura e rastreabilidade JSON</button>
   <button type="button" onClick={approve} disabled={busy||audit.approved||!!audit.blocking?.length} className="border border-cyan-500 rounded px-3 py-2 disabled:opacity-50">{audit.approved?'Prévia e origens confirmadas':'Confirmar prévia, origens e plano de atividades — sem gerar'}</button>
  </>}
 </section>;
}
