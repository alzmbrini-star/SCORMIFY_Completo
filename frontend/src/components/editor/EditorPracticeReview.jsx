import React,{useState} from 'react';
export default function EditorPracticeReview({preview,disabled,onAction}){
 const [rows,setRows]=useState(()=>preview.rows.map(r=>({sourceSlideId:r.sourceSlideId,topic:r.topic,spec:r.spec}))),[index,setIndex]=useState(0),[dirty,setDirty]=useState(false),[consent,setConsent]=useState(false);
 const current=rows[index],original=preview.rows.find(r=>r.sourceSlideId===current?.sourceSlideId);
 function update(key,value){setRows(old=>old.map((r,i)=>i!==index?r:key==='topic'?{...r,topic:value}:{...r,spec:{...r.spec,[key]:value}}));setDirty(true);setConsent(false);}
 return <div className="space-y-3 min-w-0" data-testid="editor-practice-review">
  <p className="font-semibold text-teal-200">Pausas adicionais · revisão antes de incluir</p>
  <div className="rounded border border-teal-800 p-2" data-testid="editor-practice-topics"><p className="font-semibold">Resumo por assunto · proposta</p>{Object.entries(rows.reduce((groups,row)=>{groups[row.topic]=(groups[row.topic]||0)+1;return groups;},{})).map(([topic,count])=><p key={topic}>{topic}: {count} pausa(s)</p>)}<p>Primeira tentativa, resultado atual e cobertura serão calculados por assunto após responder. Esta prévia não representa resultados de alunos.</p></div>
  <label className="block">Pausa da prévia<select aria-label="Pausa da prévia no Editor" className="w-full bg-slate-900 rounded border p-2" value={index} disabled={disabled} onChange={e=>setIndex(Number(e.target.value))}>{rows.map((r,i)=><option key={r.sourceSlideId} value={i}>{i+1}. {r.topic}</option>)}</select></label>
  {current&&<>
   <p>{original?.field}</p><details><summary>Conceito usado como fonte</summary><p className="whitespace-pre-wrap max-h-48 overflow-auto">{original?.before}</p></details>
   <label className="block">Assunto do resumo<input aria-label="Assunto da pausa no Editor" className="block w-full bg-slate-900 border rounded p-2" maxLength={160} value={current.topic} disabled={disabled} onChange={e=>update('topic',e.target.value)}/></label>
   <label className="block">Pequeno desafio<textarea aria-label="Enunciado da pausa no Editor" className="block w-full bg-slate-900 border rounded p-2" maxLength={600} value={current.spec.prompt} disabled={disabled} onChange={e=>update('prompt',e.target.value)}/></label>
   <p>Tipo: {({choice:'Escolha uma resposta',true_false:'Verdadeiro ou falso',order:'Organizar sequência'})[current.spec.kind]}</p>
   {current.spec.options.map((option,i)=><label className="block" key={i}>Opção {i+1}<input aria-label={'Opção '+(i+1)+' da pausa no Editor'} className="block w-full bg-slate-900 border rounded p-2" maxLength={250} value={option} disabled={disabled} onChange={e=>update('options',current.spec.options.map((o,j)=>i===j?e.target.value:o))}/></label>)}
   {current.spec.kind==='order'?current.spec.options.map((_,position)=><label className="block" key={position}>Passo {position+1}<select aria-label={'Passo '+(position+1)+' correto no Editor'} className="block w-full bg-slate-900 p-2" disabled={disabled} value={current.spec.correct[position]} onChange={e=>update('correct',current.spec.correct.map((v,i)=>i===position?Number(e.target.value):v))}>{current.spec.options.map((o,i)=><option key={i} value={i}>Opção {i+1} · {o}</option>)}</select></label>):<label className="block">Resposta correta<select aria-label="Resposta correta da pausa no Editor" className="block w-full bg-slate-900 p-2" disabled={disabled} value={current.spec.correct} onChange={e=>update('correct',Number(e.target.value))}>{current.spec.options.map((o,i)=><option key={i} value={i}>Opção {i+1} · {o}</option>)}</select></label>}
   <label className="block">Explicação<textarea aria-label="Feedback da pausa no Editor" className="block w-full bg-slate-900 border rounded p-2" maxLength={1200} value={current.spec.feedback} disabled={disabled} onChange={e=>update('feedback',e.target.value)}/></label>
   <button type="button" className="border rounded p-2" disabled={disabled} onClick={()=>{setRows(old=>old.filter((_,i)=>i!==index));setIndex(0);setDirty(true);setConsent(false);}}>Remover esta proposta</button>
   <iframe title="Prévia interativa da pausa no Editor" sandbox="allow-scripts" className="w-full h-80 border rounded" srcDoc={original?.previewHtml}/>
  </>}
  {dirty&&<p role="alert" className="text-amber-200">A prévia ainda mostra a versão anterior. Atualize-a sem IA antes de confirmar.</p>}
  <button type="button" className="border rounded p-2" disabled={disabled||!dirty||!rows.length} onClick={()=>onAction('revise',rows)}>Atualizar prévia sem IA</button>
  {preview.warnings.map((w,i)=><p key={i} className="text-amber-200">{w}</p>)}
  <label className="flex gap-2"><input type="checkbox" aria-label="Aprovar pausas no curso existente" checked={consent} disabled={disabled||dirty||!rows.length} onChange={e=>setConsent(e.target.checked)}/>Revisei todas as pausas, gabaritos e assuntos; aprovo a inclusão e o resumo.</label>
  <div className="flex flex-wrap gap-2"><button type="button" className="bg-teal-300 text-slate-950 font-semibold rounded p-2 disabled:opacity-40" disabled={disabled||dirty||!consent||!rows.length} onClick={()=>onAction('confirm')}>Confirmar inclusão das pausas</button><button type="button" className="border rounded p-2" disabled={disabled} onClick={()=>onAction('cancel')}>Descartar pausas</button></div>
 </div>;
}
