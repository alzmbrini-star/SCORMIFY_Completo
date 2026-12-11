import React,{useState} from 'react';
export default function EditorPracticeImport({disabled,onImport}){
 const [proposal,setProposal]=useState(null),[error,setError]=useState('');
 return <details className="border border-teal-800 rounded p-2"><summary>Importar prévia já escrita — sem IA</summary><p className="mt-2">Salva somente uma proposta pendente de aprovação. Não insere slides nem gera mídias ou chamadas de IA. O título do curso, a quantidade de slides e cada fonte serão conferidos.</p>
 <label className="block mt-2">Arquivo da prévia de pausas (JSON)<input aria-label="Arquivo da prévia de pausas (JSON)" className="block w-full min-w-0" type="file" accept="application/json,.json" disabled={disabled} onChange={async e=>{setProposal(null);setError('');const file=e.target.files?.[0];if(!file)return;if(file.size>150000){setError('Use um JSON de até 150.000 bytes.');return;}try{const body=JSON.parse(await file.text());if(!Array.isArray(body.pauses))throw Error();setProposal(body);}catch(_){setError('Arquivo de proposta JSON inválido.');}}}/></label>
 {proposal&&<p>{proposal.pauses.length} pausa(s) para {proposal.courseTitle} · {proposal.slideCount} slides originais.</p>}{error&&<p role="alert" className="text-rose-300">{error}</p>}
 <button type="button" className="border rounded p-2 mt-2 disabled:opacity-40" disabled={disabled||!proposal} onClick={()=>onImport(proposal)}>Salvar prévia importada — sem IA</button></details>;
}
