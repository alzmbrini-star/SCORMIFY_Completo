import { editorTextError } from './richTextSafety';

const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const transient = error => !error?.response || [408,425,429,500,502,503,504].includes(error.response.status);

function receiptError(message) {
  return Object.assign(new Error(message), { textPreviewReceipt: true });
}

// A paid POST is sent only by the explicit first click. Every check/recovery
// after a lost response is an authenticated GET of the very same receipt.
export async function trackEditorTextPreview(http, url, options, requestId, payload, wait = pause) {
  const deadline = Date.now() + 68000;
  let data;
  let notFound = 0;
  let reads = 0;
  if (payload) {
    try {
      data = (await http.post(url, { ...payload, requestId }, { ...options, timeout: 12000 })).data;
    } catch (error) {
      if (!transient(error)) throw receiptError(editorTextError(error));
    }
  }
  while (true) {
    if (data?.requestId === requestId) {
      if (data.state === 'ready') return data.content;
      if (data.state === 'failed' || data.state === 'unconfirmed') {
        throw receiptError(data.detail || 'O servidor não confirmou a geração. Nenhum pedido foi repetido.');
      }
    }
    if (Date.now() >= deadline || notFound >= 3) {
      throw receiptError('Não foi possível confirmar o resultado deste pedido. Use Consultar resultado — sem gerar para verificar a mesma tentativa. Seu rascunho foi mantido.');
    }
    if (data || reads > 0) await wait(2200);
    reads += 1;
    try {
      data = (await http.get(`${url}/${encodeURIComponent(requestId)}`, { ...options, timeout: 5500 })).data;
      notFound = 0;
    } catch (error) {
      data = undefined;
      if (error?.response?.status === 404) notFound += 1;
      else if (!transient(error)) throw receiptError(editorTextError(error));
    }
  }
}
