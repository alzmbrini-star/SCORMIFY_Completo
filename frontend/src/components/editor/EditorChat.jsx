import React, { useState, useRef, useEffect, useCallback } from 'react';
import { getApiUrl } from '../../utils/apiUrl';
import DidacticPreview from './DidacticPreview';
import EditorPracticeReview from './EditorPracticeReview';
import EditorPracticeImport from './EditorPracticeImport';
import { authHeaders } from '../../contexts/AuthContext';
import { Button } from '../ui/button';
import { Textarea } from '../ui/textarea';
import { ScrollArea } from '../ui/scroll-area';
import { Badge } from '../ui/badge';
import { toast } from 'sonner';
import { Loader2, Send, Sparkles, User as UserIcon, CheckCheck, X } from 'lucide-react';

const API = getApiUrl();
export function practiceCreationRequest(message){
  const text=String(message||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim().replace(/^por favor[,\s]*/,'');
  return /pausas?\s+(?:para\s+)?praticar|microdesafios?/.test(text)&&/^(?:prepare|preparar|crie|criar|inclua|incluir|adicione|adicionar|quero|sugira|pode\s+(?:preparar|criar|incluir|adicionar|sugerir))\b/.test(text);
}

/**
 * Conversational chat for the Editor — author issues natural-language
 * edits on a published course. Shares the snapshot mechanism with the
 * Aesthetic Analyzer so the existing "Reverter" button also undoes
 * these changes.
 */
export default function EditorChat({ projectId, currentSlideId, selectedElementId, onCourseUpdate, onClose, beforePracticePrepare, courseState, expanded, onToggleExpanded }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [pendingPreview,setPendingPreview]=useState(null);
  const inFlight=useRef(false);
  const [pendingOffer,setPendingOffer]=useState(null),[practiceConsent,setPracticeConsent]=useState(false);
  const practiceSaved=useRef(null),latestCourse=useRef(courseState);latestCourse.current=courseState;
  const [practiceJob,setPracticeJob]=useState(null);
  const jobTimer=useRef(null),mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;clearTimeout(jobTimer.current);};},[]);
  const scrollRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
    }
  }, [messages]);

  const suggestions = [
    'Prepare animações em pequenos blocos em todo o curso, sem IA',
    'Prepare Pausas para praticar no slide atual, com prévia',
    'Prepare Pausas para praticar em todo o curso, com resumo por assunto',
    'Sugira destaques didáticos com animações suaves no slide atual',
    'Substitua "SCPRMIFY" e "SCOPRMIFY" por "SCORMIFY" em todo o curso',
    'Mude o titulo do slide 1 para "Introducao"',
    'Deixe o fundo do slide 3 azul escuro',
    'Aumente a fonte dos textos do slide 2 para 24px',
    'Adicione um texto "Obrigado!" no ultimo slide',
    'Aplicar sombra média em todas as imagens',
    'Aplicar sombra suave nas imagens do slide atual',
    'Remover sombra da imagem selecionada',
  ];

  const send = useCallback(async (text) => {
    const msg = (text || input || '').trim();
    if (!msg || inFlight.current || !projectId) return;
    inFlight.current=true;setPendingPreview(null);
    setPendingOffer(null);setPracticeConsent(false);
    setInput('');
    setMessages(prev => [...prev, { role: 'user', content: msg, at: Date.now() }]);
    setSending(true);
    try {
      if(practiceCreationRequest(msg)){
        const revisionBeforeSave=latestCourse.current?JSON.stringify(latestCourse.current):null;
        if(beforePracticePrepare)await beforePracticePrepare();
        if(revisionBeforeSave!==null&&JSON.stringify(latestCourse.current)!==revisionBeforeSave)throw Error('O curso mudou durante o salvamento. Salve as edições e peça a prévia novamente.');
        practiceSaved.current=revisionBeforeSave;
      }
      const history = messages.slice(-6).map(m => ({ role: m.role, content: m.content }));
      const res = await fetch(`${API}/api/projects/${projectId}/editor-chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        credentials: 'include',
        body: JSON.stringify({ message: msg, history, currentSlideId, selectedElementId }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Erro ${res.status}`);
      }
      const data = await res.json();
      setMessages(prev => [...prev, {
        role: 'assistant', content: data.reply || '', ops: data.ops || [], textPreview:data.textPreview, practiceOffer:data.practiceOffer, at: Date.now(),
      }]);
      if(data.textPreview?.id)setPendingPreview(data.textPreview.id);
      if(data.practiceOffer?.id)setPendingOffer(data.practiceOffer.id);
      if (data.ops && data.ops.length > 0) {
        toast.success(`${data.ops.length} alteracao(oes) aplicada(s)!`);
        if (onCourseUpdate) onCourseUpdate(data.slides);
      }
    } catch (e) {
      setMessages(prev => [...prev, {
        role: 'assistant', content: `Erro: ${e.message || 'falha ao processar'}`, error: true, at: Date.now(),
      }]);
    }
    setSending(false);
    inFlight.current=false;
  }, [input, sending, projectId, messages, onCourseUpdate, currentSlideId, selectedElementId,beforePracticePrepare]);

  const practiceAction=async(action,reference,rows)=>{
    if(inFlight.current)return;inFlight.current=true;setSending(true);
    try{
      const actual=action==='prepare'?'start':action==='recover'?'status':action;
      if(action==='recover'){
        const before=latestCourse.current?JSON.stringify(latestCourse.current):null;
        if(beforePracticePrepare)await beforePracticePrepare();
        if(before!==null&&JSON.stringify(latestCourse.current)!==before)throw Error('O curso mudou durante o salvamento. Recupere novamente depois de salvar suas edições.');
        practiceSaved.current=before;
      }
      if(!['cancel','status','recover'].includes(action)&&practiceSaved.current!==null&&JSON.stringify(latestCourse.current)!==practiceSaved.current)throw Error('Você editou o curso após conferir as fontes. Salve suas edições e solicite outra prévia; nada será sobrescrito.');
      const payload={message:'Pausas para praticar',practiceAction:actual,...(action==='prepare'?{offerId:reference,aiConsent:practiceConsent}:action==='import'?{offerId:reference,proposal:rows}:{previewId:reference,confirm:action==='confirm'}),...(rows&&action!=='import'?{rows}:{})};
      const res=await fetch(`${API}/api/projects/${projectId}/editor-chat`,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json',...authHeaders()},body:JSON.stringify(payload)});
      const data=await res.json();if(!res.ok)throw Error(data.detail||'Não foi possível preparar as pausas.');
      if(!mounted.current)return;
      if(data.practiceJob?.state!=='running'||action!=='status')setMessages(prev=>[...prev,{role:'assistant',content:data.reply,ops:data.ops||[],textPreview:data.textPreview,at:Date.now()}]);
      setPendingOffer(null);setPracticeConsent(false);setPendingPreview(data.textPreview?.id||null);setPracticeJob(data.practiceJob||null);
      clearTimeout(jobTimer.current);
      if(data.practiceJob?.state==='running')jobTimer.current=setTimeout(()=>{if(mounted.current)practiceAction('status');},3000);
      if(data.refreshRequired)onCourseUpdate?.();
    }catch(e){clearTimeout(jobTimer.current);if(mounted.current)setMessages(prev=>[...prev,{role:'assistant',content:`Erro: ${e.message}. Use Recuperar prévia salva — sem IA para consultar o resultado, sem repetir geração.`,error:true,at:Date.now()}]);if(action==='prepare')setPendingOffer(null);}
    finally{inFlight.current=false;setSending(false);}
  };

  const confirmText = async (previewId,action,kind) => {
    if(inFlight.current)return;
    inFlight.current=true;setSending(true);
    try{
      const res=await fetch(`${API}/api/projects/${projectId}/editor-chat`,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json',...authHeaders()},body:JSON.stringify({message:action==='confirm'?'Confirmar proposta':'Cancelar proposta',[kind==='didactic'?'didacticAction':'textEditAction']:action,previewId,confirm:action==='confirm'})});
      const data=await res.json();if(!res.ok)throw Error(data.detail||'Não foi possível confirmar a correção.');
      setMessages(prev=>[...prev,{role:'assistant',content:data.reply,ops:data.ops||[],at:Date.now()}]);
      setPendingPreview(null);
      if(data.refreshRequired)onCourseUpdate?.();
    }catch(e){setMessages(prev=>[...prev,{role:'assistant',content:`Erro: ${e.message}. Não repetiremos automaticamente.`,error:true,at:Date.now()}]);}
    finally{inFlight.current=false;setSending(false);}
  };

  return (
    <div className="flex flex-col h-full min-h-0 min-w-0" data-testid="editor-chat">
      <div className="pl-3 pr-12 py-2 border-b border-slate-800 flex items-center flex-wrap gap-2 shrink-0">
        <Sparkles className="w-4 h-4 text-violet-400" />
        <span className="text-sm font-semibold text-white">Chat com Agente IA</span>
        <Badge className="bg-emerald-900/30 text-emerald-300 text-[9px] ml-auto">Editor</Badge>
        {onToggleExpanded&&<Button variant="outline" size="sm" aria-label={expanded?'Reduzir Chat':'Ampliar Chat'} onClick={onToggleExpanded}>{expanded?'Reduzir Chat':'Ampliar Chat'}</Button>}
        {onClose && (
          <Button variant="ghost" size="sm" onClick={onClose} className="h-7 w-7 p-0">
            <X className="w-4 h-4" />
          </Button>
        )}
      </div>

      <div className="px-3 py-2 border-b border-slate-800 text-xs"><Button size="sm" variant="outline" disabled={sending} onClick={()=>practiceAction('recover')}>Recuperar prévia salva — sem IA</Button>{practiceJob?.state==='running'&&<p role="status" className="text-teal-200 mt-1">Preparação em andamento. Acompanhando a mesma consulta, sem repetir IA. Pode recuperar após reabrir o Chat.</p>}</div>

      <ScrollArea className="flex-1 min-h-0 min-w-0" ref={scrollRef}>
        <div className="p-3 space-y-3">
          {messages.length === 0 ? (
            <div className="space-y-3">
              <p className="text-xs text-slate-400 leading-relaxed">
                Peca alteracoes no curso em linguagem natural. Sugestoes:
              </p>
              <div className="space-y-1.5">
                {suggestions.map((s, i) => (
                  <button
                    key={i}
                    onClick={() => send(s)}
                    className="w-full text-left text-[11px] bg-slate-800/50 hover:bg-violet-900/20 border border-slate-700 hover:border-violet-600/40 rounded px-2.5 py-1.5 text-slate-300 transition-colors"
                    data-testid={`editor-chat-suggestion-${i}`}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <p className="text-[10px] text-slate-500 mt-2 leading-relaxed">
                Sombras em imagens podem ser aplicadas ou removidas neste chat, sem créditos de IA. Fundos e imagens internas de HTML/simuladores não são alterados.
              </p>
              <p className="text-[10px] text-slate-500 mt-2 leading-relaxed">
                Correções de texto exigem prévia e confirmação. Não editam texto dentro das imagens nem o Banco separado. As demais alterações usam o Reverter do Analisador de Estética.
              </p>
            </div>
          ) : (
            messages.map((m, i) => (
              <div key={i} className={`flex gap-2 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                {m.role === 'assistant' && (
                  <div className="w-6 h-6 rounded-full bg-violet-900/40 flex items-center justify-center shrink-0">
                    <Sparkles className="w-3 h-3 text-violet-300" />
                  </div>
                )}
                <div className={`${m.textPreview?.kind==='practice'?'w-full min-w-0':'max-w-[85%]'} rounded-lg px-3 py-2 text-xs leading-relaxed ${
                  m.role === 'user'
                    ? 'bg-cyan-900/30 text-cyan-100 border border-cyan-700/30'
                    : m.error
                      ? 'bg-rose-900/30 text-rose-200 border border-rose-700/30'
                      : 'bg-slate-800/60 text-slate-200 border border-slate-700'
                }`}>
                  <div className="whitespace-pre-wrap">{m.content}</div>
                  {m.practiceOffer&&<div className="mt-2 space-y-2 rounded border border-teal-700 p-2" data-testid="editor-practice-offer">
                    <p>{m.practiceOffer.sources.length} conceito(s) elegível(is). As edições locais são salvas antes de conferir as fontes.</p>
                    {m.practiceOffer.sources.map(source=><p key={source.sourceSlideId}>Slide {source.index+1} · {source.title} · fonte: {source.sourceKind}</p>)}
                    {m.practiceOffer.skipped.map((warning,j)=><p className="text-amber-200" key={j}>{warning}</p>)}
                    <label className="flex gap-2"><input type="checkbox" aria-label="Autorizar uma consulta IA para pausas" disabled={sending||pendingOffer!==m.practiceOffer.id} checked={pendingOffer===m.practiceOffer.id&&practiceConsent} onChange={e=>setPracticeConsent(e.target.checked)}/>Autorizo UMA consulta à IA de texto configurada, que pode consumir créditos. Não gera mídias nem aplica alterações.</label>
                    <Button disabled={sending||pendingOffer!==m.practiceOffer.id||!practiceConsent} onClick={()=>practiceAction('prepare',m.practiceOffer.id)}>Preparar prévia com IA</Button>
                    <EditorPracticeImport disabled={sending||pendingOffer!==m.practiceOffer.id} onImport={proposal=>practiceAction('import',m.practiceOffer.id,proposal)}/>
                  </div>}
                  {m.textPreview?.kind==='practice'&&<EditorPracticeReview key={m.textPreview.id} preview={m.textPreview} disabled={sending||pendingPreview!==m.textPreview.id} onAction={(action,rows)=>practiceAction(action,m.textPreview.id,rows)}/>}
                  {m.textPreview&&m.textPreview.kind!=='practice'&&<div className="mt-2 space-y-2" data-testid="text-correction-preview">
                    {m.textPreview.rows.map((row,j)=><div key={j} className="rounded border border-slate-600 p-2 break-words"><strong>{row.field} · {row.count}</strong><div className="whitespace-pre-wrap text-rose-200">Antes: {row.before}</div><div className="whitespace-pre-wrap text-emerald-200">Depois: {row.after}</div></div>)}
                    {m.textPreview.warnings.map((warning,j)=><p key={j} className="text-amber-200">{warning}</p>)}
                    {m.textPreview.kind==='didactic'&&m.textPreview.rows.slice(0,4).map((row,j)=><DidacticPreview key={j} row={row} projectId={projectId}/>)}
                    {m.textPreview.id&&<div className="flex gap-2 flex-wrap"><Button disabled={sending||pendingPreview!==m.textPreview.id} onClick={()=>confirmText(m.textPreview.id,'confirm',m.textPreview.kind)}>{m.textPreview.kind==='didactic'?'Confirmar destaques':'Confirmar correção'}</Button><Button variant="outline" disabled={sending||pendingPreview!==m.textPreview.id} onClick={()=>confirmText(m.textPreview.id,'cancel',m.textPreview.kind)}>{m.textPreview.kind==='didactic'?'Cancelar destaques':'Cancelar correção'}</Button></div>}
                  </div>}
                  {m.ops && m.ops.length > 0 && (
                    <div className="mt-2 pt-2 border-t border-slate-700/50 flex items-center gap-1.5 text-[10px] text-emerald-300">
                      <CheckCheck className="w-3 h-3" /> {m.ops.length} operacao(oes) aplicada(s)
                    </div>
                  )}
                </div>
                {m.role === 'user' && (
                  <div className="w-6 h-6 rounded-full bg-cyan-900/40 flex items-center justify-center shrink-0">
                    <UserIcon className="w-3 h-3 text-cyan-300" />
                  </div>
                )}
              </div>
            ))
          )}
          {sending && (
            <div className="flex items-center gap-2 text-xs text-violet-300 pl-8">
              <Loader2 className="w-3 h-3 animate-spin" /> Pensando...
            </div>
          )}
        </div>
      </ScrollArea>

      <div className="p-3 border-t border-slate-800 bg-slate-900/50">
        <div className="flex gap-2">
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
            }}
            placeholder="Ex: mude o titulo do slide 1 para Introducao..."
            rows={2}
            disabled={sending}
            className="flex-1 text-xs bg-slate-950 border-slate-700 text-slate-100 resize-none"
            data-testid="editor-chat-input"
          />
          <Button
            onClick={() => send()}
            disabled={sending || !input.trim()}
            size="sm"
            className="bg-violet-600 hover:bg-violet-700 self-end h-9"
            data-testid="editor-chat-send"
          >
            {sending ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
          </Button>
        </div>
        <p className="text-[9px] text-slate-500 mt-1.5">
          Salve edições pendentes antes de pedir alterações. Enter envia; Shift+Enter quebra linha. Use "slide 3".
        </p>
      </div>
    </div>
  );
}
