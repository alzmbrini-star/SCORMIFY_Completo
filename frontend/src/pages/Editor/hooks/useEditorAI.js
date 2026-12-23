import { useRef, useState } from 'react';
import axios from 'axios';
import { toast } from 'sonner';
import { getApiUrl } from '../../../utils/apiUrl';
import { authHeaders } from '../../../contexts/AuthContext';
import { sanitizeHtmlContent, stripDomainFromAssetUrls, resolveAssetUrls } from '../../../utils/htmlUtils';
import { cleanEditorFragment, editorTextError, hasRichText, needsHtmlEditor, validRichTextUrl } from '../../../utils/richTextSafety';
import { trackEditorTextPreview } from '../../../utils/editorTextPreviewJob';

export function useEditorAI({ currentProject, currentSlide, addElement, updateElement, fetchProject }) {
  const [showRichTextDialog, setShowRichTextDialog] = useState(false);
  const [richTextContent, setRichTextContent] = useState('');
  const [richTextGenerating, setRichTextGenerating] = useState(false);
  const [richTextImageGenerating, setRichTextImageGenerating] = useState(false);
  const [editingHtmlElementId, setEditingHtmlElementId] = useState(null);
  const [editingHtmlSlideId, setEditingHtmlSlideId] = useState(null);
  const [rtfSaveFailed, setRtfSaveFailed] = useState(false);
  const [richTextSaving, setRichTextSaving] = useState(false);
  const textFlight = useRef(false), imageFlight = useRef(false), saveFlight = useRef(false), draftTarget = useRef(null);
  const textReceipts = useRef(new Map());

  const API_URL = getApiUrl();

  const generateTextWithAI = async (prompt, { recoverOnly = false, newRequest = false } = {}) => {
    const instruction = String(prompt || '').trim();
    if (instruction.length < 3 || instruction.length > 4000) {
      throw new Error('Descreva o texto em 3 a 4.000 caracteres.');
    }
    if (textFlight.current) return null;
    textFlight.current = true;
    setRichTextGenerating(true);
    try {
      const sourceSlide = (currentProject?.course?.slides || [])
        .find(slide => slide.id === draftTarget.current?.slideId) || currentSlide;
      const slideContext = [
        currentProject?.name,
        sourceSlide?.title,
        ...(sourceSlide?.elements || []).filter(element => !needsHtmlEditor(element)).map((element) =>
          String(element?.htmlContent || element?.content || element?.text || '').slice(0, 3500)
        ),
      ]
        .filter(Boolean)
        .join('\n')
        .replace(/<[^>]+>/g, ' ')
        .replace(/\s+/g, ' ')
        .slice(0, 3000);
      const headers = authHeaders({ 'Content-Type': 'application/json' });
      const key = JSON.stringify([currentProject?.id, sourceSlide?.id, draftTarget.current?.elementId, instruction]);
      const previous = textReceipts.current.get(key);
      if (recoverOnly && !previous) throw Object.assign(new Error('Nenhum pedido registrado para este texto nesta janela.'), { textPreviewReceipt: true });
      const submit = !recoverOnly && (newRequest || !previous);
      const requestId = submit ? crypto.randomUUID() : previous;
      if (submit) textReceipts.current.set(key, requestId);
      const raw = await trackEditorTextPreview(axios, `${API_URL}/api/ai/text-preview-jobs`, {
        headers, withCredentials: !headers.Authorization,
      }, requestId, submit ? { prompt: instruction, context: slideContext || undefined, format: 'html' } : null);
      const content = cleanEditorFragment(raw, { generated: true });
      if (hasRichText(content)) return content;
      throw Object.assign(new Error('A resposta não trouxe texto utilizável. Seu rascunho foi mantido.'), { textPreviewReceipt: true });
    } catch (err) {
      if (err?.textPreviewReceipt) throw err;
      throw new Error(editorTextError(err));
    } finally {
      textFlight.current = false;
      setRichTextGenerating(false);
    }
  };

  const generateImageWithAI = async (prompt) => {
    const instruction = String(prompt || '').trim();
    if (!instruction) throw new Error('Descreva a imagem antes de gerar.');
    if (imageFlight.current) return null;
    imageFlight.current = true;
    setRichTextImageGenerating(true);
    try {
      const headers = authHeaders({ 'Content-Type': 'application/json' });
      const {data} = await axios.post(`${API_URL}/api/ai/generate-image`, {
        prompt: instruction,
        size: '1024x1024',
        projectId: draftTarget.current?.projectId || currentProject?.id || undefined,
      }, {
        headers, withCredentials: !headers.Authorization,
      });
      const url = validRichTextUrl(data?.imageUrl, {image: true});
      const embedded = validRichTextUrl(data?.imageBase64, {image: true});
      const previewData = embedded.startsWith('data:image/') ? embedded : '';
      if (data?.success && (url || previewData)) {
        return {url, previewData, ...(data.assetId ? {assetId: data.assetId} : {})};
      }
      throw new Error('Nenhum arquivo de imagem utilizável foi recebido.');
    } finally {
      imageFlight.current = false;
      setRichTextImageGenerating(false);
    }
  };

  const saveEditorImageToGallery = async ({ assetId, prompt, existing = false }) => {
    const target = draftTarget.current;
    if (existing && (!target?.elementId || target.projectId !== currentProject?.id)) {
      throw new Error('O bloco não está salvo no curso.');
    }
    const savedSource = existing ? {projectId: target.projectId, slideId: target.slideId, elementId: target.elementId} : undefined;
    const headers = authHeaders({ 'Content-Type': 'application/json' });
    const response = await axios.post(`${API_URL}/api/ai/images/${encodeURIComponent(assetId)}/gallery`,
      { prompt, savedSource }, { headers, withCredentials: !headers.Authorization, timeout: 15000 });
    if (!response.data?.saved) throw new Error('O salvamento na Galeria não foi confirmado.');
  };

  const handleAddRichTextToSlide = async () => {
    if (saveFlight.current) return;
    const cleanContent = stripDomainFromAssetUrls(sanitizeHtmlContent(cleanEditorFragment(richTextContent)));
    if (!hasRichText(cleanContent)) {
      toast.error('Escreva ou gere um texto primeiro');
      return;
    }
    const target = draftTarget.current;
    const targetSlide = currentProject?.course?.slides?.find(s => s.id === target?.slideId);
    if (!targetSlide || target?.projectId !== currentProject?.id) {
      setRtfSaveFailed(true);
      toast.error('O slide original não está mais disponível. Copie o rascunho antes de fechar.');
      return;
    }
    if (target.elementId && !targetSlide.elements?.some(e => e.id === target.elementId &&
        e.htmlContent === target.original && !needsHtmlEditor(e))) {
      setRtfSaveFailed(true);
      toast.error('O bloco original mudou ou foi removido. O rascunho foi mantido; nenhum bloco foi criado.');
      return;
    }
    saveFlight.current = true;
    setRichTextSaving(true);
    try {
      if (target.elementId) {
        await updateElement(target.slideId, target.elementId, { htmlContent: cleanContent });
        toast.success('Texto atualizado!');
      } else {
        await addElement(target.slideId, { type: 'html', x: 50, y: 50, width: 600, height: 400, htmlContent: cleanContent });
        toast.success('Texto adicionado ao slide!');
      }
      setRtfSaveFailed(false);
      setShowRichTextDialog(false);
      setRichTextContent('');
      setEditingHtmlElementId(null);
      setEditingHtmlSlideId(null);
      draftTarget.current = null;
    } catch (err) {
      setRtfSaveFailed(true);
      const status = err?.response?.status;
      if (status === 401) toast.error('A sessão expirou. Copie o rascunho antes de entrar novamente.');
      else if (status === 403) toast.error('Você não tem permissão para salvar neste curso. O rascunho foi mantido.');
      else if (status === 404 || status === 409) toast.error('O slide ou bloco mudou. Copie o rascunho e confira a versão atual.');
      else toast.error('Não foi possível confirmar o salvamento. Copie o rascunho e confira o slide antes de tentar novamente.');
    } finally {
      saveFlight.current = false;
      setRichTextSaving(false);
    }
  };

  const handleEditHtmlElement = (element) => {
    if (saveFlight.current) return;
    if (element.type === 'html' && currentProject?.id && currentSlide?.id) {
      if (needsHtmlEditor(element)) {
        toast.info('Este bloco tem uma página ou interação própria. Use Editar código HTML para preservar o conteúdo.');
        return;
      }
      draftTarget.current = {projectId:currentProject.id,slideId:currentSlide.id,elementId:element.id,original:element.htmlContent};
      setRichTextContent(cleanEditorFragment(resolveAssetUrls(element.htmlContent || '')));
      setEditingHtmlElementId(element.id);
      setEditingHtmlSlideId(currentSlide?.id);
      setRtfSaveFailed(false);
      setShowRichTextDialog(true);
    }
  };

  const handleOpenRichText = () => {
    if (saveFlight.current || !currentProject?.id || !currentSlide?.id) return;
    draftTarget.current = {projectId:currentProject.id,slideId:currentSlide.id};
    setRichTextContent('');
    setEditingHtmlElementId(null);
    setEditingHtmlSlideId(null);
    setRtfSaveFailed(false);
    setShowRichTextDialog(true);
  };

  const handleCloseRichText = () => {
    if (saveFlight.current) return;
    draftTarget.current = null;
    setShowRichTextDialog(false);
    setRichTextContent('');
    setEditingHtmlElementId(null);
    setEditingHtmlSlideId(null);
    setRtfSaveFailed(false);
  };

  return {
    showRichTextDialog, setShowRichTextDialog,
    richTextContent, setRichTextContent,
    richTextGenerating, richTextImageGenerating, richTextSaving,
    editingHtmlElementId, editingHtmlSlideId,
    rtfSaveFailed,
    generateTextWithAI, generateImageWithAI, saveEditorImageToGallery,
    handleAddRichTextToSlide, handleEditHtmlElement,
    handleOpenRichText, handleCloseRichText,
  };
}
