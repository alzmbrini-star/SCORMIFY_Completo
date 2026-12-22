import React, { useEffect, useRef, useState } from 'react';
import { UserRound } from 'lucide-react';
import { authFetch } from '../contexts/AuthContext';
import { getApiUrl } from '../utils/apiUrl';

const MIN_VISIBLE_FRACTION = 0.25;
const MAX_ACTIVE_LOOKUPS = 2;
const queuedLookups = [];
let activeLookups = 0;

function drainLookups() {
  while (activeLookups < MAX_ACTIVE_LOOKUPS && queuedLookups.length) {
    const { url, signal, resolve } = queuedLookups.shift();
    if (signal.aborted) {
      resolve(null);
      continue;
    }
    activeLookups++;
    // A card that scrolls away can skip a queued lookup. An already-started
    // request still occupies its slot until it completes or times out.
    const transport = new AbortController();
    const timeout = setTimeout(() => transport.abort(), 12000);
    Promise.resolve()
      .then(() => authFetch(url, { signal: transport.signal }))
      .then(res => res.ok ? res.json() : null)
      .then(resolve, () => resolve(null))
      .finally(() => {
        clearTimeout(timeout);
        activeLookups--;
        drainLookups();
      });
  }
}

function lookupThumbnail(url, signal) {
  return new Promise(resolve => {
    queuedLookups.push({ url, signal, resolve });
    drainLookups();
  });
}

function httpsUrl(value) {
  if (typeof value !== 'string' || !value) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? value : null;
  } catch {
    return null;
  }
}

function LookThumbnail({ avatarId, name, initialUrl, recover, recoverWhenVisible, className, testId }) {
  const fallbackRef = useRef(null);
  const [visible, setVisible] = useState(false);
  const [originalFailed, setOriginalFailed] = useState(false);
  const [recovered, setRecovered] = useState(null);
  const [replacementFailed, setReplacementFailed] = useState(false);
  const needsPreview = !initialUrl || originalFailed;
  const shouldRecover = recover || (recoverWhenVisible && visible);

  useEffect(() => {
    const node = fallbackRef.current;
    if (!recoverWhenVisible || !node || !needsPreview || recovered ||
        typeof IntersectionObserver !== 'function') return;
    const observer = new IntersectionObserver(([entry]) => {
      setVisible(Boolean(entry?.isIntersecting && entry.intersectionRatio >= MIN_VISIBLE_FRACTION));
    }, { threshold: MIN_VISIBLE_FRACTION });
    observer.observe(node);
    return () => observer.disconnect();
  }, [recoverWhenVisible, needsPreview, recovered]);

  useEffect(() => {
    if (!shouldRecover || !avatarId || !needsPreview || recovered) return;
    const controller = new AbortController();
    const url = `${getApiUrl()}/api/heygen/avatars/${encodeURIComponent(avatarId)}/thumbnail`;
    lookupThumbnail(url, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      const replacement = httpsUrl(data?.preview_image_url);
      setRecovered({ url: replacement !== initialUrl ? replacement : null });
    });
    return () => controller.abort();
  }, [avatarId, initialUrl, needsPreview, shouldRecover, recovered]);

  const src = needsPreview ? (!replacementFailed ? recovered?.url : null) : initialUrl;
  if (src) {
    return <img src={src} alt={name} className={className} data-testid={testId}
      loading={recover ? 'eager' : 'lazy'} decoding="async" referrerPolicy="no-referrer"
      onError={() => needsPreview ? setReplacementFailed(true) : setOriginalFailed(true)} />;
  }

  const updating = shouldRecover && avatarId && !recovered;
  const label = updating ? 'Buscando miniatura…' : 'Miniatura indisponível';
  return (
    <div ref={fallbackRef} role="img" aria-label={`${label}: ${name}`} title={label}
      className={`${className} flex flex-col items-center justify-center gap-1 bg-muted text-muted-foreground`}>
      <UserRound aria-hidden="true" className="h-6 w-6 shrink-0" />
      <span aria-hidden="true" className="px-1 text-center text-[9px] leading-tight">{label}</span>
    </div>
  );
}

export function HeygenAvatarThumbnail({ avatar, recover = false, recoverWhenVisible = false, className, testId }) {
  const url = httpsUrl(avatar.preview_image_url);
  // Reset the error and retry state for a different look or refreshed catalog URL.
  return <LookThumbnail key={JSON.stringify([avatar.avatar_id, url])}
    avatarId={avatar.avatar_id} name={avatar.avatar_name || 'Avatar HeyGen'}
    initialUrl={url} recover={recover} recoverWhenVisible={recoverWhenVisible} className={className} testId={testId} />;
}
