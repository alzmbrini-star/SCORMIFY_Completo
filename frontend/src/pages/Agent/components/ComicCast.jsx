import React,{useEffect,useRef,useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';

const api=getApiUrl();
const distinctName=value=>(value||'').normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase();
const brl=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
const usd=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:4});
const format=(printer,value)=>Number.isFinite(value)?printer.format(value):'indisponível';

function Photo({url,label,onRemove,onLoad,disabled}){
 const [src,setSrc]=useState(''),[failed,setFailed]=useState(false);
 useEffect(()=>{
  const controller=new AbortController();
  let objectUrl;
  fetch(url,{headers:authHeaders(),cache:'no-store',signal:controller.signal})
   .then(r=>{if(!r.ok)throw Error();return r.blob();})
   .then(bytes=>{if(!controller.signal.aborted){objectUrl=URL.createObjectURL(bytes);setSrc(objectUrl);}})
   .catch(()=>{if(!controller.signal.aborted)setFailed(true);});
  return()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);};
 },[url]);
 return <div className="space-y-1">
  {src?<img src={src} alt={label} onLoad={onLoad} className={onRemove?'h-20 w-20 rounded border object-contain':'h-40 max-w-full rounded border object-contain'}/>:
   <div className="grid h-20 w-20 place-items-center rounded border p-1 text-center text-xs" aria-label={label}>{failed?'Foto indisponível':'Carregando…'}</div>}
  {onRemove&&<button type="button" aria-label={`Remover ${label}`} disabled={disabled} onClick={onRemove} className="text-xs underline">Remover</button>}
 </div>;
}

function References({character,stored,base,busy,onUpload,onRemove}){
 const [files,setFiles]=useState([]),[permission,setPermission]=useState(false);
 const input=useRef(null);
 const photos=stored?.photos||[];
 const valid=files.length>0&&files.length+photos.length<=3&&files.every(f=>f.size<=5*1024*1024);
 async function upload(){
  if(!permission||!valid)return;
  if(await onUpload(character.name,files)){setFiles([]);setPermission(false);if(input.current)input.current.value='';}
 }
 return <fieldset className="min-w-0 space-y-2 rounded border border-slate-700 p-3">
  <legend className="px-1 text-sm font-semibold">{character.name} · {photos.length}/3 fotos</legend>
  {photos.length>0&&<div className="flex flex-wrap gap-3">
   {photos.map((photo,i)=><Photo key={photo.id} url={`${base}/photos/${photo.id}`} label={`foto ${i+1} de ${character.name}`}
    disabled={busy} onRemove={()=>onRemove(photo.id)}/>)}
  </div>}
  {photos.length<3&&<>
   <label className="block text-xs">Selecionar fotos de {character.name}
    <input ref={input} type="file" multiple accept="image/jpeg,image/png,image/webp" disabled={busy}
      onChange={e=>setFiles(Array.from(e.target.files||[]))} className="mt-1 block w-full max-w-full text-xs"/>
   </label>
   {files.length>0&&<p className="text-xs" role="status">{files.length} arquivo(s) selecionado(s).
    {!valid?' Confira o limite de três por personagem e 5 MB por arquivo.':''}</p>}
   <label className="flex items-start gap-2 text-xs">
    <input type="checkbox" checked={permission} disabled={busy} onChange={e=>setPermission(e.target.checked)}/>
    Tenho autorização para usar as fotos de {character.name} como referência.
   </label>
   <button type="button" onClick={upload} disabled={busy||!valid||!permission}
    className="rounded border px-2 py-1 text-xs disabled:opacity-50">Anexar fotos de {character.name}</button>
  </>}
 </fieldset>;
}

function PortraitQuote({person,busy,approve}){
 const [consent,setConsent]=useState(false);
 if(!person.quoteId)return person.portraitCount>0?<p className="text-xs">Uma cotação atual em reais é necessária para aprovar.</p>:null;
 return <div className="space-y-2">
  <label className="flex gap-2 text-xs">
   <input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/>
   Autorizo enviar somente as fotos de {person.name} ao Gemini quando eu clicar em Gerar caricatura.
  </label>
  <button type="button" className="rounded border px-2 py-1 text-xs disabled:opacity-50" disabled={busy||!consent}
   onClick={()=>approve(person)}>Aprovar {format(brl,person.estimatedBrl)} para {person.name} — sem gerar</button>
 </div>;
}

