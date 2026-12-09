import React,{useEffect,useRef,useState} from 'react';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';
import DidacticPreview from '../../../components/editor/DidacticPreview';
const lessonDirections=[['up','Subir suavemente'],['down','Descer suavemente'],['left','Entrar pela esquerda'],['right','Entrar pela direita'],['fade','Apenas aparecer (fade)']];
export default function LessonBlockReview({sessionId,enabled,disabled=false,storyboard,config,onConfirmed}){
 const [review,setReview]=useState(null),[draft,setDraft]=useState([]),[index,setIndex]=useState(0),[dirty,setDirty]=useState(false),[consent,setConsent]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const flight=useRef(false);
 useEffect(()=>{setReview(null);setDraft([]);setConsent(false);setDirty(false);setMessage('');},[storyboard,config,sessionId]);
 if(!enabled)return null;
 const run=async(action,edited=false)=>{
  if(disabled||flight.current)return;flight.current=true;setBusy(true);setMessage('');
  if(action!=='confirm')onConfirmed?.(false);
  try{
   const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/lesson-block-approval',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({action,...(action==='prepare'&&edited?{settings:draft}:{}),...(action!=='prepare'?{confirm:action==='confirm'&&consent,proposalId:review?.id}:{})})});
   const data=await response.json();if(!response.ok)throw Error(data.detail||'Não foi possível preparar as animações.');
   if(action==='prepare'){setReview(data);setDraft(data.settings);setIndex(0);setDirty(false);setConsent(false);}
   else if(action==='confirm')onConfirmed?.(true);
   else {setReview(null);setDraft([]);setConsent(false);}
   setMessage(data.message);
  }catch(e){setMessage(e.message);}finally{flight.current=false;setBusy(false);}
 };
 const change=(key,value)=>{setDraft(old=>old.map((r,i)=>i===index?{...r,[key]:value}:r));setDirty(true);setConsent(false);onConfirmed?.(false);};
 const row=draft[index];
 return <section className="rounded border border-violet-700 p-3 space-y-3 text-sm" data-testid="lesson-block-review">
  <h3 className="font-semibold">Sugestão de animações em pequenos blocos</h3>
  <p>Somente novos cursos Astryx. Sugere direção, duração e intervalo conforme o texto e o tipo de slide, sem IA extra ou mídias. Não altera cursos existentes, perguntas ou interações. Salve as edições e revise primeiro os destaques didáticos, se habilitados.</p>
  <button type="button" disabled={busy||disabled} className="border rounded p-2 disabled:opacity-50" onClick={()=>run('prepare')}>Sugerir animações automaticamente</button>
  {disabled&&<p>Salve as edições pendentes antes de revisar.</p>}
  {review&&<>
   <p>{review.rows.length} slides compatíveis. A prévia usa o texto atual, ainda sem mídias novas. Imagens futuras podem mudar o enquadramento; confira o curso antes de exportar.</p>
   <label>Slide da sugestão<select aria-label="Slide da sugestão de animação" className="block w-full bg-slate-800 rounded p-2" value={index} disabled={busy||disabled} onChange={e=>setIndex(Number(e.target.value))}>{review.rows.map((r,i)=><option key={r.field} value={i}>{r.field}</option>)}</select></label>
   {row&&<>
    <label>Direção sugerida<select aria-label="Direção sugerida dos blocos" className="block w-full bg-slate-800 rounded p-2" disabled={busy||disabled} value={row.direction} onChange={e=>change('direction',e.target.value)}>{lessonDirections.map(([v,label])=><option key={v} value={v}>{label}</option>)}</select></label>
    <label className="block">Duração da entrada: {row.duration.toLocaleString('pt-BR')} s<input className="block w-full" aria-label="Duração sugerida da entrada" type="range" min="0.2" max="3" step="0.05" value={row.duration} disabled={busy||disabled} onChange={e=>change('duration',Number(e.target.value))}/></label>
    <label className="block">Intervalo entre inícios: {row.stagger.toLocaleString('pt-BR')} s<input className="block w-full" aria-label="Intervalo sugerido entre blocos" type="range" min="0" max="1.5" step="0.01" value={row.stagger} disabled={busy||disabled} onChange={e=>change('stagger',Number(e.target.value))}/></label>
   </>}
   {dirty&&<p role="alert">Seus ajustes ainda não estão na prévia. Atualize-a e revise novamente antes de confirmar.</p>}
   <button type="button" className="border rounded p-2" disabled={busy||disabled||!dirty} onClick={()=>run('prepare',true)}>Atualizar prévia com meus ajustes</button>
   {review.rows[index]&&<><p>{review.rows[index].after}</p><DidacticPreview key={review.id+':'+index} row={review.rows[index]}/></>}
   <p>Confira a duração do slide na Mídia/Editor para comportar a sequência. Substitui apenas a entrada externa simples pela sequência aprovada. Não divide alternativas nem controles. Atividades, capturas originais e efeitos personalizados são ignorados. Novas exportações HTML/SCORM e vídeo reutilizam os tempos confirmados; o vídeo é linear e não tem interatividade.</p>
   <label className="flex gap-2"><input aria-label="Aprovar sugestões de animação" type="checkbox" checked={consent} disabled={busy||disabled||dirty} onChange={e=>setConsent(e.target.checked)}/>Revisei todas as sugestões e aprovo esta versão para o novo curso.</label>
   <button type="button" className="border rounded p-2 disabled:opacity-50" disabled={busy||disabled||dirty||!consent} onClick={()=>run('confirm')}>Confirmar animações do novo curso</button>
   <button type="button" className="border rounded p-2" disabled={busy||disabled} onClick={()=>run('cancel')}>Descartar prévia das animações</button>
  </>}
  <p role="status">{message}</p>
 </section>;
}
