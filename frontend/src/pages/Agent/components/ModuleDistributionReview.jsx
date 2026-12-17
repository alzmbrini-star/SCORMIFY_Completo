import React,{useEffect,useRef,useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';

export default function ModuleDistributionReview({sessionId,onApplied}){
 const [raw,setRaw]=useState(''),[preview,setPreview]=useState(null),[consent,setConsent]=useState(false),[saved,setSaved]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false),revision=useRef(0);
 const url=path=>getApiUrl()+'/api/agent/sessions/'+sessionId+'/'+path;
 async function request(path,data,signal){
  const r=await fetch(url(path),{method:data?'POST':'GET',headers:authHeaders(data?{'Content-Type':'application/json'}:{}),...(data?{body:JSON.stringify(data)}:{}),signal});
  const value=await r.json();if(!r.ok)throw Error(typeof value.detail==='string'?value.detail:'Não foi possível reorganizar.');return value;
 }
 useEffect(()=>{const abort=new AbortController();setSaved(null);setPreview(null);setConsent(false);setRaw('');revision.current++;
  request('module-distribution-status',null,abort.signal).then(v=>{if(v.applied)setSaved(v);}).catch(e=>{if(e.name!=='AbortError')setError(e.message);});return()=>abort.abort();
 // The request is intentionally bound to this draft, not rerenders of the form.
 // eslint-disable-next-line react-hooks/exhaustive-deps
 },[sessionId]);
 function edit(value){revision.current++;setRaw(value);setPreview(null);setConsent(false);setError('');}
 async function upload(event){const file=event.target.files?.[0];if(!file)return;if(file.size>30000){setError('Mapa acima de 30 KB.');return;}edit(await file.text());}
 async function prepare(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');setConsent(false);const current=revision.current;
  try{const plan=JSON.parse(raw);const value=await request('module-distribution-preview',{plan});if(current!==revision.current)throw Error('O mapa mudou; prepare outra prévia.');setPreview(value);}
  catch(e){setError(e.message);setPreview(null);}finally{lock.current=false;setBusy(false);}
 }
 async function apply(){
  if(lock.current||!preview||!consent)return;lock.current=true;setBusy(true);setError('');
  try{const value=await request('module-distribution-apply',{plan:JSON.parse(raw),previewId:preview.previewId,confirm:true});setSaved(value);setPreview(null);setConsent(false);onApplied?.();}
  catch(e){setError(e.message);setPreview(null);setConsent(false);}finally{lock.current=false;setBusy(false);}
 }
 async function download(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');
  try{const r=await fetch(url('module-distribution-backup'),{headers:authHeaders()});if(!r.ok)throw Error('Não foi possível baixar a cópia.');const blob=await r.blob();const link=document.createElement('a');const objectUrl=URL.createObjectURL(blob);link.href=objectUrl;link.download='rascunho-original-'+sessionId+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(objectUrl),1000);}
  catch(e){setError(e.message);}finally{lock.current=false;setBusy(false);}
 }
 return <details className="rounded-xl border border-cyan-700 p-4 space-y-4" data-testid="module-distribution-review">
  <summary className="font-semibold cursor-pointer">Aplicar distribuição aprovada — com cópia do original, sem IA</summary>
  <p className="mt-3">Reorganiza os slides existentes, sem reduzir seu número ou reescrever textos e atividades. Exige mapa JSON vinculado ao material e rascunho completo ainda na Estrutura. Não aceita curso, Storyboard ou piloto já gerado.</p>
  {saved?<section aria-label="Distribuição aplicada" className="space-y-3"><p role="status">Distribuição salva em {saved.modules.length} módulos, com {saved.totalSlides} slides preservados. A cópia completa do rascunho original permanece guardada.</p><button type="button" disabled={busy} onClick={download} className="border rounded p-3">Baixar cópia do rascunho original — JSON</button></section>:<>
   <label className="block">Importar mapa de distribuição aprovado (JSON)<input aria-label="Importar mapa de distribuição aprovado (JSON)" type="file" accept=".json,application/json" disabled={busy} onChange={upload}/></label>
   <label className="block">Mapa de distribuição aprovado (JSON)<textarea aria-label="Mapa de distribuição aprovado (JSON)" className="block w-full min-h-32 bg-slate-950 border rounded p-3" disabled={busy} value={raw} onChange={e=>edit(e.target.value)}/></label>
   <button type="button" disabled={busy||!raw.trim()} onClick={prepare} className="border rounded p-3">Conferir distribuição e preservação — sem aplicar</button>
   {preview&&<section aria-label="Prévia da distribuição aprovada" className="space-y-3"><p>{preview.totalSlides} slides existentes · {preview.activities} atividades · {preview.sourceItems} itens de origem.</p><ol className="list-decimal pl-6">{preview.modules.map(m=><li key={m.number}><strong>{m.title}</strong> — {m.slides} slides · {m.activities} atividades</li>)}</ol>
    <p>{preview.notice}</p>{preview.crossReferences.length>0&&<p className="text-amber-200">{preview.crossReferences.length} slide(s) com referências de mais de um módulo permanecem inteiros no módulo principal; as referências cruzadas ficam registradas.</p>}
    <label className="flex gap-2"><input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/>Aprovo aplicar esta distribuição e guardar a cópia completa do original, sem gerar conteúdo, mídias ou autorizar gastos.</label>
    <button type="button" disabled={busy||!consent} onClick={apply} className="border border-emerald-500 rounded p-3">Aplicar distribuição e guardar original — sem gerar</button>
   </section>}
  </>}
  {error&&<p role="alert" className="text-red-300">{error}</p>}
 </details>;
}
