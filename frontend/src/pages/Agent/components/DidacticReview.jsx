import React,{useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
import DidacticPreview from '../../../components/editor/DidacticPreview';
export default function DidacticReview({sessionId,enabled,disabled=false,onPrepared,onConfirmed}) {
  const [review,setReview]=useState(null),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[consent,setConsent]=useState(false);
  if(!enabled)return null;
  const run=async action=>{
    if(busy||disabled)return;setBusy(true);setMessage('');
    try{
      const response=await fetch(getApiUrl()+'/api/agent/sessions/'+sessionId+'/didactic-approval',{method:'POST',headers:{'Content-Type':'application/json',...authHeaders()},body:JSON.stringify({action,confirm:action==='confirm'&&consent,revision:review?.revision})});
      const data=await response.json();if(!response.ok)throw Error(data.detail||'Não foi possível preparar a proposta.');
      if(action==='prepare'){setReview(data);setConsent(false);if(data.storyboard)onPrepared?.(data.storyboard);}
      if(action==='confirm')onConfirmed?.();
      setMessage(data.message);
    }catch(error){setMessage(error.message);}finally{setBusy(false);}
  };
  return <section className="rounded border border-cyan-800 p-3 space-y-2 text-sm" data-testid="didactic-review">
    <h3 className="font-semibold">Revisão dos destaques didáticos</h3>
    <p>Salve suas edições do Storyboard e confira as telas antes de confirmar. No modo Fontes, cores e fundos, revise também as famílias de fontes, cores e caixas de destaque. Não altera cursos existentes nem gera mídias. Blocos HTML didáticos entram como um bloco, sem animar palavras individualmente. Mudar a apresentação exige nova prévia e confirmação.</p>
    {disabled&&<p>Salve suas edições pendentes antes de preparar ou confirmar.</p>}
    <button className="border rounded px-3 py-2 disabled:opacity-50" disabled={busy||disabled} onClick={()=>run('prepare')}>Preparar / atualizar prévia dos destaques</button>
    {review&&<><p>{review.count} blocos compatíveis. Exemplos abaixo; confira as demais telas na prévia do Storyboard.</p>{review.rows.map((row,i)=><div key={i}><p>{row.field} · {row.after}</p><DidacticPreview row={row}/></div>)}
      <label className="flex gap-2"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>Revisei os destaques no Storyboard e aprovo esta versão.</label>
      <button className="border rounded px-3 py-2 disabled:opacity-50" disabled={busy||disabled||!consent} onClick={()=>run('confirm')}>Confirmar destaques do Storyboard</button>
    </>}
    <p role="status">{message}</p>
  </section>;
}
