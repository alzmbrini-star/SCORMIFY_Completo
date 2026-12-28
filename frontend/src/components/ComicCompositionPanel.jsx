import React,{useEffect,useState} from 'react';
import {Button} from './ui/button';
import {resolveAssetUrls} from '../utils/htmlUtils';
import {prepareComicImages} from '../utils/comicImages';

export default function ComicCompositionPanel({request,onSaved,onClose,busy,setBusy}) {
 const [inventory,setInventory]=useState(null),[choices,setChoices]=useState({}),[preview,setPreview]=useState(null);
 const [index,setIndex]=useState(0),[confirmed,setConfirmed]=useState(false),[error,setError]=useState('');
 useEffect(()=>{
  // Inventory is read-only when this panel is opened; selection is never automatic.
  let active=true;
  request('composition-options').then(data=>{if(active)setInventory(data);}).catch(e=>{if(active)setError(e.message);});
  return ()=>{active=false;};
 },[request]);
 const action=async operation=>{
  if(busy)return;
  setBusy(true);setError('');
  try{await operation();}catch(e){setError(e.message);}finally{setBusy(false);}
 };
 const choose=(id,profile)=>{
  setChoices(current=>({...current,[id]:profile}));setConfirmed(false);setPreview(null);
 };
 const prepare=()=>action(async()=>{
  const selection={rows:(inventory?.options||[]).filter(row=>choices[row.id]).map(row=>({slideId:row.id,profile:choices[row.id]}))};
  setPreview({selection,...await request('composition-preview',selection)});
  setConfirmed(false);setIndex(0);
 });
 const apply=()=>action(async()=>{
  if(!confirmed||!preview)return;
  await request('composition-apply',{selection:preview.selection,fingerprint:preview.fingerprint,confirm:true});
  await onSaved?.();
  onClose?.();
 });
 const selected=Object.values(choices).filter(Boolean).length;
 return <section className="space-y-4 rounded border p-4">
  <p>Use o visual assimétrico nas histórias de dois ou três quadros compatíveis. Salve eventuais edições pendentes antes de começar. A composição preserva imagens, falas, perguntas e o número de slides.</p>
  {!inventory&&!error&&<p role="status">Consultando os slides salvos…</p>}
  {inventory&&<>
   <p>{inventory.options.length} histórias compatíveis · {inventory.slides} slides no curso.</p>
   <div className="grid md:grid-cols-2 gap-3">
    {inventory.options.map(row=><label key={row.id} className="block rounded border p-2">
     <span className="block text-sm font-medium">Slide {row.slide} · {row.title}</span>
     <select className="w-full rounded border bg-slate-900 p-2 mt-1" disabled={busy} value={choices[row.id]||''}
       onChange={e=>choose(row.id,e.target.value)}>
      <option value="">{row.current?'Manter composição aplicada':'Manter como está'}</option>
      {row.profiles.map(profile=><option key={profile.id} value={profile.id}>{profile.label}</option>)}
     </select>
    </label>)}
   </div>
   <Button disabled={busy||!selected} onClick={prepare}>Preparar prévia da composição — sem aplicar</Button>
  </>}
  {preview&&<>
   <p role="status">{preview.rows.map(row=>row.slide).join(', ')} · {preview.slides} slides preservados · sem geração de mídia ou créditos.</p>
   <label>Slide da prévia
    <select className="bg-slate-900 border rounded p-2 ml-3" value={index} onChange={e=>setIndex(Number(e.target.value))}>
     {preview.rows.map((row,i)=><option key={row.id} value={i}>Slide {row.slide} · {row.title}</option>)}
    </select>
   </label>
   <div className="mx-auto" style={{width:'min(100%, 113.7778vh)'}}>
    <iframe key={index} title="Prévia da composição assimétrica" sandbox="allow-scripts"
      srcDoc={resolveAssetUrls(prepareComicImages(preview.rows[index].html))}
      style={{width:'100%',height:'auto',aspectRatio:'16 / 9'}} className="block border rounded-xl bg-white"/>
   </div>
   {preview.rows.some(row=>row.changed)&&<>
    <label className="flex gap-3"><input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}/>
     Confirmo o visual apenas dos slides selecionados. Uma cópia anterior será preservada.
    </label>
    <Button disabled={busy||!confirmed} onClick={apply}>Aplicar somente a composição — sem gerar</Button>
   </>}
  </>}
  {error&&<p role="alert">{error}</p>}
 </section>;
}
