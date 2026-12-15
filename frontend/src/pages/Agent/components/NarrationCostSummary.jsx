import React,{useEffect,useState} from 'react';
import {getApiUrl} from '../../../utils/apiUrl';
import {authHeaders} from '../../../contexts/AuthContext';

export function useNarrationReference(enabled){
 const [reference,setReference]=useState(null);
 useEffect(()=>{
  if(!enabled)return;let live=true;
  fetch(getApiUrl()+'/api/agent/narration-reference',{method:'GET',headers:authHeaders()})
   .then(async r=>{if(!r.ok)throw Error('Referência indisponível');return r.json()})
   .then(value=>{if(live)setReference(value)}).catch(()=>{if(live)setReference(null)});
  return ()=>{live=false};
 },[enabled]);
 return reference;
}

export default function NarrationCostSummary({characters,reference}){
 const rate=reference?.rate,fx=reference?.exchange;
 const usd=rate?.unitUsd==null?null:characters*rate.unitUsd;
 const brl=usd==null||!fx?.available?null:usd*fx.rate;
 return <div className="bg-slate-800/60 rounded-lg p-3 border border-amber-800/20 space-y-2" data-testid="narration-cost-summary">
  <p className="text-xs">Multilingual v2 · roteiros salvos completos · {characters.toLocaleString('pt-BR')} caracteres</p>
  <p data-testid="narration-total-cost" className="text-lg font-bold text-amber-300">{brl==null?'A confirmar':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(brl)}</p>
  {usd!=null&&<p className="text-xs">Referência: US$ {(rate.unitUsd*1000).toFixed(2)} por mil caracteres · US$ {usd.toFixed(4)} estimados</p>}
  {fx?.available&&<p className="text-xs">Câmbio: {fx.rate} R$/US$ · {fx.asOfDate}</p>}
  <p className="text-xs text-slate-400">Referência pública, não consulta sua assinatura ou saldo. Impostos e condições da conta podem variar. Roteiros acima de 10.000 caracteres exigem revisão, sem corte automático. Consultar não gera áudio.</p>
  {rate?.source&&<a href={rate.source} target="_blank" rel="noreferrer" className="text-xs underline">Fonte da tarifa · {rate.checkedAt}</a>}
 </div>;
}
