import React from 'react';
const money=(value,currency)=>typeof value==='number'&&Number.isFinite(value)?value.toLocaleString('pt-BR',{style:'currency',currency}):'Não registrado';
export default function ApprovedBudgets({data,companies=[]}){
 const currency='BRL';
 if(!data)return null;
 const groups=Object.values(data.byCompany||{}),key=currency==='USD'?'usd':'brl';
 const total=groups.reduce((n,g)=>n+(g[key]||0),0),count=groups.reduce((n,g)=>n+(g.count||0),0);
 const missing=groups.reduce((n,g)=>n+(g[currency==='USD'?'missingUsd':'missingBrl']||0),0);
 const names=Object.fromEntries(companies.map(c=>[c.companyId,c.companyName]));
 return <section className="rounded-xl border border-teal-700/40 bg-teal-950/20 p-4 space-y-3" data-testid="approved-budgets-report">
  <h3 className="font-semibold text-teal-200">Orçamentos aprovados — {count}</h3>
  <p className="text-2xl font-bold text-teal-300">{money(total,currency)} <span className="text-xs font-normal">{missing?'subtotal conhecido de estimativas registradas':'em estimativas registradas'}</span></p>
  <p className="text-xs text-slate-400">Valores aprovados não são cobranças realizadas. Não são somados ao consumo estimado acima. A cotação é a registrada na aprovação, não a tabela atual do relatório.</p>
  {missing>0&&<p className="text-xs text-amber-300">{missing} orçamento(s) sem estimativa histórica em {currency}; não incluídos no valor conhecido. Limites autorizados não substituem valores ausentes.</p>}
  {(data.warnings||[]).map(w=><p key={w} role="alert" className="text-xs text-amber-300">{w}</p>)}
  <details><summary className="cursor-pointer text-sm">Detalhar aprovações por empresa e serviço</summary>
   <div className="overflow-x-auto mt-3"><table className="w-full text-xs"><thead><tr className="text-left text-slate-400">
    {['Empresa / serviço','Aprovado em','Estimativa '+currency,'Limite autorizado '+currency,'Cotação histórica','Situação atual'].map(t=><th key={t} className="p-2">{t}</th>)}
   </tr></thead><tbody>{(data.rows||[]).map(r=><tr key={r.id} className="border-t border-slate-800 align-top">
    <td className="p-2"><p className="font-medium">{names[r.companyId]||(r.companyId==='__unassigned__'?'Empresa não identificada':r.companyId)}</p><p>{r.kind} · {r.label}</p><p className="text-slate-500 break-all">{r.sourceId} · {r.legacy?'Registro anterior':'Histórico de aprovação'}</p></td>
    <td className="p-2">{r.approvedAt?new Date(r.approvedAt).toLocaleString('pt-BR'):'Não registrada'}</td>
    <td className="p-2 whitespace-nowrap">{money(r[currency==='USD'?'estimatedUsd':'estimatedBrl'],currency)}</td>
    <td className="p-2 whitespace-nowrap">{money(r[currency==='USD'?'limitUsd':'limitBrl'],currency)}</td>
    <td className="p-2">{r.exchange?.rate?`${money(r.exchange.rate,'BRL')} por dólar · ${r.exchange.asOfDate||'data não registrada'}`:'Não registrada'}</td>
    <td className="p-2"><p>{r.status}</p><p className="text-slate-500">Não confirma faturamento do provedor.</p></td>
   </tr>)}</tbody></table>{count===0&&<p className="p-2 text-slate-400">Nenhum orçamento aprovado encontrado no período.</p>}</div>
  </details>
 </section>;
}
