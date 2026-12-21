import DOMPurify from 'dompurify';
import { stripEditorFontLink } from '../lib/timelineFonts';

const TEXT_TAGS = ['h1','h2','h3','h4','h5','h6','p','div','span','br','hr','strong','b','em','i','u','s','strike','del',
  'mark','small','code','pre','blockquote','sub','sup','ul','ol','li','table','thead','tbody','tfoot','tr','th','td','caption'];
const RICH_TAGS = [...TEXT_TAGS,'a','img','font','figure','figcaption','colgroup','col','section','article'];

export function cleanEditorFragment(markup, { generated = false } = {}) {
  if (typeof markup !== 'string') return '';
  return DOMPurify.sanitize(markup, {
    ALLOWED_TAGS: generated ? TEXT_TAGS : RICH_TAGS,
    ALLOWED_ATTR: generated ? ['colspan','rowspan','scope','start'] :
      ['id','style','class','width','height','align','dir','lang','title','href','target','rel','src','alt',
        'colspan','rowspan','scope','start','type','value','color','size','face'],
    ALLOW_DATA_ATTR: !generated,
    ALLOW_ARIA_ATTR: !generated,
    FORBID_TAGS: ['style','script','svg','math','template','iframe','object','embed','form','input'],
  });
}

export function hasRichText(markup) {
  const template = document.createElement('template');
  template.innerHTML = cleanEditorFragment(markup);
  return Boolean(template.content.textContent.replace(/[\u200B-\u200D\uFEFF]/g, '').trim() ||
    template.content.querySelector('img[src]:not([src=""]),hr'));
}

export function needsHtmlEditor(element) {
  const source = stripEditorFontLink(String(element?.htmlContent || ''));
  return Boolean(element?.assessmentConfig || element?.guidedActivity || element?.source === 'slidekiln' ||
    element?.isFullHtmlPage || /^__B64__:/i.test(source.trim()) ||
    /<!doctype\s+html|<(?:html|head|body|script|style|link|template|iframe|object|embed|form|canvas|video|audio|svg|button|input|textarea|select|details)\b|\bdata-(?:comic-reader|comic-course|astryx-slide|astryx-lesson|sim-engine)\s*=|<[^>]+\son[a-z]+\s*=/i.test(source));
}

export function validRichTextUrl(input, { image = false } = {}) {
  const url = String(input || '').trim();
  if (!url || /[\x00-\x1f\x7f\\]/.test(url)) return '';
  if (image && /^data:image\/(?:png|jpe?g|gif|webp);base64,[A-Za-z0-9+\/=]+$/i.test(url)) return url;
  if (!image && /^(?:mailto:|tel:|#)/i.test(url)) return url;
  if (/^\/(?!\/)|^assets\//i.test(url)) return url;
  try {
    const parsed = new URL(url);
    return /^https?:$/.test(parsed.protocol) && !parsed.username && !parsed.password ? url : '';
  } catch {
    return '';
  }
}

export function editorTextError(error) {
  const status = error?.response?.status;
  const detail = error?.response?.data?.detail;
  if (status === 401) return 'A sessão expirou. Copie o rascunho, entre novamente e volte ao Editor.';
  if (status === 403) return 'A solicitação foi recusada. Confira sua sessão e suas permissões no Editor.';
  if (status === 404 || status === 405) return 'A geração de texto não está disponível neste servidor.';
  if (status === 422) return 'Revise o pedido: ele deve ter entre 3 e 4.000 caracteres.';
  if (typeof detail === 'string' && detail.length <= 350 && detail.trim()) return detail;
  if (status === 429) return 'O limite de solicitações foi atingido. Aguarde antes de tentar novamente.';
  if (error?.code === 'ECONNABORTED' || error?.code === 'ETIMEDOUT' || status === 504) {
    return 'O servidor demorou a responder. Não foi possível confirmar se o texto chegou a ser gerado.';
  }
  if (!error?.response) return 'Não foi possível receber a resposta do servidor. Confira a conexão; o rascunho foi mantido.';
  return 'O servidor não concluiu a geração de texto. Seu rascunho foi mantido.';
}
