import React,{useEffect,useMemo} from 'react';
import '../../utils/practiceHost';
export function practicePlan(course){
 const rows=(course?.slides||[]).flatMap(s=>(s.elements||[]).filter(e=>e.practicePause).map(e=>e.practicePause));
 if(!rows.length)return null;
 const text=JSON.stringify(rows);let hash=0;for(let i=0;i<text.length;i++)hash=((hash<<5)-hash+text.charCodeAt(i))|0;
 return {version:1,key:rows[0].courseKey,revision:'preview-'+hash,rows};
}
export default function PracticePausePreview({course}){
 const plan=useMemo(()=>practicePlan(course),[course]);
 useEffect(()=>{if(!plan)return;const host=window.ScormifyPractice.mount(plan,{preview:true});return ()=>host.destroy();},[plan]);
 return plan?<p className="text-xs px-2 text-muted-foreground" data-testid="practice-preview">Pausas para praticar: respostas da prévia separadas do aluno. Consulte o resumo no último slide.</p>:null;
}