function PortraitResult({item,base,busy,onGenerate,onUse}){
 const [loaded,setLoaded]=useState(false);
 const name=item.character.name;
 return <article className="space-y-2 rounded border border-slate-600 p-3 text-sm">
  <strong>{name} · {item.style}</strong>
  {item.status==='approved'&&<>
   <p>Orçamento aprovado: {format(brl,item.estimatedBrl)}. Nenhuma mídia iniciada.</p>
   <button type="button" disabled={busy} onClick={()=>onGenerate(item.id)}
    className="rounded border px-2 py-1 disabled:opacity-50">Gerar caricatura de {name} — única tentativa</button>
  </>}
  {item.status==='sending'&&<p role="status">Geração enviada. Consulte o resultado sem reenviar.</p>}
  {item.status==='unconfirmed'&&<p>Resultado não confirmado. A tentativa foi reservada e não será repetida.</p>}
  {item.status==='ready'&&<>
   <Photo url={`${base}/portraits/${item.id}/image`} label={`Caricatura de ${name}`} onLoad={()=>setLoaded(true)}/>
   {item.inUse?<p>Caricatura aprovada como referência para os quadros.</p>:<p>Caricatura pronta, ainda não usada nos quadros.</p>}
   <button type="button" disabled={busy||(!loaded&&!item.inUse)} onClick={()=>onUse(item.id,!item.inUse)}
    className="rounded border px-2 py-1 disabled:opacity-50">{item.inUse?`Não usar ${name} nos quadros`:`Aprovar caricatura de ${name} para os quadros`}</button>
  </>}
 </article>;
}

