import React, {useEffect, useRef, useState} from 'react';
import motion from '../../lib/timelineMotion';

export default function EffectIntensity({config, onChange}) {
  const value = motion.intensity(config), [draft, setDraft] = useState(value * 100);
  const pending = useRef(value), committed = useRef(value);
  useEffect(() => { pending.current = committed.current = value; setDraft(value * 100); }, [value]);
  const commit = () => {
    if (pending.current !== committed.current) {
      committed.current = pending.current;
      onChange(pending.current);
    }
  };
  return <label className="block w-full">Intensidade do movimento: {Math.round(draft)}%
    <input type="range" aria-label="Intensidade dos efeitos" min="25" max="300" step="5" value={draft}
      aria-valuetext={`${Math.round(draft)}%; 100% mantém o movimento original`}
      className="block w-full h-6 accent-cyan-500"
      onInput={e => { const n = Number(e.currentTarget.value); pending.current = n / 100; setDraft(n); }}
      onPointerUp={commit} onKeyUp={e => { if (e.key !== 'Escape') commit(); }} onBlur={commit}
      onPointerCancel={() => { pending.current = committed.current; setDraft(committed.current * 100); }}
      onKeyDown={e => { if (e.key === 'Escape') { e.preventDefault(); pending.current = committed.current; setDraft(committed.current * 100); } }}/>
    <span className="block text-muted-foreground">100% preserva o efeito original. Ajusta deslocamento, zoom e rotação; não muda opacidade, duração ou posição salva.</span>
  </label>;
}
