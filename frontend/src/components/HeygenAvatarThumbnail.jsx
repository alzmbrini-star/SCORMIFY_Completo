import React, { useEffect, useState } from 'react';
import { UserRound } from 'lucide-react';
import { authFetch } from '../contexts/AuthContext';
import { getApiUrl } from '../utils/apiUrl';

function httpsUrl(value) {
  if (typeof value !== 'string' || !value) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? value : null;
  } catch {
    return null;
  }
}

function LookThumbnail({ avatarId, name, initialUrl, recover, className, testId }) {
  const [originalFailed, setOriginalFailed] = useState(false);
  const [recovered, setRecovered] = useState(null);
  const [replacementFailed, setReplacementFailed] = useState(false);
  const needsPreview = !initialUrl || originalFailed;

  useEffect(() => {
    if (!recover || !avatarId || !needsPreview || recovered) return;
    const controller = new AbortController();
    const url = `${getApiUrl()}/api/heygen/avatars/${encodeURIComponent(avatarId)}/thumbnail`;
    authFetch(url, { signal: controller.signal })
      .then(res => res.ok ? res.json() : null)
      .then(data => {
        if (controller.signal.aborted) return;
        const replacement = httpsUrl(data?.preview_image_url);
        setRecovered({ url: replacement !== initialUrl ? replacement : null });
      })
      .catch(() => {
        if (!controller.signal.aborted) setRecovered({ url: null });
      });
    return () => controller.abort();
  }, [avatarId, initialUrl, needsPreview, recover, recovered]);

  const src = needsPreview ? (!replacementFailed ? recovered?.url : null) : initialUrl;
  if (src) {
    return <img src={src} alt={name} className={className} data-testid={testId}
      loading={recover ? 'eager' : 'lazy'} decoding="async" referrerPolicy="no-referrer"
      onError={() => needsPreview ? setReplacementFailed(true) : setOriginalFailed(true)} />;
  }

  const updating = recover && avatarId && !recovered;
  const label = updating ? 'Buscando miniatura…' : 'Miniatura indisponível';
  return (
    <div role="img" aria-label={`${label}: ${name}`} title={label}
      className={`${className} flex flex-col items-center justify-center gap-1 bg-muted text-muted-foreground`}>
      <UserRound aria-hidden="true" className="h-6 w-6 shrink-0" />
      <span aria-hidden="true" className="px-1 text-center text-[9px] leading-tight">{label}</span>
    </div>
  );
}

export function HeygenAvatarThumbnail({ avatar, recover = false, className, testId }) {
  const url = httpsUrl(avatar.preview_image_url);
  // Reset the error and retry state for a different look or refreshed catalog URL.
  return <LookThumbnail key={JSON.stringify([avatar.avatar_id, url])}
    avatarId={avatar.avatar_id} name={avatar.avatar_name || 'Avatar HeyGen'}
    initialUrl={url} recover={recover} className={className} testId={testId} />;
}
