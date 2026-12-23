import React,{useRef,useState,useEffect} from 'react';
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription} from './ui/dialog';
import {Button} from './ui/button';
import {getApiUrl} from '../utils/apiUrl';
import {authHeaders} from '../contexts/AuthContext';
import {resolveAssetUrls} from '../utils/htmlUtils';

const layouts=[['auto','Variado automático','Alterna composições compatíveis.'],['split','Texto à esquerda','Explicação à esquerda; imagem à direita.'],['visual','Imagem à esquerda','Destaque visual antes da explicação.'],['banner','Banner superior','Imagem no topo; texto abaixo.'],['cards','Cartões','Tópicos em cartões lado a lado.'],['cover','Capa com imagem','Imagem ao fundo; painel de leitura.'],['reading','Leitura centralizada','Coluna limpa e imagem de apoio.']];
const astryxLayouts=[
 ['astryx-editorial','Capa editorial','Título em destaque e painel de leitura.'],
 ['astryx-diagram','Explicação com diagrama','Lista numerada de três passos em sequência.'],
 ['astryx-comparison','Comparação em cartões','Dois itens ou duas citações lado a lado.'],
];
const layoutNames=Object.fromEntries([...layouts,...astryxLayouts].map(([id,name])=>[id,name]));
const gradientNames={suggested:'Usar cor sugerida',oceano:'Verde-petróleo',safira:'Azul-safira',iris:'Violeta-íris',original:'Fundo original'};
const intensityNames={soft:'Suave',visible:'Mais visível'};
async function request(path,body){
 const response=await fetch(getApiUrl()+'/api/'+path,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify(body)});
 const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Não foi possível revisar o layout.');return data;
}
export function SlideLayoutButton(props){
 const [open,setOpen]=useState(false);
 return <><Button type="button" variant="outline" disabled={props.disabled} onClick={()=>setOpen(true)}>Layouts dos slides · prévia</Button>{open&&<SlideLayoutDialog {...props} onClose={()=>setOpen(false)}/>}</>;
}
export default function SlideLayoutDialog({projectId,sessionId,currentSlideId,beforePreview,onSaved,onClose}){
 const [layout,setLayout]=useState('auto'),[scope,setScope]=useState(currentSlideId==null?'all':'one'),[review,setReview]=useState(null),[consent,setConsent]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [gradient,setGradient]=useState('suggested'),[intensity,setIntensity]=useState('soft');
 const saved=useRef(false),alive=useRef(true);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const change=fn=>{fn();setReview(null);setConsent(false);setError('');};
 const isGradient=Boolean(projectId)&&layout==='gradient';
 const body={...(isGradient?{gradient,intensity}:{layout}),slideIds:scope==='one'&&currentSlideId!=null?[String(currentSlideId)]:[]};
 const astryx=isGradient||astryxLayouts.some(([id])=>id===layout);
 const path=projectId?'projects/'+encodeURIComponent(projectId):'agent/sessions/'+encodeURIComponent(sessionId);
 const featurePath=path+(isGradient?'/astryx-gradients':'/slide-layouts');
 const canConfirm=Boolean(review?.eligible)&&(!isGradient||review.changed>0);
 const prepare=async(index=0)=>{
  setBusy(true);setError('');setConsent(false);
  try{if(projectId&&!astryx&&!saved.current){await beforePreview?.();saved.current=true;}
   const data=await request(featurePath+'/preview',{...body,previewIndex:index});if(alive.current)setReview(data);
  }catch(e){if(alive.current){setError(e.message);setReview(null);}}finally{if(alive.current)setBusy(false);}
 };
 const apply=async()=>{
  if(!consent||!canConfirm||busy)return;setBusy(true);setError('');
  try{const data=await request(featurePath+'/apply',{...body,fingerprint:review.fingerprint,confirm:true});await onSaved?.(data);onClose();}
  catch(e){if(alive.current){setError(e.message);setReview(null);setConsent(false);}}finally{if(alive.current)setBusy(false);}
 };
 const eligible=review?.rows?.filter(r=>r.eligible)||[];
 const options=list=>list.map(([id,name,description])=><button type="button" key={id} aria-pressed={layout===id} onClick={()=>change(()=>setLayout(id))} className={'text-left border rounded-xl p-3 '+(layout===id?'border-cyan-400 bg-cyan-950/50':'border-slate-600')}><strong className="block text-sm">{name}</strong><span className="block text-xs text-slate-300 mt-1">{description}</span></button>);
 return <Dialog open onOpenChange={v=>{if(!v&&!busy)onClose();}}><DialogContent className="!max-w-[1440px] w-[96vw] max-h-[94vh] overflow-y-auto">
  <DialogHeader><DialogTitle>Layout dos slides</DialogTitle><DialogDescription>Organize o conteúdo sem recriar textos ou imagens. Quizzes, avaliações e cenários ficam protegidos.</DialogDescription></DialogHeader>
  <div className="grid lg:grid-cols-[300px_minmax(0,1fr)] gap-5 min-w-0">
   <fieldset disabled={busy} className="space-y-4 min-w-0"><legend className="font-semibold">Composição visual</legend>
    <section className="space-y-2" aria-label="Composições Astryx"><h3 className="text-sm font-semibold text-cyan-300">Astryx</h3>
     <div className="grid grid-cols-2 lg:grid-cols-1 gap-2">{options(astryxLayouts)}</div>
     {projectId&&options([['gradient','Degradês escuros','Fundo com cor, textos claros e cartões sólidos, sem trocar a composição.']])}
    </section>
    <details open={!astryx} className="space-y-2">
     <summary className="cursor-pointer text-sm font-semibold">Outras composições</summary>
     <div className="grid grid-cols-2 lg:grid-cols-1 gap-2">{options(layouts)}</div>
    </details>
    <label className="block text-sm">Aplicar em<select aria-label="Alcance do layout" className="block w-full p-2 rounded border bg-slate-950 mt-1" value={scope} onChange={e=>change(()=>setScope(e.target.value))}><option value="one" disabled={currentSlideId==null}>Somente o slide selecionado</option><option value="all">Todos os slides compatíveis</option></select></label>
    {isGradient&&<>
     <label className="block text-sm">Fundo Astryx<select aria-label="Fundo Astryx" className="block w-full p-2 rounded border bg-slate-950 mt-1" value={gradient} onChange={e=>change(()=>setGradient(e.target.value))}>{Object.entries(gradientNames).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
     {gradient!=='original'&&<label className="block text-sm">Intensidade do degradê<select aria-label="Intensidade do degradê" className="block w-full p-2 rounded border bg-slate-950 mt-1" value={intensity} onChange={e=>change(()=>setIntensity(e.target.value))}>{Object.entries(intensityNames).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>}
     <p className="text-xs text-slate-300">{gradient==='original'?'Remove só a camada de degradê Astryx e volta ao fundo anterior.':'Suave é mais discreto. Mais visível destaca a cor de fundo sem clarear toda a tela. Os cartões existentes ficam sólidos.'}</p>
    </>}
    {!isGradient&&<p className="text-xs text-slate-300">{astryx?'Preserva as imagens e os tempos. A capa editorial usa um título com tipografia própria. Textos longos podem precisar de rolagem.':'Layout não troca tema, fontes ou tempos. Capa pode recortar a imagem na apresentação; mantém o arquivo original. Textos longos podem precisar de rolagem.'}</p>}
    <p className="text-xs text-amber-300">{projectId?(astryx?'A prévia Astryx usa a versão salva. Se tiver edições pendentes, salve-as antes de continuar. Nada é alterado até confirmar.':'Preparar salva suas edições atuais. O layout só muda após a confirmação.'):'Prévia com o texto do Storyboard, sem gerar mídias. A confirmação guarda as escolhas para um curso novo; geração e aprovação dos custos continuam separadas.'}</p>
    <Button type="button" disabled={scope==='one'&&currentSlideId==null} onClick={()=>prepare()}>{busy?'Preparando…':projectId&&!astryx&&!saved.current?'Salvar edições e preparar prévia':'Preparar prévia — sem aplicar'}</Button>
   </fieldset>
   <section className="min-w-0 space-y-3" aria-label="Revisão do layout">
    {review?<><p className="text-sm"><strong>{review.eligible} slide(s) compatível(is)</strong> · {review.rows.length-review.eligible} protegido(s), sem alteração.</p>
     {isGradient&&<p className="text-sm text-slate-300">{review.changed>0?`${review.changed} slide(s) terão o fundo atualizado se você confirmar.`:'Nenhuma alteração de fundo com estas opções.'}</p>}
     {!!eligible.length&&<label className="block text-sm">Slide da prévia<select aria-label="Slide da prévia de layout" disabled={busy} value={review.previewIndex} onChange={e=>prepare(Number(e.target.value))} className="block w-full p-2 border rounded bg-slate-950 mt-1">{eligible.map((r,i)=><option key={r.id} value={i}>Slide {r.slide} · {r.title}</option>)}</select></label>}
     {review.html&&<iframe title="Prévia do layout — sem aplicar" sandbox="allow-scripts" srcDoc={resolveAssetUrls(review.html)} className="w-full h-[560px] border rounded-xl bg-white"/>}
     <details className="text-sm border rounded-lg p-3"><summary>Compatibilidade e preservação por slide</summary><ul className="space-y-2 mt-3">{review.rows.map(r=><li key={r.id}>Slide {r.slide} · {r.title}: {r.eligible?(isGradient?`✓ ${gradientNames[r.gradient]}${r.gradient==='original'?'':` · ${intensityNames[r.intensity]}`}${r.changed?'':' (já está assim)'}`:'✓ '+(layoutNames[r.resolved]||r.resolved)):'Preservado'} — {r.reason}</li>)}</ul></details>
    </>:<div className="h-[380px] border border-dashed rounded-xl flex items-center justify-center p-8 text-slate-300 text-center">Escolha a composição e o alcance para revisar. Nada será aplicado automaticamente.</div>}
    <p className="text-xs text-slate-300">{isGradient?'Só em lições Astryx editáveis. Textos, imagens, animações e atividades são preservados. Não gera mídias nem consome créditos.':astryx?`Use apenas em lições Astryx editáveis.${sessionId?' Selecione o design Astryx na configuração do Agente antes de revisar.':''} O diagrama e os cartões só usam estruturas que já existem no texto. Slides incompatíveis não mudam.`:'Compatível com lições Astryx e elementos de texto/HTML estático simples com até uma imagem. Sem imagem, mantém a composição textual; não gera ilustrações. Não separa texto de imagens de PPT/Gamma nem converte HTML complexo. Revise a composição e as animações antes de confirmar.'}</p>
   </section>
  </div>
  {error&&<p role="alert" className="text-red-400">{error}</p>}
  <label className="flex gap-2 items-start text-sm"><input type="checkbox" aria-label={isGradient?'Confirmar revisão dos degradês':'Confirmar revisão dos layouts'} disabled={busy||!canConfirm} checked={consent} onChange={e=>setConsent(e.target.checked)}/>{isGradient?'Revisei os slides compatíveis e aprovo somente o ajuste de fundo e dos cartões.':'Revisei os slides compatíveis e aprovo somente a mudança de composição.'}</label>
  <div className="flex justify-end gap-2"><Button variant="outline" disabled={busy} onClick={onClose}>Cancelar sem aplicar</Button><Button disabled={busy||!consent||!canConfirm} onClick={apply}>{isGradient?'Confirmar e aplicar fundo Astryx':projectId?'Confirmar e aplicar layout':'Confirmar layouts para o novo curso'}</Button></div>
 </DialogContent></Dialog>;
}
