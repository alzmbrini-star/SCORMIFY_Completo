import React,{useEffect,useRef,useState} from 'react';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';

export default function ComicReview({enabled,sessionId,storyboard,disabled,onSaved}){
 const [saved,setSaved]=useState(null),[lessons,setLessons]=useState({}),[previews,setPreviews]=useState(null),[active,setActive]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 const flight=useRef(false);
 const url=getApiUrl()+`/api/agent/sessions/${encodeURIComponent(sessionId)}/comic-review`;
 useEffect(()=>{
  if(!enabled||!sessionId)return;
  let cancelled=false;setSaved(null);setPreviews(null);
  fetch(url,{headers:authHeaders()}).then(async r=>{const d=await r.json();if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:'Não foi possível conferir os quadros.');return d;})
   .then(d=>{if(cancelled)return;setSaved(d);setLessons(d.lessons);setActive(Object.keys(d.lessons)[0]||'');setNotice(d.confirmed?'Prévia confirmada. Confira e aprove o orçamento na etapa Mídia antes de gerar.':'Revise os quadros e prepare a prévia, sem IA.');})
   .catch(e=>{if(!cancelled)setNotice(e.message);});
  return()=>{cancelled=true;};
 },[enabled,sessionId,storyboard,url]);
 if(!enabled)return null;
 function edit(value){setLessons(previous=>({...previous,[active]:value}));setPreviews(null);setNotice('Edição local: prepare novamente a prévia e confirme antes de usar.');}
 async function request(confirm=false){
  if(flight.current||!saved)return;flight.current=true;setBusy(true);
  try{
   const response=await fetch(url,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({revision:saved.revision,lessons,confirm,previewId:previews?.previewId})});
   const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Revisão inválida; confira os campos.');
   if(confirm){setPreviews(null);setSaved(null);onSaved?.(data.storyboard);setNotice('Quadros confirmados, sem gerar mídias. Confira o orçamento na etapa Mídia.');}
   else{setPreviews(data);setNotice('Prévia sem imagens geradas. Teste a decisão e confira todos os slides antes de confirmar.');}
  }catch(e){setNotice(e.message);}finally{flight.current=false;setBusy(false);}
 }
 const lesson=lessons[active];
 const input=(label,value,change,max=600)=><label key={label} className="block text-sm">{label}<textarea aria-label={label} maxLength={max} rows={2} className="mt-1 block w-full rounded bg-slate-800 p-2" value={value} onChange={e=>change(e.target.value)}/></label>;
 return <section className="space-y-3 rounded-xl border border-amber-700 p-4" data-testid="comic-review">
  <h3 className="font-semibold">Prévia editável · Curso em Quadrinhos</h3>
  <p className="text-sm">Não altera cursos existentes. As escolhas da HQ são prática sem nota; quizzes, avaliações e cenários continuam preservados. Sem chamada de IA ao revisar ou confirmar.</p>
  <p role="status" className="text-sm text-amber-200">{notice}</p>
  {lesson&&<fieldset disabled={busy||disabled||!saved} className="space-y-3 disabled:opacity-60">
   <label className="block">Slide da HQ<select aria-label="Slide da HQ" className="ml-2 rounded bg-slate-800 p-2" value={active} onChange={e=>setActive(e.target.value)}>{Object.keys(lessons).map(key=><option key={key} value={key}>Slide {Number(key)+1} · {storyboard.slides[Number(key)]?.title}</option>)}</select></label>
   <div className="grid gap-3 lg:grid-cols-3">{lesson.panels.map((panel,i)=>{
    const change=(key,value)=>edit({...lesson,panels:lesson.panels.map((p,n)=>i===n?{...p,[key]:value}:p)});
    return <div key={i} className="space-y-2 rounded border border-slate-600 p-3"><h4 className="font-bold">Quadro {i+1}</h4>
     {input(`Cena do quadro ${i+1}`,panel.scene,v=>change('scene',v))}
     {input(`Legenda do quadro ${i+1}`,panel.caption,v=>change('caption',v),240)}
     {panel.dialogues.map((d,j)=><div key={j} className="space-y-2 border-l-2 border-cyan-600 pl-2">
      {input(`Personagem do quadro ${i+1}, fala ${j+1}`,d.speaker,v=>change('dialogues',panel.dialogues.map((x,n)=>j===n?{...x,speaker:v}:x)),60)}
      {input(`Diálogo do quadro ${i+1}, fala ${j+1}`,d.text,v=>change('dialogues',panel.dialogues.map((x,n)=>j===n?{...x,text:v}:x)),360)}
     </div>)}
    </div>;
   })}</div>
   {input('Síntese conceitual',lesson.takeaway,v=>edit({...lesson,takeaway:v}),700)}
   {input('Pergunta da interação',lesson.interaction.prompt,v=>edit({...lesson,interaction:{...lesson.interaction,prompt:v}}),400)}
   {lesson.interaction.choices.map((choice,i)=><div key={i} className="grid gap-2 md:grid-cols-2">{[['text','Opção',240],['feedback','Feedback',500]].map(([key,label,max])=>input(`${label} ${i+1}`,choice[key],v=>edit({...lesson,interaction:{...lesson.interaction,choices:lesson.interaction.choices.map((c,n)=>i===n?{...c,[key]:v}:c)}}),max))}</div>)}
   <label>Resposta correta<select aria-label="Resposta correta da HQ" className="ml-2 rounded bg-slate-800 p-2" value={lesson.interaction.correct} onChange={e=>edit({...lesson,interaction:{...lesson.interaction,correct:Number(e.target.value)}})}>{lesson.interaction.choices.map((_,i)=><option key={i} value={i}>Opção {i+1}</option>)}</select></label>
   <div><button type="button" onClick={()=>request(false)} className="rounded bg-cyan-900 px-4 py-2">Preparar prévia — sem gerar</button></div>
   {previews&&<>
    <iframe title="Prévia interativa dos quadrinhos" sandbox="allow-scripts" srcDoc={previews.previews.find(p=>p.index===active)?.html||''} className="h-[650px] w-full rounded bg-white"/>
    <button type="button" onClick={()=>request(true)} className="rounded bg-emerald-800 px-4 py-2">Confirmar quadros e diálogos — sem gerar mídias</button>
   </>}
  </fieldset>}
 </section>;
}
