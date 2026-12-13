import React, {useState, useRef} from 'react';
import axios from 'axios';
import {authHeaders} from '../../contexts/AuthContext';
import {getApiUrl} from '../../utils/apiUrl';

export default function OriginalSlidesRecovery({projectId, onRecovered}) {
  const [plan, setPlan] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const url = `${getApiUrl()}/api/projects/${projectId}/original-slides-recovery`;
  async function run(apply) {
    if (lock.current || (apply && !confirmed)) return;
    lock.current = true; setBusy(true); setError('');
    try {
      if (!apply) {
        setConfirmed(false);
        setPlan((await axios.get(url, {headers: authHeaders()})).data);
      } else {
        await axios.post(url, {confirm: true, fingerprint: plan.fingerprint}, {headers: authHeaders()});
        await onRecovered();
      }
    } catch (e) {
      setError(e.response?.data?.detail || 'Não foi possível concluir. Confira a conexão e prepare outra prévia.');
      setConfirmed(false);
      if (e.response?.status === 409) setPlan(null);
    } finally { lock.current = false; setBusy(false); }
  }
  return <section className="w-full max-w-2xl rounded-xl border bg-background p-6 space-y-4" aria-label="Recuperar slides originais">
    <h2 className="text-xl font-semibold">Recuperar slides originais salvos</h2>
    <p>Para cursos vazios com origem na Estruturação Didática. Não usa IA, não gera mídias e não cobra créditos.</p>
    <button className="border rounded p-3" disabled={busy} onClick={() => run(false)}>Verificar recuperação dos originais — sem IA</button>
    {plan && <>
      <p>{plan.sourceCount} slides originais serão recuperados. As {plan.pendingCount} propostas continuarão salvas no rascunho, sem geração.</p>
      <p>{plan.files.join(' · ')}</p>
      <ol className="max-h-52 overflow-auto list-decimal pl-6">{plan.slides.map(s => <li key={s.id}>{s.title}</li>)}</ol>
      <p>Backup antes da aplicação. Apenas este curso vazio será atualizado; outros cursos não serão alterados.</p>
      <label className="block"><input type="checkbox" checked={confirmed} disabled={busy} onChange={e => setConfirmed(e.target.checked)}/> Revisei e confirmo recuperar somente os slides originais.</label>
      <button className="border rounded p-3" disabled={busy || !confirmed} onClick={() => run(true)}>Confirmar recuperação — sem IA</button>
    </>}
    {busy && <p role="status">Aguarde a operação atual; não é necessário clicar novamente.</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
