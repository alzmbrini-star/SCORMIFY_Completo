import React,{useEffect,useId,useRef,useState} from 'react';

const parse=value=>{const text=String(value??'').trim().replace(',','.');if(!text)return null;const n=Number(text);return Number.isFinite(n)?n:null;};

// Draft locally; save once on release/keyboard completion/blur, never on mount.
export default function DurationControl({value,onChange,min=.1,max=3,step=.1,label='Duração (s)',inputLabel='Duração em segundos',sliderLabel='Ajustar duração',disabled=false,className='',inputTestId,sliderTestId}){
  const id=useId(),[draft,setDraft]=useState(String(value)),[error,setError]=useState('');
  const editing=useRef(false),pointerActive=useRef(false),cancelled=useRef(false),pending=useRef(String(value)),committed=useRef(parse(value));
  const original=parse(value),lower=Math.min(min,original??min),upper=Math.max(max,original??max);
  useEffect(()=>{if(!editing.current&&!pointerActive.current){pending.current=String(value);setDraft(String(value));committed.current=parse(value);setError('');}},[value]);
  const set=value=>{pending.current=String(value);setDraft(String(value));setError('');};
  const commit=()=>{
    editing.current=false;const n=parse(pending.current);
    if(n===null||n<lower||n>upper){setError(`Informe uma duração entre ${lower.toLocaleString('pt-BR')} e ${upper.toLocaleString('pt-BR')} segundos.`);return;}
    set(n);if(n!==committed.current){committed.current=n;onChange(n);}
  };
  const cancel=()=>{editing.current=false;pending.current=String(value);setDraft(String(value));committed.current=parse(value);setError('');};
  const current=parse(draft),thumb=Math.max(lower,Math.min(upper,current??original??lower));
  return <div className={`min-w-0 ${className}`} data-testid="duration-control">
    <label htmlFor={id} className="block text-xs text-muted-foreground">{label}</label>
    <div className="flex items-center gap-2 min-w-0">
      <input type="range" aria-label={sliderLabel} min={lower} max={upper} step={step} value={thumb} disabled={disabled}
        aria-valuetext={`${thumb.toLocaleString('pt-BR')} segundos`} data-testid={sliderTestId}
        className="block flex-1 min-w-0 h-6 accent-cyan-500 cursor-pointer disabled:cursor-not-allowed"
        onPointerDown={()=>{pointerActive.current=true;cancelled.current=false;editing.current=true;}}
        onInput={e=>{if(!cancelled.current)set(e.currentTarget.value);}}
        onPointerUp={()=>{pointerActive.current=false;if(cancelled.current){cancelled.current=false;cancel();}else commit();}}
        onPointerCancel={()=>{pointerActive.current=false;cancelled.current=true;cancel();}} onBlur={()=>{pointerActive.current=false;commit();}}
        onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();cancelled.current=pointerActive.current;cancel();}else editing.current=true;}}
        onKeyUp={e=>{if(e.key!=='Escape')commit();}}/>
      <input id={id} type="text" inputMode="decimal" aria-label={inputLabel} value={draft} disabled={disabled} data-testid={inputTestId}
        aria-invalid={!!error} aria-describedby={error?id+'-error':undefined} title="Segundos; aceita vírgula ou ponto."
        className="bg-background border rounded px-2 h-7 w-16 min-w-0 text-xs shrink-0"
        onFocus={()=>{editing.current=true;}} onChange={e=>set(e.target.value)} onBlur={commit}
        onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();commit();}if(e.key==='Escape'){e.preventDefault();cancel();}}}/>
      <span className="text-xs text-muted-foreground">s</span>
    </div>
    {error&&<p id={id+'-error'} role="alert" className="text-xs text-red-400">{error}</p>}
  </div>;
}