export default function ComicCast({sessionId,characters}){
 const [open,setOpen]=useState(false),[stored,setStored]=useState(null),[error,setError]=useState('');
 const [review,setReview]=useState(null),[style,setStyle]=useState('editorial'),[busy,setBusy]=useState(false);
 const [portraits,setPortraits]=useState([]);
 const requestPending=useRef(false);
 const base=`${api}/api/agent/sessions/${encodeURIComponent(sessionId)}/comic-cast`;
 const fields=characters.map(({name,role,appearance})=>({name,role,appearance}));
 const formKey=JSON.stringify({characters:fields,style});
 const aliases=fields.map(c=>distinctName(c.name));
 const named=fields.filter((c,i)=>aliases[i]&&aliases.indexOf(aliases[i])===i);
 const complete=fields.length>=2&&new Set(aliases).size===fields.length&&fields.every(c=>[c.name,c.role,c.appearance].every(v=>v?.trim()));
 const people=stored?.people||[];
 const current=review?.formKey===formKey?review.data:null;

 async function apiRequest(path,options={}){
  const res=await fetch(base+path,{...options,headers:authHeaders(options.headers||{}),cache:'no-store'});
  const result=await res.json();
  if(!res.ok)throw Error(typeof result.detail==='string'?result.detail:'Não foi possível concluir a consulta.');
  return result;
 }
 async function perform(operation,invalidate=true){
  if(requestPending.current)return false;
  requestPending.current=true;setBusy(true);setError('');if(invalidate)setReview(null);
  try{await operation();return true;}
  catch(e){setError(e.message||'Não foi possível acessar as fichas.');return false;}
  finally{requestPending.current=false;setBusy(false);}
 }
 const loadPortraits=async()=>setPortraits((await apiRequest('/portraits')).portraits);
 const refresh=()=>perform(async()=>{setStored(await apiRequest('/photos'));await loadPortraits();});
 const add=(name,files)=>perform(async()=>{
  const body=new FormData();
  body.append('name',name);body.append('permission','yes');
  for(const file of files)body.append('photos',file);
  setStored(await apiRequest('/photos',{method:'POST',body}));
 });
 const remove=id=>perform(async()=>setStored(await apiRequest(`/photos/${id}`,{method:'DELETE'})));
 const prepare=()=>perform(async()=>{
  setReview({formKey,data:await apiRequest('/preview',{method:'POST',body:formKey,headers:{'Content-Type':'application/json'}})});
 });
 const updatePortrait=state=>setPortraits(previous=>[state,...previous.filter(p=>p.id!==state.id)]);
 const approve=person=>perform(async()=>updatePortrait(await apiRequest('/portraits/approve',{
  method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({...JSON.parse(formKey),name:person.name,quoteId:person.quoteId,
    ceilingBrl:String(person.estimatedBrl),consentToSend:true}),
 })),false);
 const generate=id=>perform(async()=>updatePortrait(await apiRequest(`/portraits/${id}/generate`,{method:'POST'})),false);
 const use=(id,active)=>perform(async()=>{
  await apiRequest(`/portraits/${id}/use`,{method:active?'POST':'DELETE'});
  await loadPortraits();
 },false);

 if(!sessionId)return null;
 return <section aria-label="Fichas de personagens com fotos" className="rounded-lg border border-slate-600 p-3 space-y-3">
  <button type="button" aria-expanded={open} className="text-sm font-semibold underline"
    onClick={()=>{setOpen(!open);if(!open)refresh();}}>Fichas de personagens com fotos · prévia e orçamento</button>
  {open&&<>
   <p className="text-sm">Anexe de uma a três fotos individuais por personagem. Use JPG, PNG ou WebP, até 5 MB por foto.
    As referências ficam privadas neste rascunho, por até 14 dias após a última alteração das fotos. Elas não vão para o curso,
    para a Galeria, para HTML ou SCORM.</p>
   <p className="text-xs text-amber-200">A prévia e a aprovação do orçamento não enviam fotos nem geram imagens.
    Após aprovar o valor de cada pessoa, clique Gerar caricatura para enviar uma única tentativa. Depois, confira a imagem
    pronta e aprove seu uso. Só a caricatura aprovada, não a foto original, servirá de referência nos quadros com fala do personagem.
    As ilustrações dos quadros são orçadas separadamente na etapa Mídia.</p>
   {!stored&&busy&&<p role="status">Carregando fichas…</p>}
   {!stored&&error&&<button type="button" disabled={busy} onClick={refresh} className="text-sm underline">Consultar fichas novamente</button>}
   {stored&&<div className="grid gap-3 md:grid-cols-2">
    {named.map(person=><References key={distinctName(person.name)} character={person} base={base} busy={busy}
      stored={people.find(p=>distinctName(p.name)===distinctName(person.name))} onUpload={add} onRemove={remove}/>)}
    {people.filter(p=>!aliases.includes(distinctName(p.name))).map(person=><section key={person.name} className="space-y-2 rounded border p-2">
      <p className="text-xs">Ficha sem vínculo com o elenco atual: {person.name}. As fotos não entram no orçamento.</p>
      <div className="flex flex-wrap gap-2">{person.photos.map((photo,i)=><Photo key={photo.id}
        url={`${base}/photos/${photo.id}`} label={`foto ${i+1} de ${person.name}`} disabled={busy} onRemove={()=>remove(photo.id)}/>)}</div>
    </section>)}
   </div>}
   <label className="block text-sm">Estilo proposto da caricatura
    <select value={style} onChange={e=>{setStyle(e.target.value);setReview(null);}} disabled={busy}
     className="ml-2 rounded border bg-slate-800 p-1.5">
     <option value="editorial">HQ editorial</option><option value="cartoon">Cartum expressivo</option><option value="line">Traço limpo</option>
    </select>
   </label>
   {!complete&&<p className="text-xs">Preencha nomes distintos, papel e aparência para todos os personagens do elenco.</p>}
   <button type="button" onClick={prepare} disabled={busy||!complete||!people.some(person=>aliases.includes(distinctName(person.name)))}
    className="rounded border px-3 py-2 text-sm disabled:opacity-50">{busy?'Aguarde…':'Preparar prévia e orçamento — sem gerar'}</button>
   {error&&<p className="text-sm text-red-300" role="alert">{error}</p>}
   {current&&<section aria-label="Prévia das fichas e orçamento das caricaturas" className="space-y-2 rounded border border-amber-800 p-3">
    <h4 className="font-semibold">{current.style} · {current.portraitCount} caricatura(s) prevista(s)</h4>
    <ul className="list-none space-y-2">
     {current.characters.map(person=><li key={person.name} className="space-y-1 rounded border border-slate-600 p-2 text-sm">
      <strong>{person.name}</strong> · {person.role}
      <p>{person.appearance} · {person.photos.length} foto(s) de referência</p>
      <p>{person.existingPortrait?'Já existe um pedido para estas referências. Consulte os resultados, sem nova tentativa.':
        person.portraitCount?format(brl,person.estimatedBrl):'Sem foto; nenhum retrato incluído.'}</p>
      <PortraitQuote key={person.quoteId||person.name} person={person} approve={approve} busy={busy}/>
     </li>)}
    </ul>
    <p className="font-semibold">{current.portraitCount?
      `Estimativa dos novos pedidos: ${format(brl,current.estimatedBrl)} (${format(usd,current.estimatedUsd)})`:'Nenhuma nova caricatura a orçar.'}</p>
    <p className="text-xs">{current.model} · {current.size}. {current.exchange.available?(`Dólar de referência do BCB: ${current.exchange.asOfDate}.`):current.exchange.notice}
     {' '}Inclui fotos de entrada e provisão de processamento; não é fatura nem limite garantido.</p>
    <p className="text-xs">Não inclui as ilustrações dos quadros. <a href={current.source} target="_blank" rel="noreferrer" className="underline">Tarifa de referência do Google</a>.</p>
   </section>}
   {stored&&<section aria-label="Resultados de caricaturas" className="space-y-2">
    <button type="button" disabled={busy} onClick={()=>perform(loadPortraits,false)}
      className="text-xs underline">Consultar resultados — sem gerar</button>
    {portraits.map(item=><PortraitResult key={item.id} item={item} base={base} busy={busy} onGenerate={generate} onUse={use}/>)}
   </section>}
  </>}
 </section>;
}
