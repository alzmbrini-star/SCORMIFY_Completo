import React,{useEffect,useState} from 'react';
import axios from 'axios';
import {getApiUrl} from '../utils/apiUrl';
import {Button} from './ui/button';
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription} from './ui/dialog';
import QuizPlayer from './quiz/QuizPlayer';
import ScenarioPlayer from './scenario/ScenarioPlayer';

const labels={quiz:'Quiz tradicional',interactive_assessment:'Avaliação com imagens',scenario:'Cenário de decisão'};
const brl=n=>Number(n||0).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
const field='w-full rounded border bg-background p-2 text-foreground';
const detail=err=>typeof err.response?.data?.detail==='string'?err.response.data.detail:'Não foi possível concluir. Atualize a prévia antes de tentar novamente.';

export default function PptFinalAssessments({projectId,onClose,onApplied}){
 const api=getApiUrl()+'/api/projects/'+projectId+'/ppt-assessments';
 const [source,setSource]=useState(null),[draft,setDraft]=useState(null),[rows,setRows]=useState([]),[history,setHistory]=useState([]);
 const [options,setOptions]=useState({mode:'extract',quizCount:3,imageCount:3,scenarioCount:1,pages:[],adaptiveMode:false,readImages:false});
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[dirty,setDirty]=useState(false),[approved,setApproved]=useState(false),[rights,setRights]=useState(false),[review,setReview]=useState(false),[preview,setPreview]=useState(null);
 function accept(value){setDraft(value);setRows(value.rows||[]);setDirty(false);setReview(false);setPreview(null);}
 useEffect(()=>{let alive=true;axios.get(api).then(r=>{if(!alive)return;setSource(r.data.source);setHistory(r.data.drafts||[]);setOptions(o=>({...o,pages:r.data.source.pages.slice(0,40).map(p=>p.number)}));}).catch(err=>{if(alive)setError(detail(err));});return()=>{alive=false;};},[api]);
 useEffect(()=>{
  if(draft?.state!=='generating')return;
  let alive=true,timer;
  const poll=async()=>{try{const r=await axios.get(api+'/'+draft.id);if(!alive)return;if(r.data.state==='generating'){setDraft(r.data);timer=setTimeout(poll,2000);}else accept(r.data);}catch(err){if(alive)setError(detail(err));}};
  timer=setTimeout(poll,2000);return()=>{alive=false;clearTimeout(timer);};
 },[api,draft?.id,draft?.state]);
 async function run(task){setBusy(true);setError('');try{await task();}catch(err){setError(detail(err));}finally{setBusy(false);}}
 const prepare=()=>run(async()=>{const r=await axios.post(api+'/quote',options);accept(r.data);setApproved(false);setRights(false);});
 const approve=()=>run(async()=>{const r=await axios.post(api+'/'+draft.id+'/approve',{approveCost:approved,maxBrl:draft.budget.maxBrl,confirmRights:rights});accept(r.data);});
 const save=()=>run(async()=>{const r=await axios.put(api+'/'+draft.id,{revision:draft.revision,rows});accept(r.data);});
 function change(index,key,value){setRows(old=>old.map((r,i)=>i===index?{...r,[key]:value}:r));setDirty(true);setReview(false);setPreview(null);}
 function imageUrl(url){return url?.startsWith('/api/')?getApiUrl()+url:url;}
 const selectPage=(n,checked)=>setOptions(o=>({...o,pages:checked?[...o.pages,n]:o.pages.filter(p=>p!==n)}));
 const selectedFormats=[options.quizCount>0&&'quiz',options.imageCount>0&&'interactive_assessment',options.scenarioCount>0&&'scenario'].filter(Boolean);
 const editable=draft?.state==='review';
 return <Dialog open onOpenChange={open=>{if(!open)onClose();}}><DialogContent className="max-w-5xl max-h-[92vh] overflow-y-auto">
  <DialogHeader><DialogTitle>Avaliações ao final do PPT</DialogTitle><DialogDescription>Extraia perguntas existentes ou crie questões com IA. Nada é acrescentado ao curso antes da revisão e de Aplicar.</DialogDescription></DialogHeader>
  <p className="text-sm">A apresentação original permanece intacta. No SlideKiln, as novas avaliações ficam após o bloco interativo completo. Fechar não cancela uma chamada já aprovada; reabra pelo menu do curso para acompanhar.</p>
  {error&&<p role="alert" className="border border-red-500 p-3 rounded">{error}</p>}
  {!source?<p role="status">Lendo fonte disponível, sem chamar IA…</p>:<>
   <details className="border rounded p-3"><summary>Fonte: {source.pages.length} slides disponíveis · {options.pages.length} selecionados</summary>
    <p className="text-sm">Até 40 slides por prévia; para imagens sem texto, até 12 por chamada. Slides sem texto serão lidos visualmente apenas após aprovação da IA.</p>
    {(source.warnings||[]).map((w,i)=><p key={i} className="text-sm">{w}</p>)}
    <div className="max-h-48 overflow-y-auto space-y-2 my-3">{source.pages.map(p=><label key={p.number} className="flex gap-2 text-sm"><input type="checkbox" checked={options.pages.includes(p.number)} disabled={busy||draft?.state==='generating'||(!options.pages.includes(p.number)&&options.pages.length>=40)} onChange={e=>selectPage(p.number,e.target.checked)}/>Slide {p.number}: {(p.text||p.notes||'Leitura visual necessária').slice(0,130)}</label>)}</div>
    <label className="block text-sm">Fonte incompleta? Envie o PPTX original somente para leitura (até 32 MB; sem reconversão).<input type="file" accept=".pptx" disabled={busy||draft?.state==='generating'} onChange={e=>{const f=e.target.files?.[0];e.target.value='';if(!f)return;run(async()=>{const data=new FormData();data.append('file',f);const r=await axios.post(api+'/source',data);setSource(r.data);setOptions(o=>({...o,pages:r.data.pages.slice(0,40).map(p=>p.number)}));});}}/></label>
   </details>
   <section className="border rounded p-3 space-y-3" aria-label="Configuração das avaliações finais">
    <label className="block">Como preparar<select className={field} value={options.mode} disabled={busy||draft?.state==='generating'} onChange={e=>setOptions(o=>({...o,mode:e.target.value}))}><option value="extract">Extrair perguntas existentes — sem IA</option><option value="generate">Gerar questões contextualizadas com IA</option></select></label>
    <p className="text-sm">A extração reconhece enunciados, alternativas A), B)… e gabaritos explícitos. Não inventa respostas ausentes. Cenários extraídos usam a pergunta e o contexto revisados; a IA pode criar situações novas.</p>
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">{[['quizCount','Quiz tradicional',10],['imageCount','Avaliação com imagens',10],['scenarioCount','Cenários de decisão',2]].map(([key,label,max])=><label key={key}>{label}<select aria-label={label} className={field} value={options[key]} disabled={busy||draft?.state==='generating'} onChange={e=>setOptions(o=>({...o,[key]:Number(e.target.value)}))}>{Array.from({length:max+1},(_,n)=><option key={n} value={n}>{n===0?'Não incluir':n+(key==='scenarioCount'?' cenário(s)':' questão(ões)')}</option>)}</select></label>)}</div>
    <label className="flex gap-2"><input type="checkbox" checked={options.adaptiveMode} disabled={busy||draft?.state==='generating'} onChange={e=>setOptions(o=>({...o,adaptiveMode:e.target.checked}))}/>Modo adaptativo nos quizzes e avaliações com imagens</label>
    {options.mode==='generate'&&<label className="flex gap-2"><input type="checkbox" checked={options.readImages} disabled={busy||draft?.state==='generating'} onChange={e=>setOptions(o=>({...o,readImages:e.target.checked}))}/>Ler também imagens e gráficos dos slides com texto (até 12 imagens por chamada; custo incluído no orçamento).</label>}
    <p className="text-sm">Ilustrações: imagens do próprio PPT, selecionáveis na revisão. Não gera nem cobra novas imagens. Limite de 16 questões/decisões por prévia.</p>
    <Button disabled={busy||draft?.state==='generating'||!options.pages.length||!selectedFormats.length} onClick={prepare}>{options.mode==='extract'?'Preparar extração — R$ 0,00':'Preparar orçamento — ainda não chama IA'}</Button>
   </section>
  </>}
  {!!history.length&&<label>Retomar uma prévia salva<select aria-label="Retomar prévia salva" className={field} value="" disabled={busy} onChange={e=>{if(!e.target.value)return;run(async()=>{const r=await axios.get(api+'/'+e.target.value);accept(r.data);});}}><option value="">Escolha uma prévia…</option>{history.map(d=><option key={d.id} value={d.id}>{d.mode==='extract'?'Extração':'IA'} · {d.state} · {d.updatedAt?.slice(0,16)}</option>)}</select></label>}
  {draft?.state==='awaiting_approval'&&<section className="border border-amber-500 rounded p-4 space-y-3" aria-label="Aprovação de custos">
   <h3>Orçamento antes da IA</h3><p>Limite estimado: <strong>{brl(draft.budget.maxBrl)}</strong> · referência US$ {Number(draft.budget.maxUsd).toFixed(2)}</p>
   <p>US$ 1 = {brl(draft.budget.exchange.rate)} · {draft.budget.exchange.asOfDate} · Banco Central</p>
   <p className="text-sm">{draft.budget.notice}</p><p className="text-sm">Aprovação válida até {new Date(draft.expiresAt).toLocaleString('pt-BR')}.</p>
   <p className="text-sm">Modelo {draft.budget.pricing.model} · tabela consultada em {draft.budget.pricing.checkedAt}</p>
   <label className="flex gap-2"><input type="checkbox" checked={rights} onChange={e=>setRights(e.target.checked)}/>Tenho direito de enviar o conteúdo selecionado à OpenAI.</label>
   <label className="flex gap-2"><input type="checkbox" checked={approved} onChange={e=>setApproved(e.target.checked)}/>Aprovo esta chamada e o limite em reais acima.</label>
   <Button disabled={busy||!approved||!rights} onClick={approve}>Aprovar custo e gerar prévia</Button>
  </section>}
  {draft?.state==='generating'&&<p role="status">Preparando a prévia aprovada. Não clique em gerar novamente. Fechar não cancela a chamada.</p>}
  {draft?.state==='attention'&&<p role="alert">{draft.message}</p>}
  {(draft?.warnings||[]).map((w,i)=><p role="status" key={i} className="text-sm text-amber-500">{w}</p>)}
  {(editable||draft?.state==='applied')&&<section className="space-y-4" aria-label="Prévia editável das avaliações">
   <h3>Revisão · {rows.length} itens · {draft.state==='applied'?'já aplicados':'ainda não aplicados ao curso'}</h3>
   {rows.map((row,index)=><article key={row.id} className="border rounded p-3 space-y-2">
    <div className="grid sm:grid-cols-2 gap-3"><label>Formato<select className={field} value={row.format} disabled={!editable||busy} onChange={e=>change(index,'format',e.target.value)}>{Object.entries(labels).filter(([key])=>draft.options[{quiz:'quizCount',interactive_assessment:'imageCount',scenario:'scenarioCount'}[key]]>0).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
    <label>Slide de referência<select className={field} value={row.sourcePage} disabled={!editable||busy} onChange={e=>change(index,'sourcePage',Number(e.target.value))}>{draft.sourcePages.map(p=><option key={p.number} value={p.number}>Slide {p.number}</option>)}</select></label></div>
    {row.format==='scenario'&&<label className="block">Contexto / situação<textarea aria-label={'Contexto '+(index+1)} className={field} rows={3} value={row.context||''} disabled={!editable||busy} onChange={e=>change(index,'context',e.target.value)}/></label>}
    <label className="block">{row.format==='scenario'?'Decisão a tomar':'Enunciado'}<textarea aria-label={'Enunciado '+(index+1)} className={field} rows={2} value={row.prompt} disabled={!editable||busy} onChange={e=>change(index,'prompt',e.target.value)}/></label>
    {row.options.map((value,n)=><div key={n}><label className="flex items-center gap-2">{String.fromCharCode(65+n)}<input aria-label={'Alternativa '+(n+1)+' da questão '+(index+1)} className={field} value={value} disabled={!editable||busy} onChange={e=>change(index,'options',row.options.map((s,j)=>j===n?e.target.value:s))}/></label>{row.format==='scenario'&&<label className="block mt-1 text-sm">Consequência desta escolha<textarea className={field} rows={2} value={row.consequences?.[n]||''} disabled={!editable||busy} onChange={e=>change(index,'consequences',row.options.map((_,j)=>j===n?e.target.value:(row.consequences?.[j]||'')))}/></label>}</div>)}
    <div className="grid sm:grid-cols-2 gap-3"><label>Gabarito<select aria-label={'Gabarito '+(index+1)} className={field} value={row.correctIndex??''} disabled={!editable||busy} onChange={e=>change(index,'correctIndex',e.target.value===''?null:Number(e.target.value))}><option value="">Não identificado — revise</option>{row.options.map((_,n)=><option key={n} value={n}>{String.fromCharCode(65+n)}</option>)}</select></label>
    <label>Dificuldade<select className={field} value={row.difficulty} disabled={!editable||busy} onChange={e=>change(index,'difficulty',Number(e.target.value))}><option value={1}>Básica</option><option value={2}>Intermediária</option><option value={3}>Avançada</option></select></label></div>
    <label className="block">Explicação / consequência<textarea className={field} rows={2} value={row.explanation||''} disabled={!editable||busy} onChange={e=>change(index,'explanation',e.target.value)}/></label>
    <label className="block">Imagem de apoio<select className={field} value={row.imageUrl||''} disabled={!editable||busy} onChange={e=>change(index,'imageUrl',e.target.value)}><option value="">Sem imagem — obrigatória na avaliação com imagens</option>{draft.sourcePages.filter(p=>p.imageUrl).map(p=><option key={p.number} value={p.imageUrl}>Imagem do slide {p.number}</option>)}</select></label>
    {row.imageUrl&&<img src={imageUrl(row.imageUrl)} alt={row.imageAlt||'Imagem de apoio selecionada'} className="max-h-48 max-w-full object-contain rounded"/>}
    <label className="block">Texto alternativo da imagem<input className={field} value={row.imageAlt||''} disabled={!editable||busy} onChange={e=>change(index,'imageAlt',e.target.value)}/></label>
    {editable&&<Button variant="outline" disabled={busy} onClick={()=>{setRows(old=>old.filter((_,i)=>i!==index));setDirty(true);setReview(false);setPreview(null);}}>Remover este item da prévia</Button>}
   </article>)}
   {editable&&<div className="flex flex-wrap gap-2"><Button disabled={busy||rows.length>=16} variant="outline" onClick={()=>{setRows(old=>[...old,{id:crypto.randomUUID(),format:rows[0]?.format||Object.keys(labels).find(k=>draft.options[{quiz:'quizCount',interactive_assessment:'imageCount',scenario:'scenarioCount'}[k]]>0),sourcePage:draft.sourcePages[0].number,prompt:'',options:['',''],correctIndex:null,context:'',explanation:'',difficulty:2,imageUrl:'',imageAlt:''}]);setDirty(true);setReview(false);}}>Adicionar questão manualmente</Button><Button disabled={busy||!dirty} onClick={save}>Salvar revisão da prévia</Button></div>}
   <Button disabled={busy||dirty||!rows.length} variant="outline" onClick={()=>run(async()=>{const r=await axios.get(api+'/'+draft.id+'/preview');setPreview(r.data);})}>Testar prévia como aluno</Button>
   {preview&&preview.slides.map(slide=>{const element=slide.elements[0];return <section key={slide.id} className="border rounded p-2"><h4>{slide.title}</h4><div className="h-[500px] max-h-[65vh] overflow-auto">{element.type==='quiz'?<QuizPlayer quizConfig={element.quizConfig} questions={preview.questions.filter(q=>element.quizConfig.questionIds.includes(q.id))} embedded onComplete={()=>{}}/>:element.type==='scenario'?<ScenarioPlayer scenarioData={element.scenarioData}/>:<iframe title={slide.title} className="w-full h-full border-0" sandbox="allow-scripts" srcDoc={element.htmlContent}/>}</div></section>;})}
   {editable&&<div className="border border-emerald-500 rounded p-3 space-y-3"><label className="flex gap-2"><input type="checkbox" checked={review} disabled={dirty||busy} onChange={e=>setReview(e.target.checked)}/>Revisei enunciados, gabaritos, imagens e consequências desta versão.</label><p className="text-sm">Aplicar acrescenta novos slides ao final. Não substitui os slides, perguntas, notas, imagens ou interações anteriores.</p><Button disabled={busy||dirty||!review||!rows.length} onClick={()=>run(async()=>{await axios.post(api+'/'+draft.id+'/apply',{revision:draft.revision,confirmReview:review});onApplied(projectId);})}>Aplicar avaliações ao final do curso</Button></div>}
   {draft?.state==='applied'&&<p role="status">Esta prévia já foi aplicada; não será duplicada.</p>}
  </section>}
  <Button variant="outline" onClick={onClose}>Fechar sem aplicar</Button>
 </DialogContent></Dialog>;
}
