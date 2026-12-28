import React,{useEffect,useState} from 'react';
import {Button} from './ui/button';
import {resolveAssetUrls} from '../utils/htmlUtils';
import {prepareComicImages} from '../utils/comicImages';

export default function ComicCompositionPanel({projectId,request,onSaved,onClose,busy,setBusy}) {
 const [inventory,setInventory]=useState(null),[choices,setChoices]=useState({}),[preview,setPreview]=useState(null);
 const [crops,setCrops]=useState({});
 const [cropText,setCropText]=useState('');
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
 const checkCrops=text=>{
  if(text.length>40000)throw Error('O arquivo de enquadramentos é grande demais.');
  const imported=JSON.parse(text);
  if(imported?.projectId!==projectId||!Array.isArray(imported.rows)||!imported.rows.length||imported.rows.length>50)
   throw Error('Escolha o arquivo de enquadramentos deste curso.');
  const selected={}, framing={};
  for(const row of imported.rows){
   const slide=inventory?.options.find(s=>s.slide===row.slide);
   if(!slide?.profiles.some(p=>p.id==='full-bleed')||selected[slide.id]||
      !Array.isArray(row.panels)||row.panels.length!==2||
      row.panels.some(p=>!p||typeof p!=='object'||Array.isArray(p)))
    throw Error('O arquivo contém um slide repetido ou sem dois quadros compatíveis.');
   selected[slide.id]='full-bleed';
   framing[slide.id]={panels:row.panels,leftWeight:row.leftWeight,frameHeight:row.frameHeight};
  }
  setChoices(selected);setCrops(framing);setPreview(null);setConfirmed(false);
 };
 const importCrops=file=>action(async()=>{
  if(!file)return;
  if(file.size>40000)throw Error('O arquivo de enquadramentos é grande demais.');
  checkCrops(await file.text());
 });
 const prepare=()=>action(async()=>{
  const selection={rows:(inventory?.options||[]).filter(row=>choices[row.id]).map(row=>({
   slideId:row.id,profile:choices[row.id],
   ...(choices[row.id]==='full-bleed'&&crops[row.id]?crops[row.id]:{})
  }))};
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
   <details className="rounded border p-2">
    <summary>Importar ajustes de enquadramento por quadro</summary>
    <label className="block mt-2">Arquivo de enquadramento deste curso (.json)
     <input type="file" accept=".json,application/json" className="block mt-1" disabled={busy}
       onChange={e=>{const file=e.target.files?.[0];e.target.value='';importCrops(file);}}/>
    </label>
    <label className="block mt-2">Ou cole o JSON de enquadramento
     <textarea className="w-full rounded border bg-slate-900 p-2 mt-1" rows={3} maxLength={40000}
       value={cropText} disabled={busy} onChange={e=>setCropText(e.target.value)}/>
    </label>
    <Button variant="outline" disabled={busy||!cropText.trim()}
      onClick={()=>action(async()=>{checkCrops(cropText);setCropText('');})}>Carregar ajustes colados — sem aplicar</Button>
    <p className="text-sm">Ajusta somente a seleção da prévia. Nunca troca a imagem original nem salva o curso.</p>
   </details>
   <div className="grid md:grid-cols-2 gap-3">
    {inventory.options.map(row=><label key={row.id} className="block rounded border p-2">
     <span className="block text-sm font-medium">Slide {row.slide} · {row.title}</span>
     <select className="w-full rounded border bg-slate-900 p-2 mt-1" disabled={busy} value={choices[row.id]||''}
       onChange={e=>choose(row.id,e.target.value)}>
      <option value="">{row.current?'Manter composição aplicada':'Manter como está'}</option>
      {row.profiles.map(profile=><option key={profile.id} value={profile.id}>{profile.label}</option>)}
     </select>
     {choices[row.id]==='full-bleed'&&crops[row.id]&&<span className="block text-xs mt-1">Recortes revisados dos dois quadros.</span>}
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
