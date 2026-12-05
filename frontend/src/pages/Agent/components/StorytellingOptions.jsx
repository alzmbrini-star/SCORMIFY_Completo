import React from 'react';
export default function StorytellingOptions({config,setConfig}){
 return <fieldset className="space-y-2 rounded-lg border border-slate-700 p-3" data-testid="storytelling-options">
  <legend className="px-1 text-sm font-medium">Abordagem do storyboard</legend>
  <label className="flex gap-2 text-sm"><input type="radio" name="narrative-mode" value="standard" checked={config.narrativeMode!=='storytelling'} onChange={()=>setConfig(p=>({...p,narrativeMode:'standard'}))}/>Abordagem atual — direta ao conteúdo</label>
  <label className="flex gap-2 text-sm"><input type="radio" name="narrative-mode" value="storytelling" checked={config.narrativeMode==='storytelling'} onChange={()=>setConfig(p=>({...p,narrativeMode:'storytelling'}))}/>Storytelling — aprender por uma história</label>
  {config.narrativeMode==='storytelling'&&<>
   <p className="text-xs text-slate-400">Situação ilustrativa → desafio → conceitos e fundamentos → aplicação → desfecho. Mantém os recursos habilitados: Quiz tradicional, avaliações com imagens e cenários. Não muda o estilo visual.</p>
   <label className="block text-xs">Contexto da história (opcional)
    <textarea maxLength={1500} rows={3} className="mt-1 w-full rounded bg-slate-800 p-2 text-sm" value={config.storytellingContext||''} placeholder="Ex.: família organizando as contas; equipe lidando com um prazo apertado…" onChange={e=>{const value=e.target.value;setConfig(p=>({...p,storytellingContext:value}));}}/>
   </label>
   <p className="text-xs text-slate-400">Revise e edite a Estrutura e o Storyboard antes de aprovar. A geração de texto usa a IA já configurada; mídias e seus créditos continuam na etapa Mídia. Esta escolha não altera cursos salvos.</p>
  </>}
 </fieldset>;
}
