import React, { useEffect, useRef, useState } from 'react';
import { authHeaders } from '../../contexts/AuthContext';
import { getApiUrl } from '../../utils/apiUrl';
import { Button } from '../ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../ui/dialog';
import { assessmentFrameDocument, assessmentFrameSandbox, assessmentFrameAllow } from './assessmentFrame';
import { previewBankImages, bankImagePatch } from './bankImageRefresh';

export default function AssessmentBankImages({ element, projectId, onUpdate }) {
  const [open, setOpen] = useState(false), [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(null), [error, setError] = useState('');
  const latest = useRef({ element, projectId });
  latest.current = { element, projectId };
  const request = useRef(0);
  useEffect(() => () => { request.current += 1; }, []);
  const close = () => { request.current += 1; setOpen(false); setPreview(null); setBusy(false); };
  const prepare = async () => {
    const revision = JSON.stringify(element), project = projectId, serial = ++request.current;
    setOpen(true); setBusy(true); setError(''); setPreview(null);
    try {
      const response = await fetch(`${getApiUrl()}/api/assessment-questions?projectId=${encodeURIComponent(project)}`, { headers: authHeaders(), credentials: 'include' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Falha ao consultar o Banco.');
      if (serial !== request.current) return;
      if (project !== latest.current.projectId || revision !== JSON.stringify(latest.current.element)) throw new Error('O slide mudou. Feche e prepare uma nova prévia.');
      const result = previewBankImages(element, data.items || []);
      bankImagePatch(element, result.config); // Validate the reversible data-only patch before showing confirmation.
      setPreview({ ...result, revision, project });
    } catch (failure) { if (serial === request.current) setError(failure.message); }
    finally { if (serial === request.current) setBusy(false); }
  };
  const confirm = () => {
    if (!preview?.changes.length) return;
    if (preview.project !== projectId || preview.revision !== JSON.stringify(element)) {
      setError('A avaliação mudou durante a revisão. Feche e prepare uma nova prévia.'); return;
    }
    // Patch only this element's snapshot, never the bank, geometry or other slides.
    try { onUpdate(bankImagePatch(element, preview.config)); close(); }
    catch (failure) { setError(failure.message); }
  };
  return <div className="panel-section space-y-2">
    <Button variant="outline" className="w-full whitespace-normal" disabled={!projectId} onClick={prepare}>Atualizar imagens do Banco</Button>
    <p className="text-xs text-muted-foreground">Somente imagens de apoio das mesmas questões. Prévia e confirmação antes de atualizar; sem IA.</p>
    <Dialog open={open} onOpenChange={value => { if (!value) close(); }}><DialogContent className="max-w-5xl max-h-[92vh] overflow-auto">
      <DialogHeader><DialogTitle>Prévia das imagens do Banco</DialogTitle><DialogDescription>Atualiza somente esta avaliação, por identificador da questão. Mantém enunciados, respostas, ordem, pontuação, layout e animações. Não gera imagens nem cria outra avaliação.</DialogDescription></DialogHeader>
      {busy && <p role="status">Consultando imagens já salvas…</p>}
      {error && <p role="alert">{error}</p>}
      {preview && <>
        <p>{preview.changes.length} imagem(ns) de apoio para atualizar.</p>
        <ul>{preview.changes.map(change => <li key={change.index}>Questão {change.index}: {change.title} — {change.previous ? 'substituir imagem de apoio' : 'inserir imagem de apoio'}</li>)}</ul>
        {!!preview.missing.length && <p>Sem correspondência única no Banco: questão(ões) {preview.missing.join(', ')}. Permanecem intactas.</p>}
        {!preview.changes.length && <p>Nenhuma nova imagem de apoio encontrada. Salve a pergunta no Banco antes de preparar a prévia. Imagens ausentes no Banco não apagam as do slide.</p>}
        {!!preview.changes.length && <iframe title="Prévia da avaliação com imagens do Banco" className="w-full h-[55vh] border rounded" sandbox={assessmentFrameSandbox} allow={assessmentFrameAllow} srcDoc={assessmentFrameDocument({ ...element, assessmentConfig: preview.config })} />}
      </>}
      <DialogFooter><Button variant="outline" onClick={close}>Cancelar</Button><Button disabled={busy || !!error || !preview?.changes.length} onClick={confirm}>Confirmar atualização das imagens</Button></DialogFooter>
      <p className="text-xs text-muted-foreground">Após confirmar, salve o curso. Reexporte HTML e SCORM para atualizar os arquivos já baixados. Alterações posteriores no Banco exigem uma nova prévia.</p>
    </DialogContent></Dialog>
  </div>;
}
