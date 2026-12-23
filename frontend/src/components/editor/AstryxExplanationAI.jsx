import React, {useEffect, useId, useRef, useState} from 'react';
import axios from 'axios';
import {Sparkles} from 'lucide-react';
import {Button} from '../ui/button';
import {authHeaders} from '../../contexts/AuthContext';
import {getApiUrl} from '../../utils/apiUrl';
import {trackEditorTextPreview} from '../../utils/editorTextPreviewJob';
import {cleanEditorFragment} from '../../utils/richTextSafety';

export const EXPLANATION_LIMIT = 3600;

export function explanationFromHtml(raw) {
  const fragment = document.createElement('template');
  fragment.innerHTML = cleanEditorFragment(raw, {generated:true});
  fragment.content.querySelectorAll('br').forEach(node=>node.replaceWith('\n'));
  fragment.content.querySelectorAll('p,div,h1,h2,h3,h4,h5,h6,li,blockquote,pre,tr').forEach(node=>node.append('\n'));
  fragment.content.querySelectorAll('td,th').forEach(node=>node.append(' '));
  return fragment.content.textContent.split('\n').map(line=>line.replace(/\s+/g,' ').trim()).filter(Boolean).join('\n');
}

export default function AstryxExplanationAI({active,title,topic,hasBody,onUse}) {
  const [open,setOpen] = useState(false), [instructions,setInstructions] = useState('');
  const [proposed,setProposed] = useState(null), [error,setError] = useState(null);
  const [busy,setBusy] = useState(false), [newKey,setNewKey] = useState(null);
  const receipts = useRef(new Map()), flight = useRef(false), mounted = useRef(true);
  const panelId = useId();
  const headline = title.trim(), subject = topic.trim(), guidance = instructions.trim();
  const key = JSON.stringify([headline,subject,guidance]);
  const proposal = proposed?.key===key ? proposed.text : null;
  const message = error?.key===key ? error.message : '';
  const recover = receipts.current.has(key) && newKey!==key;

  useEffect(()=>{
    mounted.current=true;
    return ()=>{mounted.current=false;};
  },[]);

  async function generate() {
    if(!headline||!active||flight.current)return;
    flight.current=true;
    setBusy(true);setError(null);setProposed(null);setNewKey(null);
    try {
      const requestId=recover?receipts.current.get(key):crypto.randomUUID();
      if(!recover)receipts.current.set(key,requestId);
      const context=[`Título do slide: ${headline}`,subject&&`Tema curto: ${subject}`,guidance&&`Orientação do autor: ${guidance}`].filter(Boolean).join('\n');
      const payload=recover?null:{
        prompt:'Escreva somente a explicação didática para um slide, em português do Brasil. Use 2 ou 3 parágrafos curtos (até 1.000 caracteres no total), com uma ideia principal e um exemplo concreto quando couber. Não repita o título. Não escreva abertura de conversa, listas de comandos, citações inventadas ou instruções para o editor.',
        context,format:'html',
      };
      const headers=authHeaders({'Content-Type':'application/json'});
      const raw=await trackEditorTextPreview(axios,`${getApiUrl()}/api/ai/text-preview-jobs`,{headers,withCredentials:!headers.Authorization},requestId,payload);
      const text=explanationFromHtml(raw);
      if(!text)throw Error('A proposta não trouxe texto utilizável. O campo atual foi mantido.');
      if(mounted.current)setProposed({key,text});
    }catch(e){
      if(mounted.current)setError({key,message:e?.message||'Não foi possível consultar a proposta.'});
    }finally{
      flight.current=false;
      if(mounted.current)setBusy(false);
    }
  }

  if(!active)return null;
  return <div className="space-y-2">
    <Button type="button" aria-expanded={open} aria-controls={panelId} size="sm" variant="outline" onClick={()=>setOpen(!open)}>
      <Sparkles aria-hidden="true" className="mr-2 h-4 w-4"/>{open?'Ocultar ajuda da IA':'Gerar com IA'}
    </Button>
    {open&&<section id={panelId} aria-label="Gerar explicação com IA" className="space-y-3 rounded-md border p-3">
      <label className="block space-y-1 text-sm">
        Orientação para a IA (opcional)
        <textarea aria-label="Orientação para a IA" value={instructions} maxLength={600} disabled={busy}
          onChange={e=>setInstructions(e.target.value)} placeholder="Ex.: Explique para iniciantes com um exemplo do trabalho."
          className="block min-h-16 w-full rounded-md border bg-background p-2 text-sm"/>
      </label>
      <p className="text-xs text-muted-foreground">{headline?'A IA usa o título, o tema e sua orientação. Só gerar um novo pedido pode consumir créditos.':'Preencha o título do slide para gerar uma explicação.'}</p>
      {busy&&<p role="status" className="text-xs">Aguardando a proposta. O pedido não será repetido automaticamente.</p>}
      {message&&<p role="alert" className="text-xs text-red-400">{message}</p>}
      {proposal!==null&&<div className="space-y-2">
        <label className="block space-y-1 text-sm">Sugestão da IA — revise antes de usar
          <textarea aria-label="Sugestão de explicação" value={proposal} onChange={e=>setProposed({key,text:e.target.value})}
            className="block min-h-28 w-full rounded-md border bg-background p-2 text-sm"/>
        </label>
        {proposal.length>EXPLANATION_LIMIT&&<p role="alert" className="text-xs">Encurte a sugestão para até {EXPLANATION_LIMIT.toLocaleString('pt-BR')} caracteres antes de usar.</p>}
        {hasBody&&<p className="text-xs text-muted-foreground">Ao usar a sugestão, você substitui somente o texto que está no campo da explicação. Nada é salvo no curso.</p>}
        <Button type="button" size="sm" disabled={!proposal.trim()||proposal.trim().length>EXPLANATION_LIMIT}
          onClick={()=>{onUse(proposal.trim());setProposed(null);setOpen(false);}}>Usar no texto da explicação</Button>
      </div>}
      {proposal===null&&<div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" disabled={!headline||busy} onClick={generate}>
          {busy?'Aguardando…':recover?'Consultar resultado — sem gerar':'Gerar explicação'}
        </Button>
        {recover&&!busy&&<Button type="button" size="sm" variant="outline" onClick={()=>setNewKey(key)}>Preparar novo pedido</Button>}
      </div>}
    </section>}
  </div>;
}
