import React,{useEffect,useRef,useState} from 'react';
import {Button} from '../ui/button';
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription} from '../ui/dialog';
import {authHeaders} from '../../contexts/AuthContext';
import {getApiUrl} from '../../utils/apiUrl';
import DidacticPreview from './DidacticPreview';

export const lessonDirections=[['up','Subir suavemente'],['down','Descer suavemente'],['left','Entrar pela esquerda'],['right','Entrar pela direita'],['fade','Apenas aparecer (fade)']];
export default function LessonBlockMotionControls({slide,projectId,onBeforePreview,onApplied}) {
 const saved=(slide?.elements||[]).find(e=>e.lessonBlockMotion?.version===1)?.lessonBlockMotion||{};
 const stored=saved.direction||'up',storedDuration=saved.duration??.85,storedStagger=saved.stagger??.22;
 const [duration,setDuration]=useState(storedDuration),[stagger,setStagger]=useState(storedStagger);
 const [direction,setDirection]=useState(stored),[preview,setPreview]=useState(null),[scope,setScope]=useState('selected'),[index,setIndex]=useState(0),[busy,setBusy]=useState(false),[status,setStatus]=useState(''),[error,setError]=useState('');
 const flight=useRef(false);
 useEffect(()=>{setDirection(stored);setDuration(storedDuration);setStagger(storedStagger);setPreview(null);setStatus('');setError('');},[slide?.id,stored,storedDuration,storedStagger]);
 const eligible=(slide?.elements||[]).some(e=>e.astryxDesign||e.lessonBlockMotion?.version===1||e.type==='html'||(e.type==='text'&&String(e.content||'').split('\n').filter(s=>s.trim()).length>=2));
 const protectedSlide=(slide?.elements||[]).some(e=>['quiz','scenario','game','simulator','video'].includes(e.type)||e.assessmentConfig||e.agentAssessment||e.quizConfig||e.scenarioData||e.gameConfig||e.videoQuizConfig);
 const request=async body=>{
   const response=await fetch(`${getApiUrl()}/api/projects/${projectId}/editor-chat`,{method:'POST',credentials:'include',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify(body)});
   const data=await response.json();if(!response.ok)throw Error(data.detail||'Não foi possível preparar o movimento.');return data;
 };
 const prepare=async target=>{
   if(flight.current)return;flight.current=true;setBusy(true);setError('');setStatus('');
   try{
     await onBeforePreview();
     const data=await request({message:target==='all'?'Prepare animações em pequenos blocos em todo o curso, sem IA':'Prepare animações em pequenos blocos no slide atual, sem IA',currentSlideId:slide.id,lessonBlockDirection:direction,lessonBlockDuration:duration,lessonBlockStagger:stagger});
     setScope(target);setIndex(0);setPreview(data.textPreview||null);if(!data.textPreview)setStatus(data.reply);
   }catch(e){setError(e.message);}finally{flight.current=false;setBusy(false);}
 };
 const finish=async action=>{
   if(flight.current||!preview)return;flight.current=true;setBusy(true);setError('');
   try{
     const data=await request({message:action==='confirm'?'Confirmar direção dos pequenos blocos':'Cancelar direção dos pequenos blocos',didacticAction:action,previewId:preview.id,confirm:action==='confirm'});
     setPreview(null);setStatus(action==='confirm'?'Direção e tempos aplicados. Reexporte HTML/SCORM para distribuir esta versão.':'Prévia cancelada; nenhuma direção ou tempo foi alterado.');
     if(data.refreshRequired)await onApplied?.();
   }catch(e){setError(e.message);}finally{flight.current=false;setBusy(false);}
 };
 if(!projectId)return null;
 const disabled=busy||!onBeforePreview||!onApplied;
 return <section className="panel-section min-w-0 space-y-2" data-testid="lesson-block-motion-controls">
  <h4 className="text-sm font-medium">Animações em pequenos blocos</h4>
  <label className="block text-xs">Direção da entrada
   <select aria-label="Direção dos pequenos blocos" className="w-full min-w-0 max-w-full rounded border bg-background p-2 mt-1" value={direction} disabled={busy} onChange={e=>{setDirection(e.target.value);setStatus('');setError('');}}>
    {lessonDirections.map(([value,label])=><option key={value} value={value}>{label}</option>)}
   </select>
  </label>
  <label className="block text-xs">Duração da entrada: <output>{duration.toLocaleString('pt-BR')} s</output>
   <input type="range" aria-label="Duração da entrada dos pequenos blocos" min="0.2" max="3" step="0.05" value={duration} disabled={busy} className="block w-full" onChange={e=>{setDuration(Number(e.target.value));setStatus('');}}/>
  </label>
  <label className="block text-xs">Intervalo entre blocos: <output>{stagger.toLocaleString('pt-BR')} s</output>
   <input type="range" aria-label="Intervalo entre pequenos blocos" min="0" max="1.5" step="0.01" value={stagger} disabled={busy} className="block w-full" onChange={e=>{setStagger(Number(e.target.value));setStatus('');}}/>
  </label>
  <p className="text-xs text-muted-foreground">Entrada: 0,2–3 s por bloco e imagem. Intervalo: 0–1,5 s entre inícios; entradas podem se sobrepor. Não muda a duração do slide. Se a sequência for longa, aumente a duração do slide para vê-la inteira.</p>
  <p className="text-xs text-muted-foreground">Lições Astryx, HTML editável sem controles/scripts e textos nativos com quebras de linha. Não reconstrói layouts nem separa letras de imagens. Prepara uma prévia sem IA ou créditos; salva suas edições atuais primeiro. Direção e tempos só mudam após confirmar. TODOS usa estas configurações apenas nos elementos compatíveis.</p>
  {protectedSlide&&<p className="text-xs text-muted-foreground">Este slide tem uma atividade protegida. A opção TODOS alcança somente as lições compatíveis do curso.</p>}
  <Button type="button" variant="outline" className="w-full min-w-0 h-auto whitespace-normal" disabled={disabled||!eligible||protectedSlide} onClick={()=>prepare('selected')}>Prévia somente neste slide</Button>
  <Button type="button" variant="outline" className="w-full min-w-0 h-auto whitespace-normal" disabled={disabled} onClick={()=>prepare('all')}>Prévia em TODOS os slides de conteúdo</Button>
  {status&&<p role="status" className="text-xs">{status}</p>}
  {error&&<p role="alert" className="text-xs text-red-400">{error}</p>}
  <Dialog open={Boolean(preview)} onOpenChange={open=>{if(!open&&!busy)finish('cancel');}}>
   <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto">
    <DialogHeader><DialogTitle>Prévia da direção dos pequenos blocos</DialogTitle><DialogDescription>{scope==='all'?'TODOS os slides de conteúdo compatíveis':'Somente o slide selecionado'} · {lessonDirections.find(([key])=>key===direction)?.[1]} · entrada {duration.toLocaleString('pt-BR')} s · intervalo {stagger.toLocaleString('pt-BR')} s. Nada foi aplicado ainda.</DialogDescription></DialogHeader>
    {preview&&<>
     <ul className="text-sm">{preview.rows.map((row,i)=><li key={i}>{row.field} · {row.after}</li>)}</ul>
     <label className="text-sm">Slide da prévia<select aria-label="Slide da prévia de movimento" className="block w-full rounded border bg-background p-2" value={index} disabled={busy} onChange={e=>setIndex(Number(e.target.value))}>{preview.rows.map((row,i)=><option key={i} value={i}>{row.field}</option>)}</select></label>
     {preview.rows[index]&&<DidacticPreview key={preview.id+':'+index} row={preview.rows[index]}/>}
     {preview.warnings.map((warning,i)=><p key={i} className="text-xs text-muted-foreground">{warning}</p>)}
     <div className="flex gap-2 flex-wrap"><Button type="button" disabled={busy} onClick={()=>finish('confirm')}>{scope==='all'?'Confirmar em TODOS os slides compatíveis':'Confirmar somente neste slide'}</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>finish('cancel')}>Cancelar prévia</Button></div>
     {error&&<p role="alert" className="text-sm text-red-400">{error}</p>}
    </>}
   </DialogContent>
  </Dialog>
 </section>;
}
