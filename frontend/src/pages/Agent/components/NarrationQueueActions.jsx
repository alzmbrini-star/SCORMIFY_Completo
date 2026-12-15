import React,{useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';
export default function NarrationQueueActions({projectId,status,onUpdate}){
 const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const pending=status?.slides?.some(s=>s.status==='pending'),working=status?.slides?.some(s=>s.status==='processing');
 async function start(){if(busy||!pending||working)return;setBusy(true);
  try{const res=await fetch(`${getApiUrl()}/api/agent/projects/${projectId}/generate-narration`,{method:'POST',headers:authHeaders()});
   const data=await res.json();if(!res.ok)throw Error(data.detail||'Não foi possível iniciar os pendentes.');
   setMessage('Somente tarefas ainda pendentes foram solicitadas. Áudios prontos, envios em andamento e falhas não são reenviados.');onUpdate?.();
  }catch(e){setMessage(e.message);}finally{setBusy(false);}
 }
 return <div>{pending&&!working&&<button type="button" disabled={busy} className="border rounded p-2 text-xs" onClick={start}>Iniciar apenas narrações pendentes — mesmo orçamento</button>}
 {status?.failed>0&&<p className="text-xs text-amber-300">{status.failed} narração(ões) falharam; não haverá reenvio automático.</p>}
 {message&&<p role="status" className="text-xs">{message}</p>}</div>;
}
