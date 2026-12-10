// Read data only. Never evaluate saved assessment scripts or match by text/order.
export function assessmentSnapshot(element) {
  const config = element.assessmentConfig || {};
  if (Array.isArray(config.questions)) return config;
  const match = String(element.htmlContent || '').match(/<script\b[^>]*\bid=["']assessment-data["'][^>]*>([\s\S]*?)<\/script>/i);
  try {
    const saved = JSON.parse(match ? match[1] : 'null');
    if (Array.isArray(saved?.questions)) return { ...saved, ...config, questions: saved.questions };
  } catch (_) { /* Unsupported content must not be rewritten. */ }
  throw new Error('Não foi possível ler a avaliação existente. Nada foi alterado.');
}

function imageSignature(media) {
  if (!media) return '';
  const copy = { ...media };
  if (typeof copy.url === 'string') {
    try {
      const url = new URL(copy.url, 'https://image.local');
      url.searchParams.delete('astryx_image');
      copy.url = copy.url.startsWith('/') ? url.pathname + url.search + url.hash : url.href;
    } catch (_) { /* Keep invalid URLs unchanged for comparison. */ }
  }
  return JSON.stringify(copy, Object.keys(copy).sort());
}

export function previewBankImages(element, bank) {
  const snapshot = assessmentSnapshot(element);
  const changes = [];
  const missing = [];
  const questions = snapshot.questions.map((question, index) => {
    const matches = bank.filter(item => question.id && item.id === question.id);
    if (matches.length !== 1) { missing.push(index + 1); return question; }
    const media = matches[0].media;
    if (media?.kind !== 'image' || !media.url || imageSignature(media) === imageSignature(question.media)) return question;
    changes.push({ index: index + 1, title: question.title || question.prompt, previous: question.media, media });
    return { ...question, media: { ...media } };
  });
  return { config: { ...snapshot, questions }, changes, missing };
}

export function bankImagePatch(element, config) {
  const html = String(element.htmlContent || '');
  const pattern = /(<script\b[^>]*\bid=["']assessment-data["'][^>]*>)([\s\S]*?)(<\/script>)/i;
  if (!pattern.test(html)) throw new Error('Formato sem dados incorporados. Nada foi alterado; preserve a avaliação original.');
  // Preserve all authored CSS, runtime, colors and settings; replace data only.
  const htmlContent = html.replace(pattern, (_, start, data, end) => {
    const saved = JSON.parse(data);
    return start + JSON.stringify({ ...saved, questions: config.questions }).replace(/</g, '\\u003c') + end;
  });
  return { assessmentConfig: { ...element.assessmentConfig, questions: config.questions }, htmlContent };
}
