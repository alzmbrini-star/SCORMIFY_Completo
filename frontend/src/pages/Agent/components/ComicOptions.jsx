import React from 'react';
import ComicCast from './ComicCast';

export const defaultCharacters=[
 {name:'Lucas',role:'Pessoa que aprende com o desafio',appearance:'Adulto, cabelo castanho curto, camisa azul'},
 {name:'Dani',role:'Colega que participa das decisões',appearance:'Adulta, cabelo castanho preso, blusa mostarda'},
];
export default function ComicOptions({config,setConfig,sessionId}){
 if(config.visualCourseMode!=='comic_course')return null;
 const options=config.comicOptions||{};
 const characters=options.characters||defaultCharacters;
 const update=(key,value)=>setConfig(previous=>({...previous,comicOptions:{...previous.comicOptions,[key]:value}}));
 function character(index,key,value){update('characters',characters.map((p,i)=>i===index?{...p,[key]:value}:p));}
 return <fieldset className="space-y-3 rounded-xl border border-amber-600 bg-amber-950/20 p-4" data-testid="comic-options">
  <legend className="font-semibold">Curso em Quadrinhos · HQ</legend>
  <p className="text-sm">Cada slide de conteúdo terá 2 ou 3 quadros, diálogos separados das ilustrações e uma decisão com feedback após Conferir. Os personagens são recorrentes; quizzes, avaliações e cenários habilitados continuam separados.</p>
  <label className="block text-sm">Contexto da história<textarea aria-label="Contexto da HQ" rows={3} maxLength={1500} value={options.context||''} onChange={e=>update('context',e.target.value)} className="block w-full rounded bg-slate-800 p-2"/></label>
  {characters.map((person,i)=><div key={i} className="grid gap-2 rounded border border-slate-700 p-3 md:grid-cols-3">
   {[['name','Nome',60],['role','Papel na história',160],['appearance','Aparência recorrente',300]].map(([key,label,max])=><label key={key} className="text-xs">{label}<input aria-label={`${label} do personagem ${i+1}`} maxLength={max} value={person[key]||''} onChange={e=>character(i,key,e.target.value)} className="mt-1 w-full rounded bg-slate-800 p-2"/></label>)}
   {characters.length>2&&<button type="button" className="text-xs underline" onClick={()=>update('characters',characters.filter((_,n)=>n!==i))}>Remover personagem {i+1}</button>}
  </div>)}
  <button type="button" disabled={characters.length>=6} className="rounded border px-3 py-2 text-sm disabled:opacity-50" onClick={()=>update('characters',[...characters,{name:'',role:'',appearance:''}])}>Adicionar personagem</button>
  {sessionId&&<ComicCast key={sessionId} sessionId={sessionId} characters={characters}/>}
  <p className="text-xs text-amber-200">Selecionar o modo não gera nada. Estrutura e Storyboard usam as chamadas de texto do Agente e sua aprovação própria. Revise os quadros no Storyboard e confirme a prévia. Depois confira e aprove o orçamento em reais na Mídia: uma imagem por quadro, ou Sem mídia. Não há geração automática ao abrir a prévia. A consistência visual das imagens precisa de revisão humana.</p>
  <p className="text-xs text-slate-300">Disponível para novos cursos redigidos no Agente, não para converter cursos existentes ou originais fiéis. Não combine com layouts alternativos ou pequenos blocos. Prévia/HTML/SCORM mantêm a decisão clicável; não constitui nota de avaliação nem histórico por assunto.</p>
 </fieldset>;
}
