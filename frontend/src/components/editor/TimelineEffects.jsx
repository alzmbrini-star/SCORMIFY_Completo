import React, {useEffect,useState} from 'react';
import motion from '../../lib/timelineMotion';
import {ensureTimelineFonts, SPECIAL_FONTS} from '../../lib/timelineFonts';

export default function TimelineEffects({element,onUpdate}) {
  const [fontError,setFontError]=useState(false);
  useEffect(()=>{let mounted=true;ensureTimelineFonts().catch(()=>{if(mounted)setFontError(true);});return()=>{mounted=false;};},[]);
  if (!element || !motion.supports(element)) return null;
  const config=element.timelineMotion || {version:1,entrance:'none',emphasis:'none',exit:'none',duration:.6};
  const update=(key,value)=>onUpdate({timelineMotion:{...config,version:1,[key]:value}});
  return <fieldset className="space-y-2 p-2 border border-border rounded text-xs" data-testid="timeline-effects">
    <legend>Efeitos prontos e fontes</legend>
    {element.type==='html'&&<p>Texto formatado: a animação move o bloco inteiro e preserva a formatação e os links. Não anima palavras separadamente.</p>}
    {fontError&&<p role="alert">Não foi possível carregar as fontes especiais. Confira a conexão e reabra o Editor antes de escolher uma fonte especial.</p>}
    <label className="flex gap-2 items-center"><input type="checkbox" aria-label="Usar efeitos da timeline" checked={motion.enabled(element)||false}
      onChange={e=>onUpdate({timelineMotion:e.target.checked?{...config,version:1}:null})}/>Usar efeitos da timeline</label>
    {motion.enabled(element)&&<div className="flex gap-2 flex-wrap">
      {[['entrance','Entrada',motion.entrances],['emphasis','Destaque',[['pulse','Pulso suave']]],['exit','Saída',motion.exits]].map(([key,label,options])=><label key={key}>{label}
        <select aria-label={label+' da timeline'} value={config[key]||'none'} onChange={e=>update(key,e.target.value)} className="block bg-background border rounded p-1">
          <option value="none">Nenhum</option>{options.map(([id,name])=><option key={id} value={id}>{name}</option>)}
        </select></label>)}
      <label>Duração do efeito (s)<input aria-label="Duração do efeito da timeline" className="block bg-background border rounded p-1 w-20" type="number" min="0.1" max="3" step="0.1" value={config.duration??.6}
        onChange={e=>{const n=Number(e.target.value);if(Number.isFinite(n)&&n>=.1&&n<=3)update('duration',n);}}/></label>
    </div>}
    {element.type==='text'&&<label className="block">Fonte especial (incorporada na exportação)
      <select aria-label="Fonte especial da timeline" className="block bg-background border rounded p-1" value={SPECIAL_FONTS.includes(element.style?.fontFamily)?element.style.fontFamily:''}
        onChange={e=>onUpdate({style:{...element.style,fontFamily:e.target.value||null}})}>
        <option value="">Fonte padrão / outras fontes em Properties</option>{SPECIAL_FONTS.map(f=><option key={f} value={f}>{f}</option>)}
      </select>
      <span className="block text-lg" style={{fontFamily:element.style?.fontFamily||'inherit'}}>Prévia: Aprender, criar e transformar.</span>
    </label>}
    <p className="text-muted-foreground">Arraste o clipe para mudar início e fim. Os efeitos novos substituem os efeitos antigos deste elemento enquanto ativados. Textos dentro de uma imagem de PPT/Gamma não são separados. Movimento reduzido é respeitado na prévia e nos players.</p>
  </fieldset>;
}
