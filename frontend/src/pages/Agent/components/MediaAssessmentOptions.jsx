import React from 'react';

export function assessmentMediaSettings(slide, media = {}, defaultImages = true) {
  const planned = slide.assessmentRequest || (slide.guidedActivity?.questions ? {questionCount:slide.guidedActivity.questions.length,images:defaultImages,adaptiveMode:slide.guidedActivity.adaptiveMode} : null);
  const inherited=planned?.adaptiveMode===true || slide.adaptiveMode===true;
  return media.interactiveAssessment ? {...(inherited?{adaptiveMode:true}:{}),...media.interactiveAssessment} : {enabled: !!planned,
    questionCount: planned?.questionCount || 3, images: planned?.images !== false, ...(inherited?{adaptiveMode:true}:{})};
}

export function assessmentMediaSummary(storyboard, mediaConfig) {
  return (storyboard?.slides || []).reduce((total,slide,index)=>{
    const settings=assessmentMediaSettings(slide,mediaConfig[String(index)] || {},storyboard.guidedPath?.assessmentImages !== false);
    if (settings.enabled && slide.assessmentRequest?.presentation!=='traditional') {
      const count=slide.guidedActivity?.questions?.length || settings.questionCount;
      total.assessments+=1; total.questions+=count;
      if(settings.images)total.images+=count;
    }
    return total;
  },{assessments:0,questions:0,images:0});
}

export default function MediaAssessmentOptions({slide, media, onChange, defaultImages=true}) {
  const guided = !!slide.guidedActivity?.questions;
  if (!guided && !slide.assessmentRequest && !['content','quiz'].includes(slide.type)) return null;
  const settings = assessmentMediaSettings(slide, media, defaultImages);
  const update = values => onChange({...settings, ...values});
  if(slide.assessmentRequest?.presentation==='traditional')return <section className="border border-amber-500/40 bg-amber-950/20 rounded-lg p-3 space-y-3" aria-label="Quiz tradicional">
    <label className="flex gap-2"><input type="checkbox" checked={settings.enabled} onChange={e=>onChange({enabled:e.target.checked,questionCount:settings.questionCount,images:false})}/>Incluir Quiz tradicional</label>
    <p className="text-sm">Componente Quiz, fontes de 24 px, alternativas, pontuação e feedback. Não usa o painel de Avaliação com Imagens nem deixa uma coluna de imagem vazia.</p>
    {settings.enabled&&<label>Quantidade de questões<input aria-label="Quantidade de questões do Quiz tradicional" type="number" min="1" max="10" value={settings.questionCount} onChange={e=>onChange({enabled:true,questionCount:Number(e.target.value),images:false})} className="ml-3 w-20 bg-slate-900 border rounded p-1"/></label>}
    <p className="text-xs text-amber-200">Questões novas têm orçamento textual próprio. A Avaliação com Imagens e o Cenário são atividades distintas, configuradas separadamente.</p>
  </section>;
  return <section className="rounded-lg border border-teal-500/40 bg-teal-950/30 p-3 space-y-3" aria-label="Avaliações interativas com imagens">
    {guided ? <strong className="text-sm text-teal-200">Avaliação interativa do percurso</strong> : <label className="flex gap-2 items-center text-sm text-teal-100"><input type="checkbox" checked={settings.enabled} onChange={e=>update({enabled:e.target.checked})}/>{slide.type === 'quiz' ? 'Converter este Quiz em Avaliação interativa' : slide.assessmentRequest ? 'Incluir esta Avaliação interativa' : 'Acrescentar Avaliação interativa após este slide'}</label>}
    {(guided || settings.enabled) && <>
      {!guided && <label className="block text-sm">Quantidade de questões<input aria-label="Quantidade de questões da avaliação" type="number" min="1" max="10" value={settings.questionCount} onChange={e=>update({questionCount:Number(e.target.value)})} className="ml-3 w-20 rounded border border-slate-600 bg-slate-900 p-1"/></label>}
      <label className="flex gap-2 items-center text-sm"><input type="checkbox" checked={settings.images} onChange={e=>update({images:e.target.checked})}/>Gerar imagem IA para cada questão</label>
      <label className="flex gap-2 items-center text-sm"><input type="checkbox" checked={settings.adaptiveMode===true} onChange={e=>update({adaptiveMode:e.target.checked})}/>Avaliação adaptativa: ajustar dificuldade e oferecer reforço após erros</label>
      <p className="text-xs text-amber-200">Usa créditos na geração do curso, não ao marcar esta opção. Imagens no material de apoio e na biblioteca; questões no Banco. Falhas de imagem não apagam as questões. Conteúdo e capturas originais são preservados.</p>
      {!slide.assessmentRequest && !guided && !slide.assessmentActivity && slide.type==='content' && <label className="flex gap-2 text-sm"><input type="checkbox" aria-label="Usar conteúdo completo do módulo na avaliação" checked={settings.contextScope==='module'} onChange={e=>update({contextScope:e.target.checked?'module':'slide'})}/>Usar conteúdo completo do módulo, não apenas esta tela. Recalcula o orçamento sem gerar.</label>}
      {!slide.assessmentRequest && !guided && <p className="text-xs text-slate-300">{settings.contextScope==='module'?'O orçamento mostrará as telas vinculadas e medirá o contexto integral do módulo.':'As questões usarão o conteúdo desta tela.'} Somente confirmar Mídia após aprovar os custos inicia a produção. Revise no Editor antes de distribuir.</p>}
    </>}
  </section>;
}
