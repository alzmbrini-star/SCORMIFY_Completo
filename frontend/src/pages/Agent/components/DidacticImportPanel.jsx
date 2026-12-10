import React,{useState,useRef,useEffect} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
const API=getApiUrl();
export default function DidacticImportPanel({ensureSession,onReady}){
 const [files,setFiles]=useState([]),[busy,setBusy]=useState(false),[error,setError]=useState(''),[title,setTitle]=useState('');
 const [resources,setResources]=useState({quiz:true,interactive_assessment:true,scenario:true});
 const [count,setCount]=useState(3);
 const [moduleEnds,setModuleEnds]=useState('');
 const [progress,setProgress]=useState(''),[canResume,setCanResume]=useState(false),poll=useRef(null);
 useEffect(()=>()=>poll.current?.abort(),[]);
 const select=list=>{setError('');setFiles(Array.from(list||[]));};
 async function watch(sid){
  poll.current?.abort();const controller=new AbortController();poll.current=controller;
  while(!controller.signal.aborted){
   const response=await fetch(API+'/api/agent/sessions/'+sid+'/didactic-import-status',{headers:authHeaders(),signal:controller.signal});
   const data=await response.json();if(!response.ok)throw new Error(data.detail||'Consulta indisponível. A importação salva pode continuar em andamento.');
   setProgress(data.message||'Extraindo os originais salvos…');
   if(data.status==='completed'){onReady(data);return;}
   if(data.status==='failed'||data.status==='interrupted'){setCanResume(data.canResume);throw new Error(data.message||'Confira o processamento salvo antes de reenviar.');}
   if(data.status==='not_started')throw new Error('Não há importação salva neste rascunho.');
   await new Promise(resolve=>setTimeout(resolve,1500));
  }
 }
 async function saved(resume=false){
  setBusy(true);setError('');
  try{
   const sid=await ensureSession();if(!sid)throw new Error('Rascunho indisponível.');
   const r=await fetch(API+'/api/agent/sessions/'+sid+'/didactic-import-status',{headers:authHeaders()});const state=await r.json();if(!r.ok)throw new Error(state.detail||'Consulta indisponível.');
   if(resume&&state.canResume){const restart=await fetch(API+'/api/agent/sessions/'+sid+'/didactic-import-resume',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({confirm:true})});const data=await restart.json();if(!restart.ok)throw new Error(data.detail||'Não foi possível retomar.');setCanResume(false);}
   await watch(sid);
  }catch(e){if(e.name!=='AbortError')setError(e.message);}finally{setBusy(false);}
 }
 async function prepare(){
  setBusy(true);setError('');
  try{
   if(!files.length||files.length>4)throw new Error('Selecione de um a quatro arquivos.');
   const sid=await ensureSession();if(!sid)throw new Error('Não foi possível abrir o rascunho.');
   const form=new FormData();files.forEach(f=>form.append('files',f));
   if(moduleEnds.trim()&&!/^\d+(\s*,\s*\d+)*$/.test(moduleEnds.trim()))throw new Error('Informe os últimos slides de cada módulo separados por vírgula, como 3,6,8,10.');
   form.append('settings',JSON.stringify({title,contentMode:'didactic_structuring',assessmentQuestionCount:count,enabledResources:resources,didacticModuleEnds:moduleEnds.trim()?moduleEnds.split(',').map(Number):[]}));
   const response=await fetch(API+'/api/agent/sessions/'+sid+'/didactic-import',{method:'POST',headers:authHeaders(),body:form});
   const data=await response.json();if(!response.ok)throw new Error(data.detail||'Falha ao preservar o material.');
   if(data.status==='processing')await watch(sid);else onReady(data);
  }catch(e){setError(e.message);}finally{setBusy(false);}
 }
 return <details className="rounded-xl border border-cyan-700 bg-cyan-950/20 p-4" data-testid="didactic-import">
  <summary className="cursor-pointer font-semibold text-cyan-300">Estruturação Didática — organizar o material do cliente</summary>
  <div className="space-y-3 mt-3 text-sm">
   <p>Organize o conteúdo existente em módulos e lições, sem reescrever ou completar conceitos. Textos, imagens e tabelas mantêm referência ao original. Criação com IA e importações atuais continuam disponíveis abaixo.</p>
   <p>Estrutura e storyboard iniciais são locais, sem IA ou créditos. Quizzes, avaliações com imagens e cenários são propostas derivadas: sua conclusão usa IA somente após revisão e aprovação do orçamento em reais na etapa Mídia.</p>
   <label className="block">Título organizacional (opcional)<input aria-label="Título da Estruturação Didática" value={title} onChange={e=>setTitle(e.target.value)} maxLength={160} className="block w-full p-2 bg-slate-800 border border-slate-600 rounded" /></label>
   <div onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();select(e.dataTransfer.files);}} className="border border-dashed border-cyan-700 p-4 rounded">
    <label>Arraste ou selecione DOCX, PPTX e PDF<input aria-label="Arquivos para Estruturação Didática" type="file" multiple accept=".docx,.pptx,.pdf" onChange={e=>select(e.target.files)} disabled={busy} className="block mt-2 max-w-full" /></label>
    <p className="text-xs mt-2">Até quatro arquivos, 10 MB por arquivo e 25 MB no total. Gráficos/SmartArt não renderizáveis exigem revisão e versão PDF; nunca são descartados para continuar.</p>
    <ul>{files.map((f,i)=><li key={i}>{f.name}</li>)}</ul>
   </div>
   <fieldset className="flex flex-wrap gap-4"><legend>Atividades propostas por módulo</legend>{[['quiz','Quiz sem imagens'],['interactive_assessment','Avaliação com imagens'],['scenario','Cenário de decisão']].map(([key,label])=><label key={key}><input type="checkbox" checked={resources[key]} onChange={e=>setResources({...resources,[key]:e.target.checked})} /> {label}</label>)}</fieldset>
   <label>Questões por avaliação <input aria-label="Questões por avaliação didática" type="number" min="1" max="10" value={count} onChange={e=>setCount(Math.max(1,Math.min(10,Number(e.target.value)||1)))} className="bg-slate-800 border w-16 p-1 rounded" /></label>
   <label className="block">Últimos slides dos módulos PPTX (opcional)<input aria-label="Limites de módulos PPTX" value={moduleEnds} onChange={e=>setModuleEnds(e.target.value)} placeholder="Ex.: 3,6,8,10" className="block bg-slate-800 border p-2 rounded" /></label>
   <p className="text-xs text-slate-400">No PPTX, cada slide de origem permanece uma lição, com seus objetos juntos. Sem limites informados, a organização local propõe até três slides por módulo. Limites valem para cada PPTX enviado; revise antes de preparar o storyboard. Não usa IA.</p>
   {error&&<p role="alert" className="text-red-300">{error}</p>}
   {progress&&<p role="status">{progress}</p>}
   <button type="button" disabled={busy||!files.length} onClick={prepare} className="border border-cyan-500 px-3 py-2 rounded disabled:opacity-50">{busy?'Preservando e organizando os arquivos…':'Preparar estrutura — sem IA ou geração de mídias por IA'}</button>
   <button type="button" disabled={busy} onClick={()=>saved(false)} className="underline block">Acompanhar importação já enviada — sem reenviar</button>
   {canResume&&<button type="button" disabled={busy} onClick={()=>saved(true)} className="border border-amber-500 p-2 rounded">Retomar originais preservados — sem reenviar ou chamar IA</button>}
  </div>
 </details>;
}
