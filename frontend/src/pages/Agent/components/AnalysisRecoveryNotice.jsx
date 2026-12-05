import React from 'react';
export default function AnalysisRecoveryNotice({recovery}){
 if(!recovery||recovery.status==='recovered')return null;
 return <div role="status" className="rounded-lg border border-amber-600/40 bg-amber-950/20 p-3 text-sm text-amber-200" data-testid="analysis-recovery-notice">
  <p className="font-semibold">{recovery.status==='interrupted'?'Análise interrompida — rascunho preservado':'Análise em andamento'}</p>
  <p className="mt-1">{recovery.message}</p>
  {recovery.status==='interrupted'&&<p className="mt-1 text-xs">Use Retomar análise para confirmar uma nova tentativa. Não é necessário reenviar o arquivo. Não há repetição paga automática; a chamada anterior pode ter consumido créditos mesmo sem resultado salvo.</p>}
 </div>;
}
