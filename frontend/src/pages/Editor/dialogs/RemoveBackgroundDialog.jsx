import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '../../../components/ui/dialog';
import { Button } from '../../../components/ui/button';
import { Loader2, Pipette, X, Check, Scissors, Wand2 } from 'lucide-react';
import { toast } from 'sonner';
import { authHeaders } from '../../../contexts/AuthContext';
import { getApiUrl } from '../../../utils/apiUrl';
import { resolveSlideAssetUrl } from '../../../utils/htmlAssetUrls';
import { DEFAULT_BACKGROUND_REMOVAL as defaults, removeColorBackground, sampleBackgroundColor } from '../../../utils/removeColorBackground';

const previewSize = { maxHeight: 'min(43dvh, 410px)', maxWidth: '100%', width: 'auto', height: 'auto' };
const transparency = {
  backgroundImage: 'conic-gradient(#334155 25%, #1e293b 0 50%, #334155 0 75%, #1e293b 0)',
  backgroundSize: '20px 20px',
};

export default function RemoveBackgroundDialog({ open, imageUrl, projectId, onApply, onClose }) {
  const [source, setSource] = useState(null);
  const [color, setColor] = useState({r: 255, g: 255, b: 255});
  const [options, setOptions] = useState(defaults);
  const [original, setOriginal] = useState(false);
  const [pickMode, setPickMode] = useState(false);
  const [processed, setProcessed] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [saving, setSaving] = useState(false);
  const originalCanvas = useRef(null);
  const resultCanvas = useRef(null);
  const session = useRef(null);
  const saveFlight = useRef(false);
  const savedCopy = useRef(null);
  const api = getApiUrl();

  useEffect(() => {
    if (!open) return;
    const active = {};
    session.current = active;
    savedCopy.current = null;
    setSource(null);
    setProcessed(null);
    setLoadError('');
    setSaveError('');
    setOriginal(false);
    setPickMode(false);
    setOptions(defaults);

    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      if (session.current !== active) return;
      try {
        const canvas = document.createElement('canvas');
        canvas.width = img.naturalWidth;
        canvas.height = img.naturalHeight;
        const ctx = canvas.getContext('2d', {willReadFrequently: true});
        ctx.drawImage(img, 0, 0);
        const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
        setColor(sampleBackgroundColor(pixels));
        setSource(pixels);
      } catch {
        setLoadError('Não foi possível ler a imagem original. Ela não foi modificada.');
      }
    };
    img.onerror = () => {
      if (session.current === active) setLoadError('Não foi possível carregar a imagem original. Nenhuma alteração foi feita.');
    };
    if (imageUrl) img.src = resolveSlideAssetUrl(imageUrl, api);
    else setLoadError('Esta imagem não tem um arquivo de origem disponível.');
    return () => {
      if (session.current === active) session.current = null;
      img.onload = null;
      img.onerror = null;
    };
  }, [open, imageUrl, api]);

  useEffect(() => {
    if (!open || !source || !originalCanvas.current) return;
    const canvas = originalCanvas.current;
    canvas.width = source.width;
    canvas.height = source.height;
    canvas.getContext('2d')?.putImageData(source, 0, 0);
  }, [open, source]);

  const settings = useMemo(() => ({source, color, options}), [source, color, options]);
  useEffect(() => {
    if (!open || !source) return;
    const frame = requestAnimationFrame(() => {
      const canvas = resultCanvas.current;
      if (!canvas) return;
      try {
        const {pixels, width, height, changed, left} = removeColorBackground(source, color, options);
        canvas.width = width;
        canvas.height = height;
        canvas.getContext('2d').putImageData(new ImageData(pixels, width, height), 0, 0);
        setLoadError('');
        setProcessed({settings, changed, left});
      } catch {
        setLoadError('Não foi possível calcular a prévia. A imagem original foi mantida.');
      }
    });
    return () => cancelAnimationFrame(frame);
  }, [open, source, color, options, settings]);

  const ready = Boolean(!loadError && processed?.settings === settings);
  const canApply = Boolean(ready && processed.changed && processed.left && !original && projectId && onApply);
  const loading = !source && !loadError;
  const hex = '#' + [color.r, color.g, color.b].map(value => value.toString(16).padStart(2, '0')).join('');

  const pickColor = event => {
    if (!pickMode || !source) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = Math.min(source.width - 1, Math.max(0, Math.floor((event.clientX - rect.left) * source.width / rect.width)));
    const y = Math.min(source.height - 1, Math.max(0, Math.floor((event.clientY - rect.top) * source.height / rect.height)));
    const i = (y * source.width + x) * 4;
    setColor({r: source.data[i], g: source.data[i + 1], b: source.data[i + 2]});
    setPickMode(false);
    setOriginal(false);
  };

  const close = () => {
    if (!saveFlight.current) onClose?.();
  };

  const apply = async () => {
    if (!canApply || saveFlight.current) return;
    const active = session.current;
    const canvas = resultCanvas.current;
    if (!active || !canvas) return;
    saveFlight.current = true;
    setSaving(true);
    setSaveError('');
    try {
      let url = savedCopy.current?.settings === settings ? savedCopy.current.url : '';
      if (!url) {
        const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
        if (!blob) throw new Error('Não foi possível preparar a cópia em PNG.');
        const form = new FormData();
        form.append('file', blob, 'fundo-removido.png');
        const headers = authHeaders();
        const response = await fetch(api + '/api/projects/' + encodeURIComponent(projectId) + '/media', {
          method: 'POST', headers, credentials: headers.Authorization ? 'same-origin' : 'include', body: form,
        });
        if (response.status === 401 || response.status === 403) {
          throw new Error('Confira sua sessão e a permissão para editar este curso.');
        }
        if (!response.ok) throw new Error('Não foi possível salvar a cópia da imagem.');
        const data = await response.json();
        url = data?.url;
        if (typeof url !== 'string' || !url.startsWith('/api/projects/' + projectId + '/assets/')) {
          throw new Error('O servidor não retornou o endereço da cópia.');
        }
        savedCopy.current = {settings, url};
      }
      if (session.current !== active) return;
      try {
        await onApply(url);
      } catch {
        throw new Error('A cópia foi salva, mas não foi possível vinculá-la à imagem do slide. A prévia foi mantida.');
      }
      toast.success('Fundo removido. O arquivo original foi mantido.');
      onClose?.();
    } catch (error) {
      if (session.current === active) setSaveError(error.message || 'Não foi possível aplicar o recorte.');
    } finally {
      saveFlight.current = false;
      setSaving(false);
    }
  };

  return (
    <Dialog open={Boolean(open)} onOpenChange={value => { if (!value) close(); }}>
      <DialogContent className="w-[94vw] max-w-4xl max-h-[90dvh] overflow-y-auto bg-slate-900 border-slate-700 text-white">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Scissors className="w-4 h-4 text-emerald-400" /> Remover Fundo
          </DialogTitle>
          <DialogDescription className="text-slate-400">
            Funciona melhor com fundos de cor uniforme. Compare o original e o resultado: detalhes claros do infográfico podem ter a mesma cor do fundo.
          </DialogDescription>
        </DialogHeader>

        {loadError && <p role="alert" className="text-sm text-amber-300">{loadError}</p>}
        <div className="grid md:grid-cols-[minmax(0,1fr)_235px] gap-4">
          <div className="min-w-0 space-y-2">
            <div className="flex gap-2" aria-label="Comparar imagem" role="group">
              <Button size="sm" type="button" variant={original ? 'default' : 'outline'} aria-pressed={original}
                disabled={!source || saving} onClick={() => setOriginal(true)}>Original</Button>
              <Button size="sm" type="button" variant={original ? 'outline' : 'default'} aria-pressed={!original}
                disabled={!source || saving} onClick={() => { setOriginal(false); setPickMode(false); }}>Resultado</Button>
            </div>
            <div className="flex min-h-32 items-center justify-center overflow-hidden rounded-lg border border-slate-700" style={transparency}>
              {loading && <p role="status" className="flex items-center gap-2 p-4 text-slate-300">
                <Loader2 className="w-5 h-5 animate-spin" /> Carregando imagem…
              </p>}
              {source && <>
                <canvas ref={originalCanvas} role="img" aria-label="Imagem original" style={previewSize}
                  onClick={pickColor} className={original ? (pickMode ? 'block cursor-crosshair' : 'block') : 'hidden'}
                  data-testid="bg-original-canvas" />
                <canvas ref={resultCanvas} role="img" aria-label="Prévia do recorte" style={previewSize}
                  className={!original && ready ? 'block' : 'hidden'} data-testid="bg-preview-canvas" />
                {!original && !ready && !loadError && <p role="status" className="p-4">Preparando a prévia…</p>}
              </>}
            </div>
            {ready && !processed.changed && <p role="status" className="text-xs text-slate-300">
              Nenhum pixel mudou. Escolha uma cor do fundo ou ajuste a tolerância.
            </p>}
            {ready && !processed.left && <p role="alert" className="text-xs text-amber-300">
              O recorte deixou a imagem vazia. Reduza a tolerância ou cancele.
            </p>}
          </div>

          <fieldset disabled={!source || saving} className="min-w-0 space-y-4">
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={options.edgesOnly} onChange={event =>
                setOptions(value => ({...value, edgesOnly: event.target.checked}))} className="mt-0.5" />
              Remover só áreas conectadas às bordas
            </label>
            {!options.edgesOnly && <p className="text-xs text-amber-300">A cor escolhida pode ser removida também do texto ou da ilustração.</p>}
            <div>
              <label htmlFor="bg-color" className="block text-xs font-medium text-slate-300 mb-2">Cor do fundo</label>
              <div className="flex items-center gap-2">
                <input id="bg-color" type="color" value={hex} onChange={event => {
                  const v = event.target.value;
                  setColor({r: parseInt(v.slice(1, 3), 16), g: parseInt(v.slice(3, 5), 16), b: parseInt(v.slice(5, 7), 16)});
                }} className="h-9 w-12 rounded cursor-pointer bg-transparent border border-slate-700" data-testid="bg-color-picker" />
                <code className="text-xs text-slate-300 flex-1">{hex.toUpperCase()}</code>
                <Button type="button" size="sm" variant={pickMode ? 'default' : 'outline'}
                  aria-label="Escolher cor na imagem original" aria-pressed={pickMode}
                  onClick={() => { setPickMode(value => !value); setOriginal(true); }} data-testid="bg-picker-btn">
                  <Pipette className="w-4 h-4" />
                </Button>
              </div>
              {pickMode && <p className="text-xs text-emerald-200 mt-1">Clique na cor de fundo da imagem original.</p>}
            </div>
            <label className="block text-xs text-slate-300">
              Tolerância · {options.tolerance}
              <input type="range" className="block mt-2 w-full accent-emerald-500" value={options.tolerance}
                onChange={event => setOptions(value => ({...value, tolerance: event.target.valueAsNumber}))}
                min={0} max={100} step={1} data-testid="bg-tolerance-slider" />
            </label>
            <label className="block text-xs text-slate-300">
              Suavidade das bordas · {options.softness}
              <input type="range" className="block mt-2 w-full accent-emerald-500" value={options.softness}
                onChange={event => setOptions(value => ({...value, softness: event.target.valueAsNumber}))}
                min={0} max={50} step={1} data-testid="bg-softness-slider" />
            </label>
            <Button type="button" size="sm" variant="outline" className="w-full" onClick={() => {
              if (source) setColor(sampleBackgroundColor(source));
              setOptions(defaults);
            }} data-testid="bg-reset-btn">
              <Wand2 className="w-3.5 h-3.5 mr-1" /> Restaurar padrões
            </Button>
          </fieldset>
        </div>
        {saveError && <p role="alert" className="text-sm text-red-300">{saveError}</p>}
        <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800">
          <Button type="button" variant="outline" onClick={close} disabled={saving} data-testid="bg-cancel-btn">
            <X className="w-4 h-4 mr-1" /> Cancelar
          </Button>
          <Button type="button" onClick={apply} disabled={!canApply || saving}
            className="bg-emerald-600 hover:bg-emerald-700" data-testid="bg-apply-btn">
            {saving ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : <Check className="w-4 h-4 mr-1" />}
            {saving ? 'Aplicando…' : 'Aplicar'}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
