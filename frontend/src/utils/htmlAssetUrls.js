import { getApiUrl } from './apiUrl';
import { fitPptxDocument } from './didacticPptxViewport';

// Canvas elements and image tools must read the same file, including URLs
// saved with an old frontend origin before the API moved to its own host.
export function resolveSlideAssetUrl(src, backend = getApiUrl()) {
  if (typeof src !== 'string' || !src) return '';
  const base = (backend || '').replace(/\/+$/, '');
  const asset = src.match(/^https?:\/\/[^/]+(\/api\/(?:whiteboard\/file\/|projects\/[^/]+\/assets\/|assets\/).+)$/i);
  if (asset) return base + asset[1];
  return src.startsWith('/api/') ? base + src : src;
}

// Display-only normalization. Controlled activities also keep media URLs in
// JSON/JS string values, not just HTML src attributes. Resolve those strings
// against the backend before an opaque srcdoc iframe interprets them.
export const resolveHtmlAssetUrls = (html, backend = getApiUrl()) => {
  if (typeof html !== 'string') return '';
  html = fitPptxDocument(html);
  const base = (backend || '').replace(/\/+$/, '');
  if (!base) return html;
  const normalized = html.replace(
    /https?:\/\/[^/\s"']+(\/api\/(?:assets\/|projects\/))/g,
    '$1',
  );
  return normalized.replace(/(["'])\/api\//g, `$1${base}/api/`);
};
