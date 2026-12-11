import React,{useState} from 'react';
import {Dialog,DialogContent,DialogTitle} from '../ui/dialog';
import './EditorPracticeReview.css';
export default function EditorPracticeReview({preview,disabled,onAction}){
 const [rows,setRows]=useState(()=>preview.rows.map(r=>({sourceSlideId:r.sourceSlideId,topic:r.topic,spec:r.spec}))),[index,setIndex]=useState(0),[dirty,setDirty]=useState(false),[consent,setConsent]=useState(false);
 const [expanded,setExpanded]=useState(false),[panel,setPanel]=useState('edit');
 const current=rows[index],original=preview.rows.find(r=>r.sourceSlideId===current?.sourceSlideId);
 function update(key,value){setRows(old=>old.map((r,i)=>i!==index?r:key==='topic'?{...r,topic:value}:{...r,spec:{...r.spec,[key]:value}}));setDirty(true);setConsent(false);}
 const topics=<div className="rounded border border-teal-800 p-2" data-testid="editor-practice-topics"><p className="font-semibold">Resumo por assunto · proposta</p>{Object.entries(rows.reduce((groups,row)=>{groups[row.topic]=(groups[row.topic]||0)+1;return groups;},{})).map(([topic,count])=><p key={topic}>{topic}: {count} pausa(s)</p>)}<p>Primeira tentativa, resultado atual e cobertura serão calculados por assunto após responder. Esta prévia não representa resultados de alunos.</p></div>;
 const navigation=<div className="practice-review-navigation"><label className="block">Pausa da prévia<select aria-label="Pausa da prévia no Editor" className="w-full bg-slate-900 rounded border p-2" value={index} disabled={disabled||!rows.length} onChange={e=>setIndex(Number(e.target.value))}>{rows.map((r,i)=><option key={r.sourceSlideId} value={i}>{i+1}. {r.topic}</option>)}</select></label><div className="practice-review-actions"><button type="button" disabled={disabled||index===0||!rows.length} onClick={()=>setIndex(index-1)}>← Pausa anterior</button><span aria-live="polite">{rows.length?index+1:0} de {rows.length}</span><button type="button" disabled={disabled||index>=rows.length-1} onClick={()=>setIndex(index+1)}>Próxima pausa →</button></div></div>;
 const fields=current&&<div className="practice-review-editor space-y-3">
   <p>{original?.field}</p><details><summary>Conceito usado como fonte</summary><p className="whitespace-pre-wrap max-h-48 overflow-auto">{original?.before}</p></details>
   <label className="block">Assunto do resumo<input aria-label="Assunto da pausa no Editor" className="block w-full bg-slate-900 border rounded p-2" maxLength={160} value={current.topic} disabled={disabled} onChange={e=>update('topic',e.target.value)}/></label>
   <label className="block">Pequeno desafio<textarea rows={3} aria-label="Enunciado da pausa no Editor" className="block w-full bg-slate-900 border rounded p-2" maxLength={600} value={current.spec.prompt} disabled={disabled} onChange={e=>update('prompt',e.target.value)}/></label>
   <p>Tipo: {({choice:'Escolha uma resposta',true_false:'Verdadeiro ou falso',order:'Organizar sequência'})[current.spec.kind]}</p>
   {current.spec.options.map((option,i)=><label className="block" key={i}>Opção {i+1}<textarea rows={2} aria-label={'Opção '+(i+1)+' da pausa no Editor'} className="block w-full bg-slate-900 border rounded p-2" maxLength={250} value={option} disabled={disabled} onChange={e=>update('options',current.spec.options.map((o,j)=>i===j?e.target.value:o))}/></label>)}
   {current.spec.kind==='order'?current.spec.options.map((_,position)=><label className="block" key={position}>Passo {position+1}<select aria-label={'Passo '+(position+1)+' correto no Editor'} className="block w-full bg-slate-900 p-2" disabled={disabled} value={current.spec.correct[position]} onChange={e=>update('correct',current.spec.correct.map((v,i)=>i===position?Number(e.target.value):v))}>{current.spec.options.map((o,i)=><option key={i} value={i}>Opção {i+1} · {o}</option>)}</select></label>):<><label className="block">Resposta correta<select aria-label="Resposta correta da pausa no Editor" className="block w-full bg-slate-900 p-2" disabled={disabled} value={current.spec.correct} onChange={e=>update('correct',Number(e.target.value))}>{current.spec.options.map((o,i)=><option key={i} value={i}>Opção {i+1} · {o}</option>)}</select></label><p className="practice-review-answer">Gabarito completo: {current.spec.options[current.spec.correct]}</p></>}
   <label className="block">Explicação<textarea rows={5} aria-label="Feedback da pausa no Editor" className="block w-full bg-slate-900 border rounded p-2" maxLength={1200} value={current.spec.feedback} disabled={disabled} onChange={e=>update('feedback',e.target.value)}/></label>
   <button type="button" className="border rounded p-2" disabled={disabled} onClick={()=>{setRows(old=>old.filter((_,i)=>i!==index));setIndex(0);setDirty(true);setConsent(false);}}>Remover esta proposta</button>
 </div>;
 const player=current&&<section className="practice-review-player"><h3>Teste a pausa como participante</h3><p>As respostas deste teste não são resultados de alunos.</p>{dirty&&<p role="alert" className="text-amber-200">A prévia ainda mostra a versão anterior. Atualize-a sem IA antes de confirmar.</p>}<iframe title="Prévia interativa da pausa no Editor" sandbox="allow-scripts" className="w-full border rounded" srcDoc={original?.previewHtml}/></section>;
 const footer=<div className="practice-review-approval">
  {dirty&&<p role="alert" className="text-amber-200">Há edições pendentes na proposta. Atualize a prévia antes de aprovar.</p>}
  <div className="practice-review-actions"><button type="button" disabled={disabled||!dirty||!rows.length} onClick={()=>onAction('revise',rows)}>Atualizar prévia sem IA</button><button type="button" disabled={disabled} onClick={()=>onAction('cancel')}>Descartar pausas</button></div>
  <label className="practice-review-consent"><input type="checkbox" aria-label="Aprovar pausas no curso existente" checked={consent} disabled={disabled||dirty||!rows.length} onChange={e=>setConsent(e.target.checked)}/>Revisei todas as pausas, gabaritos e assuntos; aprovo a inclusão e o resumo.</label>
  <button type="button" className="practice-review-confirm" disabled={disabled||dirty||!consent||!rows.length} onClick={()=>onAction('confirm')}>Confirmar inclusão das pausas</button>
 </div>;
 const review=<>{navigation}<details className="practice-review-topics"><summary>Resumo por assunto · proposta</summary>{topics}</details><div className={'practice-review-columns practice-review-panel-'+panel}><section className="practice-review-edit-panel" aria-label="Editar proposta da pausa">{fields||<p>Nenhuma pausa selecionada.</p>}</section>{player}</div><details className="practice-review-warnings"><summary>Preservação e condições da confirmação</summary>{preview.warnings.map((w,i)=><p key={i}>{w}</p>)}</details></>;
 return <div className="practice-review space-y-3 min-w-0" data-testid="editor-practice-review">
  <p className="font-semibold text-teal-200">Pausas adicionais · revisão antes de incluir</p>
  <button type="button" className="practice-review-expand" onClick={()=>setExpanded(true)}>Abrir revisão ampliada</button>
  {!expanded&&<>{review}{footer}</>}
  <Dialog open={expanded} onOpenChange={setExpanded}>
   <DialogContent className="practice-review-dialog" aria-describedby="practice-review-help" onInteractOutside={event=>event.preventDefault()}>
    <header className="practice-review-header"><div><DialogTitle>Revisão ampliada das Pausas para praticar</DialogTitle><p id="practice-review-help">Confira a proposta e teste o desafio. Abrir, navegar e fechar não salva nem aplica alterações.</p></div><button type="button" onClick={()=>setExpanded(false)}>Voltar ao Chat</button></header>
    <div className="practice-review-mobile-switch" role="group" aria-label="Modo da revisão"><button type="button" aria-pressed={panel==='edit'} onClick={()=>setPanel('edit')}>Editar proposta</button><button type="button" aria-pressed={panel==='preview'} onClick={()=>setPanel('preview')}>Testar pausa</button></div>
    <div className="practice-review-body">{review}</div>{footer}
   </DialogContent>
  </Dialog>
 </div>;
}
