import React,{useEffect,useRef,useState} from 'react';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';

export default function PracticePauseReview({sessionId,enabled,disabled,storyboard,onConfirmed,onExcluded}){
 const [review,setReview]=useState(null),[draft,setDraft]=useState('[]'),[consent,setConsent]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[index,setIndex]=useState(0),[editIndex,setEditIndex]=useState(0);
 const flight=useRef(false),confirmed=useRef(onConfirmed);confirmed.current=onConfirmed;
 useEffect(()=>{setReview(null);setConsent(false);setEditIndex(0);confirmed.current?.(false);setDraft(JSON.stringify((storyboard?.slides||[]).flatMap((s,index)=>s.practicePause?[{index,spec:s.practicePause}]:[]).slice(0,20),null,2));},[sessionId,enabled,storyboard]);
 if(!enabled)return null;
 let edits=[];try{const value=JSON.parse(draft);if(Array.isArray(value))edits=value;}catch(_){}
 const editing=edits[editIndex],locked=busy||disabled;
 function changed(rows){setDraft(JSON.stringify(rows,null,2));setReview(null);setConsent(false);onConfirmed?.(false);}
 function changeSpec(key,value){changed(edits.map((r,i)=>i===editIndex?{...r,spec:{...r.spec,[key]:value}}:r));}
 async function run(action){if(disabled||flight.current)return;flight.current=true;setBusy(true);setMessage('');if(action!=='confirm')onConfirmed?.(false);
  try{const rows=action==='prepare'?JSON.parse(draft):undefined;
   const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/practice-pause-approval',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({action,rows,proposalId:review?.id,confirm:action==='confirm'&&consent,...(action==='exclude'?{confirmExclude:true}:{})})});
   const data=await response.json();if(!response.ok)throw Error(data.detail||'Não foi possível revisar as pausas.');
   if(action==='exclude'){
    if(data.excluded!==true||data.config?.practicePauses!==false||data.generated!==false||data.aiCalls!==0||data.preservedSlides!==storyboard?.slides?.length)throw Error('Não foi possível confirmar a retirada protegida; recarregue para conferir.');
    onExcluded?.(data.config);setReview(null);setConsent(false);setMessage(data.message);return;
   }
   if(action==='prepare'){setReview(data);setConsent(false);setIndex(0);}else if(action==='confirm')onConfirmed?.(true);else{setReview(null);setConsent(false);}setMessage(data.message);
  }catch(e){setMessage(e.message);}finally{flight.current=false;setBusy(false);}
 }
 return <section className="rounded border border-teal-700 p-3 space-y-3 text-sm" data-testid="practice-pause-review">
  <h3 className="font-semibold">Pausas para praticar · revisão obrigatória</h3>
  <p>Até 20 atividades curtas após conceitos escolhidos, em telas adicionais. Não substituem quizzes, avaliações com imagens ou cenários. Sem nota formal, cronômetro ou avanço automático. O resumo final mostra acertos na primeira tentativa, resultado atual e cobertura por assunto, não domínio comprovado.</p>
  <p>As sugestões de texto vêm da geração habitual do Storyboard com IA. Esta revisão, as tentativas e o resumo não chamam IA nem geram mídias. Edite ou exclua propostas abaixo. Revise o gabarito e o feedback; só serão incluídas as pausas que você confirmar.</p>
  <button type="button" className="border rounded p-2" disabled={locked||!onExcluded} onClick={()=>run('exclude')}>Não incluir Pausas nesta geração — preservar slides</button>
  <p>Retira somente as telas adicionais e o resumo de Pausas desta produção. Mantém os slides, as interações da HQ, as propostas salvas e o rascunho completo. Não regenera a estrutura nem inicia mídia.</p>
  <label className="block">Pausa para editar<select aria-label="Pausa para editar" className="block w-full bg-slate-800 p-2" value={editIndex} disabled={locked} onChange={e=>setEditIndex(Number(e.target.value))}>{edits.map((r,i)=><option key={i} value={i}>Após slide {r.index+1} · {storyboard?.slides?.[r.index]?.title||'Conceito'}</option>)}</select></label>
  <button type="button" className="border rounded p-2" disabled={locked||edits.length>=20} onClick={()=>{const next=(storyboard?.slides||[]).findIndex((s,i)=>s.type==='content'&&!edits.some(r=>r.index===i));if(next<0){setMessage('Não há outro slide conceitual disponível.');return;}changed([...edits,{index:next,spec:{kind:'choice',prompt:'',options:['',''],correct:0,feedback:''}}]);setEditIndex(edits.length);}}>Adicionar pausa manual</button>
  {editing&&<div className="space-y-2 border rounded p-3">
   <label className="block">Após qual slide?<select aria-label="Slide do conceito da pausa" className="block w-full bg-slate-800 p-2" value={editing.index} disabled={locked} onChange={e=>changed(edits.map((r,i)=>i===editIndex?{...r,index:Number(e.target.value)}:r))}>{(storyboard?.slides||[]).map((s,i)=>s.type==='content'||s.practicePause?<option key={i} value={i}>Slide {i+1} · {s.title}</option>:null)}</select></label>
   <label className="block">Tipo<select aria-label="Tipo da pausa" className="block w-full bg-slate-800 p-2" value={editing.spec.kind} disabled={locked} onChange={e=>{const kind=e.target.value,options=kind==='true_false'?['Verdadeiro','Falso']:editing.spec.options;changed(edits.map((r,i)=>i===editIndex?{...r,spec:{...r.spec,kind,options,correct:kind==='order'?options.map((_,i)=>i):0}}:r));}}><option value="choice">Escolha uma resposta</option><option value="true_false">Verdadeiro ou falso</option><option value="order">Organizar uma sequência</option></select></label>
   <label className="block">Pequeno desafio<textarea aria-label="Enunciado da pausa" className="block w-full bg-slate-800 p-2" maxLength={600} value={editing.spec.prompt} disabled={locked} onChange={e=>changeSpec('prompt',e.target.value)}/></label>
   {editing.spec.options?.map((option,i)=><label className="block" key={i}>Opção {i+1}<input aria-label={'Opção '+(i+1)+' da pausa'} className="block w-full bg-slate-800 p-2" maxLength={250} value={option} disabled={locked} onChange={e=>changeSpec('options',editing.spec.options.map((o,j)=>i===j?e.target.value:o))}/></label>)}
   {editing.spec.kind==='order'?<div><p>Ordem correta (cada opção uma única vez)</p>{editing.spec.options?.map((_,position)=><label className="block" key={position}>Passo {position+1}<select aria-label={'Passo '+(position+1)+' da ordem correta'} className="block w-full bg-slate-800 p-2" disabled={locked} value={editing.spec.correct?.[position]} onChange={e=>changeSpec('correct',editing.spec.correct.map((value,i)=>i===position?Number(e.target.value):value))}>{editing.spec.options.map((o,i)=><option key={i} value={i}>Opção {i+1} · {o}</option>)}</select></label>)}</div>:<label className="block">Resposta correta<select aria-label="Resposta correta da pausa" className="block w-full bg-slate-800 p-2" value={editing.spec.correct} disabled={locked} onChange={e=>changeSpec('correct',Number(e.target.value))}>{editing.spec.options?.map((o,i)=><option key={i} value={i}>Opção {i+1} · {o}</option>)}</select></label>}
   <label className="block">Explicação após responder<textarea aria-label="Feedback da pausa" className="block w-full bg-slate-800 p-2" maxLength={1200} value={editing.spec.feedback} disabled={locked} onChange={e=>changeSpec('feedback',e.target.value)}/></label>
   <button type="button" className="border rounded p-2" disabled={locked} onClick={()=>{changed(edits.filter((_,i)=>i!==editIndex));setEditIndex(0);}}>Remover esta pausa</button>
  </div>}
  <details><summary>Edição avançada de todas as propostas (JSON)</summary><textarea aria-label="Propostas das Pausas para praticar" className="block w-full min-h-40 bg-slate-900 border rounded p-2 font-mono" value={draft} maxLength={100000} disabled={locked} onChange={e=>{setDraft(e.target.value);setReview(null);setConsent(false);onConfirmed?.(false);}}/></details>
  <button type="button" className="border rounded p-2" disabled={busy||disabled} onClick={()=>run('prepare')}>Preparar prévia das pausas</button>
  {review&&<><label>Pausa da prévia<select aria-label="Pausa da prévia" className="block w-full bg-slate-800 p-2" value={index} onChange={e=>setIndex(Number(e.target.value))}>{review.rows.map((r,i)=><option key={r.index} value={i}>Após slide {r.index+1} · {r.topic} · {r.spec.kind}</option>)}</select></label>
   <iframe title="Prévia da Pausa para praticar" sandbox="allow-scripts" className="w-full h-96 border rounded" srcDoc={review.previews[index]}/>
   <p>Assuntos: {[...new Set(review.rows.map(r=>r.topic))].join(' · ')}. Resumo: acertos iniciais ÷ pausas respondidas; itens não respondidos aparecem como pendentes. Novas tentativas não apagam o resultado inicial. HTML/SCORM guardam respostas localmente; SCORM tenta também a retomada no LMS sem alterar notas oficiais. Vídeo não coleta respostas nem calcula desempenho.</p>
   <label className="flex gap-2"><input type="checkbox" aria-label="Aprovar Pausas para praticar" checked={consent} disabled={busy||disabled} onChange={e=>setConsent(e.target.checked)}/>Revisei todas as pausas, gabaritos, feedback e assuntos; aprovo incluir esta versão no novo curso.</label>
   <button type="button" className="border rounded p-2" disabled={busy||disabled||!consent} onClick={()=>run('confirm')}>Confirmar Pausas para praticar</button>
   <button type="button" className="border rounded p-2" disabled={busy||disabled} onClick={()=>run('cancel')}>Descartar prévia das pausas</button>
  </>}
  <p role="status">{message}</p>
 </section>;
}
