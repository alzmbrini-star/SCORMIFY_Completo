import React,{useEffect,useRef,useState} from 'react';
import { toast } from 'sonner';
import { Button } from '../../../components/ui/button';
import { Dialog,DialogContent,DialogDescription,DialogHeader,DialogTitle } from '../../../components/ui/dialog';
import { authHeaders } from '../../../contexts/AuthContext';
import { getApiUrl } from '../../../utils/apiUrl';
import { resolveAssetUrls } from '../../../utils/htmlUtils';

async function request(sessionId,action,body){
  const url=getApiUrl()+'/api/agent/sessions/'+encodeURIComponent(sessionId)+'/astryx-layout-suggestions/'+action;
  const response=await fetch(url,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify(body)});
  const result=await response.json().catch(()=>({}));
  if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'Não foi possível revisar os layouts Astryx.');
  return result;
}

export default function AstryxLayoutSuggestions(props){
  const [open,setOpen]=useState(false);
  return <>
    <Button type="button" variant="outline" disabled={props.disabled||!props.sessionId} onClick={()=>setOpen(true)}>
      Sugerir layouts Astryx
    </Button>
    {open&&<AstryxSuggestionDialog {...props} onClose={()=>setOpen(false)}/>}
  </>;
}

export function AstryxSuggestionDialog({sessionId,initialSlideId,onSaved,onClose}){
  const [review,setReview]=useState(null);
  const [checked,setChecked]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const alive=useRef(true),locked=useRef(false);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);

  async function run(action,body){
    if(locked.current)return;
    locked.current=true;
    setBusy(true);setChecked(false);setError('');
    try{
      const result=await request(sessionId,action,body);
      if(!alive.current)return;
      if(action==='confirm'){
        onSaved?.(result.config);
        toast.success(result.message);
        onClose();
      }else{
        setReview(result);
      }
    }catch(err){
      if(alive.current){setError(err.message);setReview(null);}
    }finally{
      locked.current=false;
      if(alive.current)setBusy(false);
    }
  }
  const editable=review?.rows.filter(row=>row.options.length>0)||[];
  const selected=editable.find(row=>row.id===review?.slideId);
  const labels=Object.fromEntries((review?.catalog||[]).map(item=>[item.id,item.name]));
  const gradientLabels=Object.fromEntries((review?.gradientCatalog||[]).map(item=>[item.id,item.name]));
  const intensityCatalog=review?.intensityCatalog||[];
  const intensityLabels=Object.fromEntries(intensityCatalog.map(item=>[item.id,item.name]));
  const hasGradient=editable.some(row=>row.gradient);
  const choiceName=id=>labels[id]||'Manter composição original';
  const backgroundName=row=>row.gradient
    ? [gradientLabels[row.gradient],intensityLabels[row.intensity]].filter(Boolean).join(' · ')
    : 'Fundo original';
  const changedPreview=(slideId,choices=review.choices,gradients=review.gradients,intensities=review.intensities)=>
    run('preview',{revision:review.revision,slideId,choices,gradients,intensities});
  const allBackgrounds=value=>changedPreview(selected.id,review.choices,Object.fromEntries(
    editable.map(row=>[row.id,value==='suggested'?row.suggestedGradient:value==='none'?null:value])));
  const allIntensities=value=>changedPreview(selected.id,review.choices,review.gradients,Object.fromEntries(
    editable.map(row=>[row.id,row.gradient?value:'soft'])));
  const confirm=()=>{
    if(!checked||!review?.canConfirm)return;
    return run('confirm',{revision:review.revision,fingerprint:review.fingerprint,choices:review.choices,
      gradients:review.gradients,intensities:review.intensities,confirm:true});
  };

  return <Dialog open onOpenChange={v=>{if(!v&&!busy)onClose();}}>
    <DialogContent className="w-[96vw] !max-w-[1400px] max-h-[94vh] overflow-y-auto">
      <DialogHeader>
        <DialogTitle>Layouts Astryx por conteúdo</DialogTitle>
        <DialogDescription>
          Revise a composição e, se quiser, experimente o degradê escuro com cartões sólidos. Textos, atividades e mídias não mudam.
        </DialogDescription>
      </DialogHeader>
      {!review&&<div className="space-y-3">
        <p className="text-sm">Disponível com Astryx em Configurar → Tema Visual. As sugestões não usam IA adicional e não iniciam a geração do curso.</p>
        <Button type="button" disabled={busy} onClick={()=>run('preview',{slideId:initialSlideId})}>
          {busy?'Preparando…':'Preparar sugestões — sem gerar'}
        </Button>
      </div>}
      {review&&<div className="grid lg:grid-cols-[290px_minmax(0,1fr)] gap-5 min-w-0" aria-busy={busy}>
        <section className="min-w-0 space-y-4" aria-label="Editar sugestões">
          <p className="text-sm"><strong>{editable.length} de {review.rows.length} slides compatíveis.</strong> Os demais serão preservados.</p>
          {selected&&<>
            <label className="block text-sm">Slide da prévia
              <select aria-label="Slide da prévia Astryx" className="mt-1 block w-full rounded border bg-background p-2" disabled={busy}
                value={selected.id} onChange={e=>changedPreview(e.target.value)}>
                {editable.map(row=><option key={row.id} value={row.id}>{row.order} · {row.title}{row.automatic?' · mapa automático':''}</option>)}
              </select>
            </label>
            <label className="block text-sm">Composição para este slide
              <select aria-label="Composição para este slide" className="mt-1 block w-full rounded border bg-background p-2" disabled={busy}
                value={selected.choice??''} onChange={e=>changedPreview(selected.id,{...review.choices,[selected.id]:e.target.value||null})}>
                <option value="">Manter composição original</option>
                {selected.options.map(id=><option value={id} key={id}>{choiceName(id)}{id===selected.recommended?' · sugestão':''}</option>)}
              </select>
            </label>
            <p className="text-sm text-muted-foreground"><strong>Sugestão: {choiceName(selected.recommended)}.</strong> {selected.reason}</p>
            <label className="block text-sm">Fundo deste slide
              <select aria-label="Fundo deste slide" className="mt-1 block w-full rounded border bg-background p-2" disabled={busy}
                value={selected.gradient??''} onChange={e=>changedPreview(selected.id,review.choices,{...review.gradients,[selected.id]:e.target.value||null})}>
                <option value="">Manter fundo original</option>
                {review.gradientCatalog.map(item=><option value={item.id} key={item.id}>
                  {item.name}{item.id===selected.suggestedGradient?' · sugerido':''}
                </option>)}
              </select>
            </label>
            {selected.gradient&&<p className="text-xs text-muted-foreground">Modelo escuro: cor no fundo, cartões sólidos e textos claros. Em Fundo original, o tema anterior é mantido.</p>}
            {selected.gradient&&intensityCatalog.length>0&&<label className="block text-sm">Intensidade deste slide
              <select aria-label="Intensidade deste slide" className="mt-1 block w-full rounded border bg-background p-2" disabled={busy}
                value={selected.intensity||'soft'}
                onChange={e=>changedPreview(selected.id,review.choices,review.gradients,{...review.intensities,[selected.id]:e.target.value})}>
                {intensityCatalog.map(item=><option value={item.id} key={item.id}>{item.name}</option>)}
              </select>
            </label>}
            <label className="block text-sm">Fundos para todos os compatíveis
              <select aria-label="Fundos para todos os compatíveis" className="mt-1 block w-full rounded border bg-background p-2" disabled={busy}
                value="" onChange={e=>{if(e.target.value)allBackgrounds(e.target.value);}}>
                <option value="">Escolher em conjunto…</option>
                <option value="suggested">Usar a sugestão de cada slide</option>
                {review.gradientCatalog.map(item=><option value={item.id} key={item.id}>{item.name} em todos os compatíveis</option>)}
                <option value="none">Manter os fundos originais</option>
              </select>
            </label>
            {hasGradient&&intensityCatalog.length>0&&<label className="block text-sm">Intensidade para todos os degradês
              <select aria-label="Intensidade para todos os degradês" className="mt-1 block w-full rounded border bg-background p-2" disabled={busy}
                value="" onChange={e=>{if(e.target.value)allIntensities(e.target.value);}}>
                <option value="">Escolher em conjunto…</option>
                {intensityCatalog.map(item=><option value={item.id} key={item.id}>{item.name} em todos os degradês</option>)}
              </select>
            </label>}
            <p className="text-xs text-muted-foreground">A seleção em conjunto muda apenas a prévia. Você ainda pode ajustar slides individualmente antes de confirmar.</p>
          </>}
          <details className="text-sm rounded border p-3">
            <summary className="cursor-pointer font-medium">Revisar escolhas por slide</summary>
            <ol className="max-h-72 overflow-y-auto space-y-2 pt-2">
              {review.rows.map(row=><li key={row.id}>{row.order} · {row.title}{row.automatic?' · mapa automático':''}<br/>
                <span className="text-muted-foreground">{row.options.length?choiceName(row.choice)+' · '+backgroundName(row):'Preservado — '+row.reason}</span>
              </li>)}
            </ol>
          </details>
        </section>
        <section className="min-w-0 space-y-2" aria-label="Prévia da composição Astryx">
          {busy&&<p role="status" className="text-sm">Atualizando a prévia…</p>}
          {review.html?<iframe title="Prévia Astryx — sem aplicar" sandbox="allow-scripts"
            srcDoc={resolveAssetUrls(review.html)} className="w-full h-[min(530px,65vh)] min-h-[310px] rounded-xl border bg-white"/>:
            <p className="rounded-lg border border-dashed p-5 text-sm">O Storyboard não tem slides compatíveis com este fluxo.</p>}
          <p className="text-xs text-muted-foreground">Imagens ainda não geradas podem aparecer como um espaço reservado. Nenhuma mídia é criada nesta etapa.</p>
        </section>
      </div>}
      {error&&<p className="text-sm text-red-400" role="alert">{error}</p>}
      {review?.canConfirm&&<label className="flex items-start gap-2 text-sm">
        <input type="checkbox" checked={checked} disabled={busy} onChange={e=>setChecked(e.target.checked)}/>
        Revisei as composições e os fundos e quero guardar estas escolhas no rascunho.
      </label>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Fechar sem salvar</Button>
        <Button type="button" onClick={confirm} disabled={busy||!checked||!review?.canConfirm}>Confirmar escolhas</Button>
      </div>
    </DialogContent>
  </Dialog>;
}
