import React,{useEffect,useState} from 'react';
import {Button} from '../ui/button';

const hex=c=>/^#[0-9a-f]{6}$/i.test(c||'');
export function backgroundDraft(value){
 const match=String(value||'').match(/^linear-gradient\(\s*(\d+)deg,\s*(#[0-9a-f]{6})(?:\s+0%)?,\s*(#[0-9a-f]{6})(?:\s+100%)?\s*\)$/i);
 return match?{mode:'linear',colors:[match[2],match[3]],angle:Number(match[1])}:{mode:'solid',colors:[hex(value)?value:'#ffffff','#315ad1'],angle:135};
}
export const backgroundCss=d=>d.mode==='linear'?`linear-gradient(${d.angle}deg, ${d.colors[0]} 0%, ${d.colors[1]} 100%)`:d.colors[0];
export default function SlideBackgroundControls({slide,count,onApply,disabled=false}){
 const [draft,setDraft]=useState(()=>backgroundDraft(slide.background)),[confirm,setConfirm]=useState(false),[busy,setBusy]=useState(false),[status,setStatus]=useState('');
 useEffect(()=>{setDraft(backgroundDraft(slide.background));setConfirm(false);},[slide.id,slide.background]);
 useEffect(()=>{setStatus('');},[slide.id]);
 const change=patch=>{setDraft(d=>({...d,...patch}));setConfirm(false);setStatus('');};
 const apply=async scope=>{if(busy)return;setBusy(true);setStatus('');try{await onApply({...draft,colors:draft.mode==='linear'?draft.colors:draft.colors.slice(0,1),scope,confirmAll:scope==='all'});setStatus(scope==='all'?`Fundo aplicado em ${count} slides.`:'Fundo aplicado somente neste slide.');setConfirm(false);}catch(e){setStatus(e.response?.data?.detail||e.message||'Não foi possível aplicar o fundo.');}finally{setBusy(false);}};
 return <fieldset className="space-y-2 min-w-0 w-full max-w-full" disabled={disabled||busy}>
  <legend className="text-xs text-muted-foreground">Fundo do slide</legend>
  <label className="text-xs block min-w-0">Tipo de fundo<select aria-label="Tipo de fundo" className="w-full min-w-0 max-w-full rounded border bg-background p-2" value={draft.mode} onChange={e=>change({mode:e.target.value})}><option value="solid">Cor sólida</option><option value="linear">Gradiente de duas cores</option></select></label>
  <div className="flex min-w-0 gap-2">{draft.colors.slice(0,draft.mode==='linear'?2:1).map((c,i)=><label className="text-xs flex-1 min-w-0" key={i}>Cor {i+1}<input aria-label={`Cor ${i+1} do fundo`} type="color" className="w-full min-w-0 max-w-full h-9" value={c} onChange={e=>change({colors:draft.colors.map((old,j)=>j===i?e.target.value:old)})}/></label>)}</div>
  {draft.mode==='linear'&&<label className="text-xs block min-w-0">Ângulo (graus)<input aria-label="Ângulo do gradiente" className="w-full min-w-0 max-w-full rounded border bg-background p-2" type="number" min="0" max="360" value={draft.angle} onChange={e=>change({angle:Math.max(0,Math.min(360,Math.round(Number(e.target.value)||0)))})}/></label>}
  <div role="img" aria-label="Prévia do fundo" className="h-16 rounded border" style={{background:backgroundCss(draft)}}/>
  <p className="text-[11px] text-muted-foreground">Prévia local. Imagens e fundos internos de HTML não são removidos; podem cobrir o gradiente. Confira o contraste do texto.</p>
  <Button type="button" size="sm" variant="outline" className="w-full min-w-0 h-auto min-h-8 whitespace-normal" onClick={()=>apply('selected')}>Aplicar somente neste slide</Button>
  <Button type="button" size="sm" variant="outline" className="w-full min-w-0 h-auto min-h-8 whitespace-normal" onClick={()=>setConfirm(true)}>Aplicar em todos os slides</Button>
  {confirm&&<div className="border rounded p-2"><p className="text-xs">Substituir apenas a cor/gradiente de fundo dos {count} slides? Imagens e atividades serão preservadas.</p><Button type="button" size="sm" onClick={()=>apply('all')}>Confirmar em todos</Button><Button type="button" size="sm" variant="outline" onClick={()=>setConfirm(false)}>Cancelar</Button></div>}
  {status&&<p role="status" className="text-xs">{status}</p>}
 </fieldset>;
}
