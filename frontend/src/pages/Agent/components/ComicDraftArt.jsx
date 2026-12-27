import React,{useCallback,useEffect,useRef,useState} from 'react';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';

const money=value=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(value);

export default function ComicDraftArt({sessionId}){
 const api=getApiUrl()+'/api/agent/sessions/'+encodeURIComponent(sessionId)+'/comic-draft-art';
 const [data,setData]=useState(null),[input,setInput]=useState(''),[preview,setPreview]=useState(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [image,setImage]=useState(null);
 const lock=useRef(false),objectUrl=useRef(null);
 const request=useCallback(async(path='',body)=>{
  const response=await fetch(api+path,body===undefined?{headers:authHeaders(),cache:'no-store'}:{
   method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify(body)});
  const result=await response.json();
  if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'Não foi possível confirmar a operação. Nenhum reenvio automático.');
  return result;
 },[api]);
 const refresh=useCallback(async()=>{try{setData(await request());}catch(e){setError(e.message);}},[request]);
 useEffect(()=>{refresh();return()=>{if(objectUrl.current)URL.revokeObjectURL(objectUrl.current);};},[refresh]);
 useEffect(()=>{if(data?.plan?.status!=='running')return;const t=setInterval(refresh,5000);return()=>clearInterval(t);},[data?.plan?.status,refresh]);
 const action=async fn=>{
  if(lock.current)return;lock.current=true;setBusy(true);setError('');setNotice('');
  try{await fn();}catch(e){setError(e.message);}finally{lock.current=false;setBusy(false);}
 };
 const inspect=()=>action(async()=>{
  const patch=JSON.parse(input);
  const view=await request('/review',{...patch,previewId:null,confirm:false});
  setPreview({patch,view});
 });
 const apply=()=>action(async()=>{
  const result=await request('/review',{...preview.patch,previewId:preview.view.previewId,confirm:true});
  if(!result.saved)throw Error('Salvamento não confirmado.');
  setPreview(null);
  setNotice(`Revisões aplicadas ao rascunho. ${result.slides} slides preservados. Nenhuma imagem foi gerada.`);
  await refresh();
 });
 const begin=()=>action(async()=>{
  const result=await request('/start',{planId:data.plan.id});
  if(result.status!=='running')throw Error('Início não confirmado; confira o andamento sem reenviar.');
  setData(v=>({...v,plan:{...v.plan,status:'running'}}));
  await refresh();
 });
 const assemble=()=>action(async()=>{
  try{
   const result=await request('/assemble',{planId:data.plan.id,expectedSlides:data.slides,expectedFrames:data.plan.panels});
   if(!result.projectId)throw Error('A criação do curso não foi confirmada.');
   setData(v=>({...v,assembly:result}));
  }catch(e){
   await refresh();
   throw e;
  }
 });
 const showFrame=frame=>action(async()=>{
  const result=await fetch(api+'/frames/'+encodeURIComponent(frame.id),{headers:authHeaders()});
  if(!result.ok)throw Error('O quadro salvo não pôde ser aberto.');
  if(objectUrl.current)URL.revokeObjectURL(objectUrl.current);
  objectUrl.current=URL.createObjectURL(await result.blob());
  setImage({url:objectUrl.current,label:`Slide ${frame.slide} · quadro ${frame.panel}`});
 });
 const plan=data?.plan,frames=data?.frames||[],ready=frames.filter(f=>f.status==='ready');
 return <details open={plan?true:undefined} data-testid="comic-draft-art" className="rounded-xl border border-cyan-700 p-4">
  <summary className="font-semibold">Revisar e gerar só os quadros — sem criar curso</summary>
  <p className="text-sm">Produção separada no rascunho. Uma tentativa por quadro, sem recriar caricaturas, sem narração e sem gerar o curso.</p>
  {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
  {data&&!plan&&<>
   <label className="block my-2">Revisões aprovadas em JSON
    <textarea className="block w-full rounded border p-2 bg-slate-950" rows={5} maxLength={40000} value={input}
     onChange={e=>{setInput(e.target.value);setPreview(null);}} disabled={busy}/>
   </label>
   <button onClick={inspect} type="button" disabled={busy||!input.trim()} className="rounded border p-2">Preparar plano de quadros — sem gerar</button>
   {preview&&<section className="mt-2">
    <p>{preview.view.slides} slides preservados · {preview.view.panels} quadros · {preview.view.referencePanels} quadros com referências ajustadas</p>
    <p>Capa sem a linha de créditos · perguntas revisadas nos slides {preview.view.questionSlides.join(', ')}</p>
    <p>Provisão: {money(preview.view.estimatedBrl)}. Este botão não envia imagens.</p>
    <button onClick={apply} type="button" disabled={busy} className="rounded border p-2">Aplicar só as revisões ao rascunho</button>
   </section>}
  </>}
  {plan&&<section className="mt-2 space-y-2">
   <p role="status">{ready.length} de {plan.panels} quadros salvos no rascunho · {frames.length} envios reservados · teto {money(plan.ceilingBrl)}.</p>
   {plan.status==='prepared'&&<button onClick={begin} type="button" disabled={busy} className="rounded border p-2">Gerar só os {plan.panels} quadros aprovados</button>}
   {plan.status==='running'&&<p>Gerando os quadros aprovados. O andamento é consultado sem novos envios.</p>}
   {plan.status==='complete'&&<p>Produção dos quadros concluída.</p>}
   {plan.status==='complete'&&ready.length===plan.panels&&data.slides>1&&!data.assembly&&<div>
    <p>Cria um projeto separado com {data.slides} slides e {ready.length} quadros já salvos. Os cursos existentes e o rascunho original são preservados.</p>
    <button onClick={assemble} type="button" disabled={busy} className="rounded border border-cyan-500 p-2">Montar novo curso com os quadros salvos — sem IA</button>
   </div>}
   {data.assembly&&<div role="status">
    <p>Novo curso montado: {data.assembly.slides} slides e {data.assembly.frames} quadros, sem geração de mídia.</p>
    <a className="underline" href={'/editor/'+encodeURIComponent(data.assembly.projectId)}>Abrir novo curso no Editor</a>
   </div>}
   {['blocked','unconfirmed'].includes(plan.status)&&<p role="alert">Produção interrompida. Quadros salvos preservados. Nenhum envio será repetido automaticamente.</p>}
   {ready.length>0&&<div className="flex flex-wrap gap-2">{ready.map(f=><button key={f.id} type="button" onClick={()=>showFrame(f)}
    disabled={busy} className="rounded border p-2">Slide {f.slide} · quadro {f.panel}</button>)}</div>}
   {image&&<figure><img className="max-w-full rounded" src={image.url} alt={image.label}/><figcaption>{image.label}</figcaption></figure>}
  </section>}
 </details>;
}
