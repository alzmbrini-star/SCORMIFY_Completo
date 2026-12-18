import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import RemainingCostCard from './RemainingCostCard';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
Object.defineProperty(globalThis,'crypto',{configurable:true,value:{randomUUID:()=> '00000000-0000-4000-8000-000000000001'}});
test('saved-game recovery requires explicit consent and uses the original recovery only',async()=>{
 const host=document.createElement('div');document.body.appendChild(host);const root=createRoot(host),resume=jest.fn();
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({estimate:{},generationRecovery:{available:true,id:'original',reusedImages:7,reusedScenarios:1,pendingNarrationCharacters:4004,remainingEstimatedBrl:1.84,ceilingBrl:4.41,savedGameProposal:[{gameIndex:5,title:'Jogo salvo',questions:[{id:'q',question:'Pergunta salva'}]}]}})}));
 await act(async()=>root.render(<RemainingCostCard sessionId="s" mediaConfig={{}} onResumeBudget={resume}/>));
 await act(async()=>{await new Promise(resolve=>setTimeout(resolve,360))});
 const button=[...host.querySelectorAll('button')].find(b=>b.textContent.startsWith('Retomar apenas'));
 expect(button.disabled).toBe(true);
 await act(async()=>host.querySelector('[aria-label="Reutilizar perguntas salvas no jogo"]').click());
 await act(async()=>button.click());expect(resume).toHaveBeenCalledWith('original',true);expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>root.unmount());host.remove();
});
test('quote uses saved-script metadata and never approves or generates on mount',async()=>{
 const host=document.createElement('div');document.body.appendChild(host);const root=createRoot(host);
 const estimate={id:'q',complete:true,estimatedBrl:4.41,suggestedReserveBrl:.88,items:[{kind:'narration_character',label:'Narração',quantity:4004,brl:1.84}],
 narration:{slides:10,characters:4004,source:'saved-script'},exchange:{available:true,rate:5.7407},pricing:{},notice:'Consulta sem geração'};
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({estimate})}));
 const media={'0':{type:'ai_image'}};
 await act(async()=>{root.render(<RemainingCostCard sessionId="draft" mediaConfig={media}/>)});
 await act(async()=>{await new Promise(resolve=>setTimeout(resolve,360))});
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][0]).toBe('/api/agent/sessions/draft/remaining-cost-estimate');
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({mediaConfig:media,includeAssessmentImages:false});
 expect(host.textContent).toContain('10 roteiros salvos completos');expect(host.textContent).toContain('4,41');
 expect(Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Registrar aprovação')).disabled).toBe(true);
 await act(async()=>root.unmount());host.remove();
});

test('module binding quote exposes exact source membership and tokens without writing',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 const estimate={id:'module-q',totalSlides:38,assessmentBindingRevision:'b'.repeat(64),complete:true,estimatedBrl:24,items:[],pricing:{assessment_text:{inputTokenCap:9000}},
  assessmentBindings:[{afterSlide:23,sourceSlideId:'last-lesson',sourceSlideIds:['a','b','c'],moduleName:'Portal',sourceSlideNumbers:[21,22,23],textSlideIds:['a','b','c'],contextTokens:4500,contextHash:'a'.repeat(64)}]};
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({estimate,protocol:'module-assessment-plan-v1',requestId:crypto.randomUUID(),generated:false,aiCalls:0})}));
 await act(async()=>root.render(<RemainingCostCard sessionId="draft" mediaConfig={{'22':{interactiveAssessment:{enabled:true,contextScope:'module'}}}}/>));
 await act(async()=>{await new Promise(resolve=>setTimeout(resolve,360))});
 expect(host.textContent).toContain('telas 21, 22, 23');expect(host.textContent).toContain('4500 tokens');expect(host.textContent).toContain('9000 tokens');
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][0]).toContain('module-assessment-plan');
 expect(fetch.mock.calls[0][1].cache).toBe('no-store');expect(JSON.parse(fetch.mock.calls[0][1].body).requestId).toBe(crypto.randomUUID());
 expect(Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Registrar aprovação')).disabled).toBe(true);
 fetch.mockResolvedValueOnce({ok:true,json:async()=>({saved:true,generated:false,aiCalls:0,boundAssessments:1,preservedSlides:38})});
 await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent.startsWith('Salvar somente vínculos')).click());
 expect(fetch).toHaveBeenCalledTimes(2);expect(fetch.mock.calls[1][0]).toContain('save-module-assessment-bindings');
 expect(JSON.parse(fetch.mock.calls[1][1].body).bindingRevision).toBe('b'.repeat(64));
 expect(host.textContent).toContain('38 slides preservados');expect(host.textContent).toContain('Sem questões, mídias ou aprovação de gastos.');
 await act(async()=>root.unmount());host.remove();
});

test.each(['legacy','wrong-request','missing-module'])('rejects %s quote without showing a final budget or save/approve buttons',async bad=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 const response={protocol:'module-assessment-plan-v1',requestId:crypto.randomUUID(),generated:false,aiCalls:0,
  estimate:{complete:true,estimatedBrl:23.84,assessmentBindingRevision:'a'.repeat(64),assessmentBindings:[]}};
 if(bad==='legacy')delete response.protocol;
 if(bad==='wrong-request')response.requestId='outdated';
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>response}));
 await act(async()=>root.render(<RemainingCostCard sessionId="s" mediaConfig={{'18':{interactiveAssessment:{enabled:true,contextScope:'module'}}}}/>));
 await act(async()=>{await new Promise(resolve=>setTimeout(resolve,360))});
 expect(host.textContent).toContain('consulta antiga ou incompleta');expect(host.textContent).not.toContain('23,84');
 expect(host.querySelectorAll('button')).toHaveLength(0);expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>root.unmount());host.remove();
});
