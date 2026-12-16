import React,{useEffect,useRef,useState} from 'react';
import {Button} from '../../../components/ui/button';
import FilmBudget from '../../../components/FilmBudget';
import {authHeaders} from '../../../contexts/AuthContext';
import {getApiUrl} from '../../../utils/apiUrl';

const input='block w-full min-w-0 rounded border bg-background p-2 mt-1';
const blank=()=>({title:'Nova cena',visual:'',narration:'',duration:10,speaker:'narrator'});
export async function sequenceRequest(path,method='GET',body){
 const form=body instanceof FormData;
 const response=await fetch(getApiUrl()+'/api'+path,{method,headers:authHeaders(body&&!form?{'Content-Type':'application/json'}:{}),...(body?{body:form?body:JSON.stringify(body)}:{})});
 const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Confira os campos e limites das cenas. Nada será cortado automaticamente.');return data;
}

export default function RunwaySequenceForm({projectId,onBusyChange}){
 const [board,setBoard]=useState(null),[film,setFilm]=useState(null),[source,setSource]=useState(null),[history,setHistory]=useState([]);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[dirty,setDirty]=useState(false),[reviewed,setReviewed]=useState(false);
 const [storyConsent,setStoryConsent]=useState(false),[budgetConsent,setBudgetConsent]=useState(false),[config,setConfig]=useState(null),[voices,setVoices]=useState([]);
 const inFlight=useRef(false),requestId=useRef(null),copyId=useRef(null);
 const [receiptId,setReceiptId]=useState(''),[receiptConsent,setReceiptConsent]=useState(false);
 const accept=data=>{setFilm(data);setBoard(data.board);setDirty(false);setStoryConsent(false);setBudgetConsent(false);};
 async function act(action){if(inFlight.current)return;inFlight.current=true;setBusy(true);onBusyChange?.(true);setError('');try{const data=await action();if(data?.board)accept(data);return data;}catch(e){setError(e.message);}finally{inFlight.current=false;setBusy(false);onBusyChange?.(false);}}
 useEffect(()=>{let active=true;sequenceRequest('/films/config').then(d=>{if(active)setConfig(d)}).catch(e=>{if(active)setError(e.message)});if(projectId)sequenceRequest('/films?sourceProjectId='+encodeURIComponent(projectId)).then(d=>{if(active)setHistory((d.films||[]).filter(f=>f.board?.workflow==='runway_script'))}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[projectId]);
 useEffect(()=>{if(!film||!['generating','planning'].includes(film.status))return undefined;let active=true;const timer=setInterval(()=>sequenceRequest('/films/'+film.id).then(d=>{if(active){setFilm(d);setBoard(d.board)}}).catch(()=>{}),5000);return()=>{active=false;clearInterval(timer)}},[film?.id,film?.status]);
 const locked=busy||['generating','planning','unknown','completed'].includes(film?.status);
 function change(values){setBoard(b=>({...b,...values}));setDirty(true);setReviewed(false);setStoryConsent(false);setBudgetConsent(false)}
 function sceneChange(i,values){change({scenes:board.scenes.map((s,j)=>j===i?{...s,...values}:s)})}
 async function upload(file){if(!file)return;if(!/\.docx$/i.test(file.name)||file.size>20*1024*1024){setError('Use DOCX de até 20 MB. DOC e DOCM não são aceitos.');return}await act(async()=>{const form=new FormData();form.append('file',file);const data=await sequenceRequest('/runway/script-preview','POST',form);setSource(data);setReviewed(false);setBoard({workflow:'runway_script',title:file.name.replace(/\.docx$/i,''),topic:'Roteiro em sequência importado do documento '+file.name,style:'2d',model:'gen4.5',characters:[],scenes:data.scenes.map(s=>({...s,speaker:'narrator'})),narrationEnabled:false,narratorVoice:'',allowOtherVoices:false,music:false,musicPrompt:'Trilha instrumental educativa suave, sem voz, sem imitar artistas.',musicVolume:15});setDirty(true);return data})}
 function save(){return act(async()=>{if(film)return sequenceRequest('/films/'+film.id,'PUT',{revision:film.revision,board});requestId.current=requestId.current||crypto.randomUUID();return sequenceRequest('/runway/script-drafts','POST',{board,sourceProjectId:projectId,sourceName:source?.sourceName||'',sourceText:source?.text||'',requestId:requestId.current})})}
 function copyRevision(){return act(async()=>{
  copyId.current=copyId.current||crypto.randomUUID();
  const data=await sequenceRequest('/films/'+film.id+'/revision-copy','POST',{revision:film.revision,requestId:copyId.current});
  copyId.current=null;setReviewed(false);return data;
 })}
 function move(index,delta){const scenes=[...board.scenes];[scenes[index],scenes[index+delta]]=[scenes[index+delta],scenes[index]];change({scenes})}
 const total=board?.scenes.reduce((n,s)=>n+s.duration,0)||0;
 return <section className="space-y-4" aria-label="Vídeo Runway com roteiro DOCX">
  <h3 className="font-semibold">Um vídeo com várias cenas</h3>
  <p className="text-sm">Importe o roteiro, revise e ordene as cenas, salve e aprove o orçamento. Os clipes serão montados em um MP4 horizontal único, em projeto independente. O curso de origem permanece intacto; depois de revisar o vídeo, insira-o pela Biblioteca de Vídeos.</p>
  <p className="text-xs">Gen-4.5 a partir de texto, de 2 a 30 cenas de 5 ou 10 segundos, até 5 minutos. Não gera imagens auxiliares. Continuidade de rostos, ambientes e cortes deve ser conferida; não é garantida pelo provedor.</p>
  {!film&&<label className="block text-sm">Roteiro Word DOCX<input aria-label="Roteiro DOCX Runway" type="file" accept=".docx" disabled={busy} onChange={e=>upload(e.target.files?.[0])} className="block max-w-full mt-2"/></label>}
  <p className="text-xs">Use “Cena 1 — Título”, “Visual: …”, “Narração: …” e “Duração: 5s” ou “10s”. Sem marcadores, o texto ficará em uma cena para divisão manual. Importação local, sem IA, OCR, imagens ou cobrança. Até 20 MB e 100.000 caracteres. Não envie material sem autorização.</p>
  {source&&<details><summary>Conferir documento original e avisos de leitura</summary><p className="text-xs">{source.warning}</p>{source.preamble&&<p className="whitespace-pre-wrap">Introdução preservada como referência: {source.preamble}</p>}<pre className="whitespace-pre-wrap text-xs max-h-64 overflow-auto">{source.text}</pre></details>}
  {error&&<p role="alert" className="text-sm text-amber-400">{error}</p>}
  {board&&<>
   <p role="status">{board.scenes.length} cenas · {total}s{film?' · '+film.status:''}{dirty?' · revisão não salva':''}{film?.progress?' · '+film.progress:''}</p>
   {film&&<section aria-label="Revisões do vídeo sequencial" className="border rounded p-3 space-y-2">
    <p>Crie uma revisão independente sem alterar o vídeo atual ou o curso. Copia somente mídias prontas compatíveis; não gera mídias, não usa IA e não herda aprovações. Ao editar e salvar, apenas as mídias afetadas deixam de ser reaproveitadas. Confira o orçamento antes de gerar.</p>
    <Button disabled={busy||dirty||['generating','planning','unknown'].includes(film.status)} onClick={copyRevision}>Criar cópia de revisão — sem gerar mídias</Button>
    {Number.isInteger(film.readyMediaCount)&&<p role="status">{film.readyMediaCount} mídias prontas preservadas na versão salva.</p>}
    {film.revisionOfFilmId&&<><p>Cópia de: {film.revisionOfTitle}. O original permanece intacto.</p><p>{film.reuseNotice}</p><p role="status">{film.reusedMediaCount||0} mídias reaproveitadas compatíveis com esta revisão salva.</p></>}
   </section>}
   <fieldset disabled={locked} className="space-y-3">
    <label>Título do vídeo<input aria-label="Título do vídeo sequencial" className={input} value={board.title} maxLength={160} onChange={e=>change({title:e.target.value})}/></label>
    {board.scenes.map((s,i)=><section key={i} aria-label={'Cena sequencial '+(i+1)} className="rounded border p-3 space-y-2">
     <div className="flex flex-wrap gap-2 items-center"><strong>Cena {i+1}</strong><Button disabled={locked||i===0} onClick={()=>move(i,-1)}>Subir cena {i+1}</Button><Button disabled={locked||i===board.scenes.length-1} onClick={()=>move(i,1)}>Descer cena {i+1}</Button><Button disabled={locked||board.scenes.length<=2} onClick={()=>change({scenes:board.scenes.filter((_,j)=>j!==i)})}>Remover cena {i+1}</Button></div>
     <label>Título<input aria-label={'Título sequencial '+(i+1)} className={input} value={s.title} maxLength={100} onChange={e=>sceneChange(i,{title:e.target.value})}/></label>
     <label>Descrição visual<textarea aria-label={'Visual sequencial '+(i+1)} className={input+' min-h-[100px]'} value={s.visual} onChange={e=>sceneChange(i,{visual:e.target.value})}/></label><p className="text-xs">{s.visual.length}/1000 caracteres. Revise textos longos; não serão truncados.</p>
     <label>Duração<select aria-label={'Duração sequencial '+(i+1)} className={input} value={s.duration} onChange={e=>sceneChange(i,{duration:Number(e.target.value)})}><option value={5}>5 segundos</option><option value={10}>10 segundos</option></select></label>
     <label>Fala exata (opcional se narração desligada)<textarea aria-label={'Fala sequencial '+(i+1)} className={input} value={s.narration} onChange={e=>sceneChange(i,{narration:e.target.value})}/></label><p className="text-xs">Para voz, até {s.duration===5?55:110} caracteres. Se o áudio medido não couber, o vídeo da cena não será solicitado; a fala será preservada para revisão.</p>
    </section>)}
    <Button disabled={locked||board.scenes.length>=30} onClick={()=>change({scenes:[...board.scenes,blank()]})}>Adicionar cena</Button>
    <label className="flex gap-2"><input type="checkbox" checked={board.narrationEnabled} onChange={e=>change({narrationEnabled:e.target.checked})}/>Adicionar narração ElevenLabs em PT-BR — custo separado</label>
    {board.narrationEnabled&&<><Button disabled={locked} onClick={()=>act(async()=>{const d=await sequenceRequest('/runway/voices');setVoices(d.voices||[]);return d})}>Carregar vozes — sem síntese</Button><label>Voz do narrador<select aria-label="Voz do vídeo sequencial" className={input} value={board.narratorVoice} onChange={e=>change({narratorVoice:e.target.value})}><option value="">Selecione voz brasileira</option>{voices.filter(v=>v.brazilian).map(v=><option key={v.id} value={v.id}>{v.name}</option>)}</select></label></>}
    <label className="flex gap-2"><input type="checkbox" checked={board.music} onChange={e=>change({music:e.target.checked})}/>Trilha instrumental única — custo separado</label>
    {board.music&&<label>Descrição da trilha<textarea aria-label="Trilha do vídeo sequencial" className={input} value={board.musicPrompt} maxLength={800} onChange={e=>change({musicPrompt:e.target.value})}/></label>}
    <label className="flex gap-2"><input aria-label="Revisar cenas importadas" type="checkbox" checked={reviewed} onChange={e=>setReviewed(e.target.checked)}/>Revisei o documento, a divisão, a ordem, as falas e os limites das cenas.</label>
    <Button disabled={locked||!reviewed||!dirty||board.scenes.length<2||!projectId} onClick={save}>Salvar roteiro revisado — sem gerar</Button>
   </fieldset>
   {film?.error&&<p role="alert">{film.error}</p>}
   {film?.status==='unknown'&&config?.creditReconciliation&&<section aria-label="Reconciliação administrativa de saldo" className="border border-amber-600 rounded p-3 space-y-3">
    <p>Somente para recusa legada comprovada no histórico Runway: HTTP 400, mensagem de saldo insuficiente e nenhuma tarefa aceita. Não use em timeout, tarefa pendente ou resultado desconhecido. Não libera gerações automaticamente.</p>
    <label>ID da requisição recusada no Runway<input aria-label="ID da recusa Runway" className={input} value={receiptId} onChange={e=>{setReceiptId(e.target.value);setReceiptConsent(false)}}/></label>
    <label className="flex gap-2"><input aria-label="Conferir recusa sem tarefa" type="checkbox" checked={receiptConsent} onChange={e=>setReceiptConsent(e.target.checked)}/>Conferi no painel Runway a recusa por saldo insuficiente, sem tarefa aceita, para esta etapa. Não estou liberando um envio de resultado desconhecido.</label>
    {Object.entries(film.operations||{}).filter(([k,o])=>k.startsWith('video_')&&o.status==='unknown'&&!o.taskId).map(([k])=><Button key={k} disabled={busy||!receiptConsent||!/^[-a-fA-F0-9]{36}$/.test(receiptId)} onClick={()=>act(()=>sequenceRequest('/films/'+film.id+'/reconcile-credit-rejection','POST',{revision:film.revision,operation:k,requestId:receiptId,verifiedNoTask:receiptConsent}))}>Registrar recusa de {k} — sem gerar</Button>)}
   </section>}
   {film?.recoveryBudget&&<p role="status">Teto original: US$ {film.recoveryBudget.totalCeilingUsd.toFixed(2)}. Mídias preservadas contabilizadas: US$ {film.recoveryBudget.consumedUsd.toFixed(2)}. Limite restante máximo: US$ {film.recoveryBudget.remainingCeilingUsd.toFixed(2)}. Reaprovar não amplia o teto original.</p>}
   {film&&!dirty&&<><label className="flex gap-2"><input aria-label="Aprovar revisão das cenas" type="checkbox" disabled={locked} checked={storyConsent} onChange={e=>setStoryConsent(e.target.checked)}/>Aprovo esta versão das cenas.</label><Button disabled={locked||!storyConsent} onClick={()=>act(()=>sequenceRequest('/films/'+film.id+'/approve-storyboard','POST',{revision:film.revision}))}>Aprovar cenas e consultar orçamento — sem gerar</Button>
    {film.quote&&<FilmBudget key={film.quote.id} maxCeilingUsd={film.recoveryBudget?.remainingCeilingUsd??1000} quote={film.quote} locked={locked} request={sequenceRequest} budgetConsent={budgetConsent} setBudgetConsent={setBudgetConsent} inputClass={input} onApprove={ceilingUsd=>act(()=>sequenceRequest('/films/'+film.id+'/approve-budget','POST',{revision:film.revision,quoteId:film.quote.id,ceilingUsd,consent:budgetConsent}))}/>}
    <Button data-testid="generate-runway-sequence" disabled={locked||film.status!=='budget_approved'||!config?.runway||!config?.mediaTools||(board.narrationEnabled&&(!config?.narration||!board.narratorVoice))} onClick={()=>act(()=>sequenceRequest('/films/'+film.id+'/generate','POST',{revision:film.revision}))}>Gerar cenas aprovadas e montar vídeo único</Button>
    <Button disabled={busy} onClick={()=>act(()=>sequenceRequest('/films/'+film.id))}>Atualizar produção — sem nova geração</Button>
    {film.status==='failed'&&<Button disabled={busy} onClick={()=>act(()=>sequenceRequest('/films/'+film.id+'/prepare-recovery','POST',{revision:film.revision}))}>Preparar retomada e novo orçamento — sem gerar</Button>}
    {film.status==='completed'&&film.videoUrl&&<><video controls preload="none" src={getApiUrl()+film.videoUrl} className="w-full"/><a className="underline" target="_blank" rel="noreferrer" href={getApiUrl()+film.videoUrl}>Abrir MP4 único</a></>}
   </>}
   {film&&<Button disabled={busy} onClick={()=>{if(dirty&&!window.confirm('Descartar somente as alterações locais não salvas? O roteiro salvo será preservado.'))return;setFilm(null);setBoard(null);setSource(null);requestId.current=null;setDirty(false);setReviewed(false)}}>Preparar outro roteiro</Button>}
  </>}
  <section className="space-y-2 border-t pt-3"><h4>Roteiros sequenciais salvos neste projeto</h4>{history.map(h=><Button key={h.id} disabled={busy||dirty} onClick={()=>act(()=>sequenceRequest('/films/'+h.id))}>{h.board?.title} · {h.status}</Button>)}</section>
  <p className="text-xs">Somente o botão final gera mídias, após aprovar roteiro e orçamento em reais. Editar invalida aprovações. Não há repetição automática de chamadas pagas; resultados prontos são preservados. Fechar a janela não cancela uma produção já autorizada. Nenhuma cena é inserida automaticamente no curso original.</p>
 </section>;
}
