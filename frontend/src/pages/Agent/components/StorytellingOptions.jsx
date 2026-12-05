import React,{useRef,useState} from 'react';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';
export default function StorytellingOptions({config,setConfig,sessionId,onReuseInFilm}){
 const [candidate,setCandidate]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 const flight=useRef(false),base=useRef('');
 async function suggest(){
  if(flight.current||!sessionId)return;
  flight.current=true;setBusy(true);setNotice('');base.current=config.storytellingContext||'';
  try{
   const response=await fetch(getApiUrl()+`/api/agent/sessions/${encodeURIComponent(sessionId)}/suggest-storytelling-context`,{
    method:'POST',headers:authHeaders({'Content-Type':'application/json'}),
    body:JSON.stringify({requestId:crypto.randomUUID(),title:String(config.title||'').slice(0,300),audience:String(config.audience||'').slice(0,500),goal:String(config.objectives||config.description||'').slice(0,1500),currentContext:base.current})});
   const data=await response.json();
   if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Não foi possível sugerir o contexto. Nada foi substituído.');
   if(data.status!=='done')throw new Error('Solicitação em andamento. Não foi iniciada outra chamada; o contexto atual foi mantido.');
   setCandidate(data.context);setNotice([data.partialSource?'Sugestão baseada no início e fim do material extenso. Confira os assuntos intermediários antes de usar.':'Sugestão pronta para revisão. Seu contexto atual ainda não foi substituído.',data.needsShortening?'A IA ultrapassou o limite do campo. O texto completo foi preservado; encurte a proposta antes de usar, sem nova chamada paga.':''].filter(Boolean).join(' '));
  }catch(e){setNotice(e.message||'Não foi possível confirmar a sugestão. Não há repetição automática.');}
  finally{flight.current=false;setBusy(false);}
 }
 function apply(){
  if(!candidate.trim()||candidate.length>1500)return;
  if((config.storytellingContext||'')!==base.current&&!window.confirm('O contexto foi editado enquanto a sugestão era preparada. Substituir pelo texto revisado?'))return;
  setConfig(p=>({...p,storytellingContext:candidate}));setCandidate('');setNotice('Contexto preenchido e editável. Será salvo com a configuração ao gerar a Estrutura. Etapas já salvas não foram reescritas.');
 }
 return <fieldset className="space-y-2 rounded-lg border border-slate-700 p-3" data-testid="storytelling-options">
  <legend className="px-1 text-sm font-medium">Abordagem do storyboard</legend>
  <label className="flex gap-2 text-sm"><input type="radio" name="narrative-mode" value="standard" checked={config.narrativeMode!=='storytelling'} onChange={()=>setConfig(p=>({...p,narrativeMode:'standard'}))}/>Abordagem atual — direta ao conteúdo</label>
  <label className="flex gap-2 text-sm"><input type="radio" name="narrative-mode" value="storytelling" checked={config.narrativeMode==='storytelling'} onChange={()=>setConfig(p=>({...p,narrativeMode:'storytelling'}))}/>Storytelling — aprender por uma história</label>
  {config.narrativeMode==='storytelling'&&<>
   <p className="text-xs text-slate-400">Situação ilustrativa → desafio → conceitos e fundamentos → aplicação → desfecho. Mantém os recursos habilitados: Quiz tradicional, avaliações com imagens e cenários. Não muda o estilo visual.</p>
   <label className="block text-xs">Contexto da história (opcional)
    <textarea maxLength={1500} rows={3} className="mt-1 w-full rounded bg-slate-800 p-2 text-sm" value={config.storytellingContext||''} placeholder="Ex.: família organizando as contas; equipe lidando com um prazo apertado…" onChange={e=>{const value=e.target.value;setConfig(p=>({...p,storytellingContext:value}));}}/>
   </label>
   <div className="flex gap-2 flex-wrap">
    <button type="button" className="rounded border border-emerald-700 px-3 py-2 text-sm disabled:opacity-50" disabled={busy||!sessionId} onClick={suggest}> {busy?'Preparando sugestão…':'Sugerir contexto com IA'}</button>
    {onReuseInFilm&&<button type="button" className="rounded border border-cyan-700 px-3 py-2 text-sm disabled:opacity-50" disabled={busy||!(config.storytellingContext||'').trim()} onClick={onReuseInFilm}>Usar contexto no Filme educativo</button>}
   </div>
   <p className="text-xs text-amber-200">Sugerir usa créditos de texto da IA configurada, em uma única tentativa. Não gera mídias nem altera slides. Você revisa antes de usar. O filme exige seu próprio storyboard e orçamento aprovados.</p>
   {notice&&<p role="status" className="text-xs text-cyan-200">{notice}</p>}
   {candidate&&<div className="rounded border border-cyan-800 p-3 space-y-2">
    <label className="block text-xs">Sugestão de contexto — revise e edite<textarea aria-label="Sugestão de contexto" maxLength={6000} rows={5} className="mt-1 w-full rounded bg-slate-800 p-2 text-sm" value={candidate} onChange={e=>setCandidate(e.target.value)}/></label>
    <p className="text-xs text-cyan-200">{candidate.length} caracteres · limite para usar: 1.500. {candidate.length>1500?'Encurte o texto para habilitar o uso.':''}</p>
    <button type="button" disabled={!candidate.trim()||candidate.length>1500||busy} onClick={apply} className="rounded bg-emerald-800 px-3 py-2 text-sm disabled:opacity-50">Usar sugestão revisada</button>
    <button type="button" onClick={()=>setCandidate('')} className="ml-2 text-xs underline">Descartar sugestão</button>
   </div>}
   <p className="text-xs text-slate-400">Revise e edite a Estrutura e o Storyboard antes de aprovar. A geração de texto usa a IA já configurada; mídias e seus créditos continuam na etapa Mídia. Esta escolha não altera cursos salvos.</p>
  </>}
 </fieldset>;
}
