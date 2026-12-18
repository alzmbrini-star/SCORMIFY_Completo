import React, { useEffect, useState } from 'react';
import { getApiUrl } from '../../../utils/apiUrl';
import { authHeaders } from '../../../contexts/AuthContext';

const API = getApiUrl();

const brl = value => value == null ? 'A confirmar' : new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(value);

export default function RemainingCostCard({ sessionId, mediaConfig, isEditMode, onResumeBudget }) {
  const [estimate, setEstimate] = useState(null);
  const [error, setError] = useState('');
  const [includeAssessmentImages, setIncludeAssessmentImages] = useState(false);
  const [loading, setLoading] = useState(false);
  const [ceiling, setCeiling] = useState('');
  const [approval, setApproval] = useState('');
  const [approving, setApproving] = useState(false);
  const [recovery, setRecovery] = useState(null);
  const [reuseGame,setReuseGame]=useState(false);
  const [bindingMessage,setBindingMessage]=useState('');
  const moduleIndexes=Object.keys(mediaConfig||{}).filter(i=>mediaConfig[i]?.interactiveAssessment?.enabled===true&&mediaConfig[i]?.interactiveAssessment?.contextScope==='module');
  useEffect(() => {
    const abort = new AbortController();
    setEstimate(null); setError(''); setApproval(''); setRecovery(null); setLoading(true);setBindingMessage('');
    const timer = setTimeout(async () => {
      try {
        const scoped=Object.keys(mediaConfig||{}).filter(i=>mediaConfig[i]?.interactiveAssessment?.enabled===true&&mediaConfig[i]?.interactiveAssessment?.contextScope==='module');
        const requestId=scoped.length?crypto.randomUUID():null;
        const res = await fetch(`${API}/api/agent/sessions/${sessionId}/${scoped.length?'module-assessment-plan':'remaining-cost-estimate'}`, {
          method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), signal: abort.signal,
          cache:'no-store',body: JSON.stringify(scoped.length?{mediaConfig,requestId}:{ mediaConfig, includeAssessmentImages }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Não foi possível consultar o orçamento.');
        if(scoped.length){
          const value=data.estimate,bindings=value?.assessmentBindings;
          if(data.protocol!=='module-assessment-plan-v1'||data.requestId!==requestId||data.generated!==false||data.aiCalls!==0||
             !/^[a-f0-9]{64}$/.test(value?.assessmentBindingRevision||'')||bindings?.length!==scoped.length||
             scoped.some(i=>!bindings.some(b=>b.afterSlide===Number(i)+1&&b.sourceSlideIds?.length>0&&b.textSlideIds?.length>0&&b.contextTokens>0))){
            throw Error('O servidor devolveu uma consulta antiga ou incompleta, sem confirmar todos os módulos. Orçamento e salvamento bloqueados; nada foi gerado.');
          }
          if(data.savedBindingRevision===value.assessmentBindingRevision)setBindingMessage(`${bindings.length} avaliações vinculadas e salvas; ${value.totalSlides} slides preservados. Sem questões, mídias ou aprovação de gastos.`);
        }
        if (!abort.signal.aborted) { setEstimate(data.estimate); setRecovery(data.generationRecovery); }
      } catch (e) { if (!abort.signal.aborted) setError(e.message); }
      finally { if (!abort.signal.aborted) setLoading(false); }
    }, 300);
    return () => { clearTimeout(timer); abort.abort(); };
  }, [sessionId, mediaConfig, includeAssessmentImages]);
  const approve = async () => {
    setApproving(true); setError('');
    try {
      const res = await fetch(`${API}/api/agent/sessions/${sessionId}/approve-generation-budget`, {
        method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ quoteId: estimate.id, mediaConfig, ceilingBrl: Number(ceiling.replace(',', '.')) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Não foi possível registrar a aprovação.');
      setApproval(`Orçamento registrado até ${brl(data.ceilingBrl)} para uma única produção. Nenhuma mídia foi gerada. Use Confirmar Mídia e Gerar Curso para iniciar.`);
    } catch (e) { setError(e.message); }
    finally { setApproving(false); }
  };
  const saveBindings=async()=>{
    setApproving(true);setError('');
    try{
      const res=await fetch(`${API}/api/agent/sessions/${sessionId}/save-module-assessment-bindings`,{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),body:JSON.stringify({mediaConfig,bindingRevision:estimate.assessmentBindingRevision})});
      const value=await res.json();if(!res.ok)throw Error(typeof value.detail==='string'?value.detail:'Não foi possível salvar os vínculos.');
      if(value.saved!==true||value.generated!==false||value.aiCalls!==0||value.boundAssessments!==estimate.assessmentBindings.length||value.preservedSlides!==estimate.totalSlides)throw Error('Não foi possível confirmar o salvamento protegido; não gere o curso.');
      setBindingMessage(`${value.boundAssessments} avaliações vinculadas; ${value.preservedSlides} slides preservados. Sem questões, mídias ou aprovação de gastos.`);
    }catch(e){setError(e.message)}finally{setApproving(false)}
  };
  const approveAdditional = async () => {
    setApproving(true); setError('');
    try {
      const res = await fetch(`${API}/api/agent/sessions/${sessionId}/approve-additional-assessment-attempt`, {
        method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ recoveryId: recovery.id, confirmSingleAdditionalAttempt: true }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Não foi possível registrar a autorização.');
      setRecovery(data.generationRecovery);
    } catch (e) { setError(e.message); }
    finally { setApproving(false); }
  };
  return <section className="rounded-lg border border-emerald-800/40 bg-slate-900/50 p-4 space-y-3" data-testid="remaining-cost-estimate">
    <h4 className="text-emerald-300 font-semibold">Orçamento do trabalho restante — reais</h4>
    <label className="flex gap-2 text-sm"><input type="checkbox" disabled={moduleIndexes.length>0} checked={includeAssessmentImages} onChange={e => setIncludeAssessmentImages(e.target.checked)} />
      Orçar também uma imagem por questão das avaliações habilitadas (somente simulação)</label>
    {moduleIndexes.length>0&&<p className="text-xs text-slate-300">Consulta integral dos módulos: usa as opções de imagem de cada avaliação, sem simulação alternativa. Exige os vínculos completos antes de mostrar valores ou salvar.</p>}
    <p className="text-xs text-slate-400">Esta consulta não habilita imagens, aprova despesas ou inicia geração. Não inclui novamente análise, estrutura ou storyboard já preparados.</p>
    {loading && <p role="status">Calculando sem IA…</p>}
    {error && <p role="alert" className="text-amber-300">{error}</p>}
    {recovery && <div className="space-y-2 text-sm" data-testid="generation-recovery">
      <p className="text-amber-300">Produção interrompida. Não use uma nova geração completa.</p>
      <p>{recovery.reason}</p>
      {recovery.requiresAdditionalApproval && <>
        <p>Reutilizar {recovery.reusedImages} imagens e {recovery.reusedScenarios} cenários; gerar somente {recovery.pendingImages} imagens pendentes. Nova tentativa textual: 1. Restante estimado {brl(recovery.remainingEstimatedBrl)}; limite total original {brl(recovery.ceilingBrl)}, incluindo envios anteriores. Não inicia geração ao autorizar.</p>
        <button type="button" onClick={approveAdditional} disabled={approving || loading || isEditMode} className="border border-amber-500 rounded px-3 py-2">Autorizar uma única tentativa adicional — manter limite original</button>
      </>}
      {recovery.available && <>
        <p>Reutilizar: {recovery.reusedImages} imagens e {recovery.reusedScenarios} cenários.</p>
        <p>Pendentes: {recovery.pendingImages} imagens das avaliações e {recovery.pendingAssessmentCalls} adaptação(ões) textual(is).</p>
        <p>Restante estimado: {brl(recovery.remainingEstimatedBrl)}. Mantém o limite original de {brl(recovery.ceilingBrl)}, incluindo o trabalho já enviado.</p>
        {recovery.pendingNarrationCharacters>0&&<p>Narração pendente: {recovery.pendingNarrationCharacters} caracteres dos roteiros salvos, incluídos no limite original.</p>}
        {recovery.savedGameProposal?.length>0&&<><details><summary>Perguntas salvas para concluir o jogo — sem IA paga</summary>{recovery.savedGameProposal.map(g=><div key={g.gameIndex}><p>{g.title} · {g.questions.length} perguntas dos quizzes do mesmo módulo.</p>{g.questions.map((q,i)=><p key={q.id}>{i+1}. {q.question}</p>)}</div>)}</details><label><input type="checkbox" aria-label="Reutilizar perguntas salvas no jogo" checked={reuseGame} onChange={e=>setReuseGame(e.target.checked)}/> Autorizo montar o jogo com estas perguntas salvas, sem criar novas perguntas nem alterar os quizzes.</label></>}
        <button type="button" onClick={() => onResumeBudget?.(recovery.id,reuseGame)} disabled={!onResumeBudget || loading || isEditMode || (recovery.savedGameProposal?.length>0&&!reuseGame)} className="border border-emerald-500 rounded px-3 py-2">Retomar apenas itens pendentes — mesmo projeto</button>
      </>}
    </div>}
    {estimate && !recovery && <>
      {estimate.assessmentBindings?.length>0&&<div className="space-y-2 text-sm"><strong>Avaliações vinculadas ao módulo completo — sem gerar</strong>{estimate.assessmentBindings.map(b=><p key={b.sourceSlideId}>{b.moduleName} · telas {b.sourceSlideNumbers.join(', ')} · {b.textSlideIds.length} telas com ensino textual · {b.contextTokens} tokens de contexto · vínculo {b.contextHash.slice(0,12)}</p>)}<p>Entrada provisionada por avaliação: até {estimate.pricing?.assessment_text?.inputTokenCap} tokens, incluindo instruções/esquema. Fonte ou seleção alteradas exigem novo orçamento. Não corta textos nem altera os slides.</p><button type="button" onClick={saveBindings} disabled={isEditMode||loading||approving||!!bindingMessage||!estimate.assessmentBindingRevision} className="border rounded p-2">Salvar somente vínculos dos módulos — sem gerar</button>{bindingMessage&&<p role="status">{bindingMessage}</p>}</div>}
      {estimate.narration?.characters>0&&<p className="text-xs">Narração: {estimate.narration.slides} roteiros salvos completos · {estimate.narration.characters.toLocaleString('pt-BR')} caracteres. Uma única narração por slide; sem extrair texto do HTML.</p>}
      {estimate.items.filter(item => item.quantity > 0).map(item => <div key={item.kind} className="flex justify-between gap-3 text-sm">
        <span>{item.label} · {item.quantity}</span><span>{brl(item.brl)}</span>
      </div>)}
      <p className="font-semibold text-emerald-300">Total estimado: {isEditMode ? 'Requer orçamento específico das alterações' : brl(estimate.estimatedBrl)}</p>
      {estimate.complete && !isEditMode && <p className="text-sm">Reserva opcional de 20%: {brl(estimate.suggestedReserveBrl)}. Não é aprovação nem limite técnico de cobrança.</p>}
      {!estimate.complete && <p role="alert" className="text-amber-300 text-sm">Orçamento incompleto: confira as tarifas dos modelos e a cotação. Valores ausentes não significam custo zero.</p>}
      {estimate.exchange?.available && <p className="text-xs">Cotação: {estimate.exchange.rate} R$/US$ · {estimate.exchange.asOfDate} · {estimate.exchange.source}</p>}
      <details className="text-xs text-slate-400"><summary>Bases e provisões da estimativa</summary>
        {Object.entries(estimate.pricing || {}).map(([key, rate]) => <p key={key}>{rate.model} · {rate.checkedAt} · {rate.basis || rate.source}</p>)}
      </details>
      <p className="text-xs text-slate-400">{estimate.notice}</p>
      {estimate.complete && !isEditMode && !includeAssessmentImages && <div className="space-y-2 text-sm">
        <label className="block">Limite de referência autorizado (R$)
          <input aria-label="Limite de referência autorizado em reais" type="text" inputMode="decimal" value={ceiling} onChange={e => setCeiling(e.target.value)} className="ml-2 w-24 bg-slate-800 border border-slate-500 rounded p-1" />
        </label>
        <button type="button" onClick={approve} disabled={approving || !ceiling || !!approval} className="border border-emerald-500 rounded px-3 py-2 disabled:opacity-50">Registrar aprovação deste orçamento — sem gerar</button>
        {approval && <p role="status" className="text-emerald-300">{approval}</p>}
      </div>}
    </>}
  </section>;
}
