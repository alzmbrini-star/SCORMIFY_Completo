import React,{useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
export default function NarrationQueueActions({projectId,status,onUpdate}){
 const [busy,setBusy]=useState(false),[message,setMessage]=useState(''),[review,setReview]=useState(null);
 const pending=status?.slides?.some(s=>s.status==='pending'),working=status?.slides?.some(s=>s.status==='processing');
 async function start(){if(busy||!pending||working)return;setBusy(true);
  try{const res=await fetch(`${getApiUrl()}/api/agent/projects/${projectId}/generate-narration`,{method:'POST',headers:authHeaders()});
   const data=await res.json();if(!res.ok)throw Error(data.detail||'Não foi possível iniciar os pendentes.');
   setMessage('Somente tarefas ainda pendentes foram solicitadas. Áudios prontos, envios em andamento e falhas não são reenviados.');onUpdate?.();
  }catch(e){setMessage(e.message);}finally{setBusy(false);}
 }
 async function recover(confirm=false){if(busy)return;setBusy(true);setMessage('');
  try{const res=await fetch(`${getApiUrl()}/api/agent/projects/${projectId}/narration-attachment-review`,confirm?{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({reviewId:review.id,confirm:true})}:{headers:authHeaders()});
   const data=await res.json();if(!res.ok)throw Error(data.detail||'Não foi possível conferir os arquivos.');
   if(confirm){setReview(null);setMessage(data.message);onUpdate?.();}else setReview(data);
  }catch(e){setMessage(e.message);}finally{setBusy(false);}
 }
 return <div>{pending&&!working&&<button type="button" disabled={busy} className="border rounded p-2 text-xs" onClick={start}>Iniciar apenas narrações pendentes — mesmo orçamento</button>}
 {status?.failed>0&&<p className="text-xs text-amber-300">{status.failed} narração(ões) falharam; não haverá reenvio automático.</p>}
 {status?.missingAttachments>0&&<button type="button" disabled={busy} onClick={()=>recover(false)}>Conferir arquivos salvos e vínculos — sem gerar</button>}
 {review&&<div className="text-xs"><p>{review.missing} vínculo(s) ausente(s). Conferência de arquivos existentes; nenhuma geração.</p>{review.rows.map(r=><p key={r.slideId}>Slide {r.slide} · {r.title} · {r.attached?'já vinculado':'arquivo pronto; falta vínculo'}</p>)}<button type="button" disabled={busy||!review.missing} onClick={()=>recover(true)}>Confirmar recuperação dos vínculos — sem gerar áudio</button></div>}
 {message&&<p role="status" className="text-xs">{message}</p>}</div>;
}
