import React, {useEffect,useState} from 'react';
import motion from '../../lib/timelineMotion';
import {ensureTimelineFonts, SPECIAL_FONTS} from '../../lib/timelineFonts';

export default function TimelineEffects({element,onUpdate,slideDuration=10}) {
  const [fontError,setFontError]=useState(false);
  useEffect(()=>{let mounted=true;setFontError(false);if(element?.type==='text')ensureTimelineFonts().catch(()=>{if(mounted)setFontError(true);});return()=>{mounted=false;};},[element?.type]);
  if (!element || !motion.supports(element)) return null;
  const config=element.timelineMotion || {version:1,entrance:'none',emphasis:'none',exit:'none',duration:.6};
  const update=(key,value)=>onUpdate({timelineMotion:{...config,version:1,[key]:value}});
  const budget=motion.timing(element,slideDuration);
  const seconds=n=>n.toFixed(2).replace('.',',');
  return <fieldset className="space-y-2 p-2 border border-border rounded text-xs" data-testid="timeline-effects">
    <legend>Efeitos prontos e fontes</legend>
    {motion.annotationShape(element)&&<div className="space-y-2 border-b pb-2" data-testid="annotation-shape-controls">
      <label className="flex gap-2 items-center"><input type="checkbox" aria-label="Preencher forma" checked={motion.annotationFill(element)!=='none'} onChange={e=>onUpdate({fillColor:e.target.checked?'#7c3aed':'none'})}/>Preencher forma</label>
      <label className="block">Cor de preenchimento<input type="color" aria-label="Cor de preenchimento da forma" className="block h-8 w-full max-w-48" disabled={motion.annotationFill(element)==='none'} value={motion.annotationFill(element)==='none'?'#7c3aed':motion.annotationFill(element)} onInput={e=>onUpdate({fillColor:e.currentTarget.value})}/></label>
      <label className="flex gap-2 items-center"><input type="checkbox" aria-label="Incluir forma nas exportações em slides" checked={element.includeInExport===true} onChange={e=>onUpdate({includeInExport:e.target.checked})}/>Incluir nas exportações HTML/SCORM em slides</label>
      <p>O preenchimento não altera o contorno. Quadrados são retângulos com lados iguais. Os pontos e o tamanho do objeto são mantidos.</p>
    </div>}
    {element.type==='html'&&<p>Texto formatado: a animação move o bloco inteiro e preserva a formatação e os links. Não anima palavras separadamente.</p>}
    {fontError&&<p role="alert">Não foi possível carregar as fontes especiais. Confira a conexão e reabra o Editor antes de escolher uma fonte especial.</p>}
    <label className="flex gap-2 items-center"><input type="checkbox" aria-label="Usar efeitos da timeline" checked={motion.enabled(element)||false}
      onChange={e=>onUpdate({timelineMotion:e.target.checked?{...config,version:1}:null})}/>Usar efeitos da timeline</label>
    {motion.enabled(element)&&<div className="flex gap-2 flex-wrap">
      {[['entrance','Entrada',motion.entrances],['emphasis','Destaque',motion.emphases],['exit','Saída',motion.exits]].map(([key,label,options])=><label key={key}>{label}
        <select aria-label={label+' da timeline'} value={config[key]||'none'} onChange={e=>update(key,e.target.value)} className="block bg-background border rounded p-1">
          <option value="none">Nenhum</option>{options.map(([id,name])=><option key={id} value={id}>{name}</option>)}
        </select></label>)}
      <label>Duração solicitada (s)<input aria-label="Duração do efeito da timeline" className="block bg-background border rounded p-1 w-20" type="number" min="0.1" max="3" step="0.1" value={config.duration??.6}
        onChange={e=>{const n=Number(e.target.value);if(Number.isFinite(n)&&n>=.1&&n<=3)update('duration',n);}}/></label>
    </div>}
    {motion.enabled(element)&&<div data-testid="timeline-motion-budget" className="text-muted-foreground">
      <p>Tempo efetivo: entrada {seconds(budget.entranceDuration)} s · destaque {seconds(budget.emphasisDuration)} s · saída {seconds(budget.exitDuration)} s. Clipe: {seconds(budget.length)} s.</p>
      {budget.adjusted&&<p>Ajuste automático na reprodução para caber no clipe{budget.emphasisDuration>0?' e reservar o destaque':''}. A duração solicitada permanece salva.</p>}
      {budget.short&&<p role="status" className="text-amber-500">{budget.skipped?'Clipe muito curto: o destaque foi omitido para evitar um movimento rápido demais.':'Clipe curto: o destaque foi reduzido.'} Aumente o clipe para pelo menos {seconds(budget.recommended)} s para um destaque completo.</p>}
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
