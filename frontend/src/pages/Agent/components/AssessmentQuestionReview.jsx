import React from 'react';

const labels = {single_choice:'Escolha simples',multiple_choice:'Múltipla seleção',ordering:'Ordenar etapas',categorization:'Classificar / arrastar e soltar'};

export default function AssessmentQuestionReview({questions}) {
  return <details><summary>Revisar questões, tipos, gabarito e feedback</summary>{questions.map(q => <div key={q.id} className="mt-3 border-t border-teal-700 pt-2">
    <strong>{labels[q.type] || q.type || 'Escolha simples'}</strong><p>{q.prompt}</p>
    {q.options?.length > 0 && <ul>{q.options.map(o => <li key={o.id}>{o.text}{o.isCorrect ? ' — correta' : ''}</li>)}</ul>}
    {q.type === 'ordering' && <><p>Ordem correta:</p><ol>{(q.correctOrder || []).map(id => <li key={id}>{q.items?.find(item => item.id === id)?.text || id}</li>)}</ol></>}
    {q.type === 'categorization' && <ul>{(q.items || []).map(item => <li key={item.id}>{item.text} → {q.targets?.find(target => target.id === item.correctTarget)?.label || item.correctTarget}</li>)}</ul>}
    <p>{q.explanation}</p>
  </div>)}</details>;
}
