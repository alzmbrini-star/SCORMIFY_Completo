import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PedagogyReview from './PedagogyReview';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../../components/ui/dialog',()=>({Dialog:({open,children})=>open?<div role="dialog">{children}</div>:null,DialogContent:({children})=><div>{children}</div>,DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>,DialogDescription:({children})=><p>{children}</p>}));
const structure={modules:[{id:'m',title:'Unidade 1',slides:[]}]};
const report={needsTeaching:1,notice:'Triagem, não nota.',modules:[{id:'m',title:'Unidade 1',sourceWords:7,teachingSlides:3,reasons:['Falta explicação.']}]};
let host,root;
const button=t=>[...document.querySelectorAll('button')].find(b=>b.textContent===t);
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);
 global.fetch=jest.fn(async url=>({ok:true,json:async()=>url.endsWith('pedagogy-review')?{report}:{}}));});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.restoreAllMocks()});
test('mount only diagnoses; existing course and pilot remain protected',async()=>{
 fetch.mockImplementation(async()=>({ok:true,json:async()=>({report:{...report,projectProtected:true}})}));
 await act(async()=>root.render(<PedagogyReview sessionId="d" structure={structure} onSaved={jest.fn()}/>));
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][1].method).toBe('GET');
 expect(host.textContent).toContain('Somente diagnóstico');expect(host.querySelector('button')).toBeNull();
});
test('grouping preview does not save until author confirms it',async()=>{
 const saved=jest.fn();fetch.mockImplementation(async url=>({ok:true,json:async()=>url.endsWith('pedagogy-review')?{report}:{structure,previewId:'p',applied:false}}));
 await act(async()=>root.render(<PedagogyReview sessionId="d" structure={structure} onSaved={saved}/>));
 await act(async()=>button('Prévia de agrupamento e composição — sem IA').click());
 expect(saved).not.toHaveBeenCalled();expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({});
 const apply=button('Confirmar proposta revisada no rascunho — sem gerar curso');expect(apply.disabled).toBe(true);
 await act(async()=>document.querySelector('[role="dialog"] input[type="checkbox"]').click());
 await act(async()=>{apply.click();apply.click()});
 expect(fetch.mock.calls.filter(([,v])=>v.body?.includes('"confirm":true'))).toHaveLength(1);
 expect(saved).toHaveBeenCalledWith(structure);
 expect(fetch.mock.calls.some(([u])=>/generate|draft-propose/.test(u))).toBe(false);
});
test('quote is read only and unavailable tariff cannot start paid proposal',async()=>{
 fetch.mockImplementation(async url=>({ok:true,json:async()=>url.endsWith('pedagogy-review')?{report}:{quote:{id:'q',moduleId:'m',complete:false,reason:'Cotação indisponível',exchange:{}}}}));
 await act(async()=>root.render(<PedagogyReview sessionId="d" structure={structure} onSaved={jest.fn()}/>));
 await act(async()=>button('Orçar explicações, exemplo e prática — sem chamar IA').click());
 expect(document.body.textContent).toContain('Cotação indisponível');
 expect(button('Aprovar custo e preparar UMA proposta — sem aplicar').disabled).toBe(true);
 expect(fetch.mock.calls.some(([u])=>/draft-propose|draft-apply|generate/.test(u))).toBe(false);
});

test('written recovery validates separately without repeating failed paid proposal or applying',async()=>{
 const saved=jest.fn();const quote={id:'q',moduleId:'m',revision:'rev',complete:true,exchange:{},estimatedBrl:.41};
 fetch.mockImplementation(async url=>({ok:true,json:async()=>url.endsWith('pedagogy-review')?{report}:url.endsWith('pedagogy-draft-import')?{run:{id:'written_1',status:'completed',source:'written_import',lessons:[]}}:{quote,run:{id:'failed',status:'failed',error:'Tentativa anterior'}}}));
 await act(async()=>root.render(<PedagogyReview sessionId="d" structure={structure} onSaved={saved}/>));
 await act(async()=>button('Orçar explicações, exemplo e prática — sem chamar IA').click());
 const textarea=host.querySelector('textarea[aria-label="Proposta pedagógica escrita em JSON"]');
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(textarea,'{"lessons":[]}');textarea.dispatchEvent(new Event('input',{bubbles:true}));});
 const importButton=button('Validar proposta escrita — custo zero');expect(importButton.disabled).toBe(true);
 await act(async()=>host.querySelector('details input[type="checkbox"]').click());
 await act(async()=>{importButton.click();importButton.click()});
 expect(fetch.mock.calls.filter(([u])=>u.endsWith('pedagogy-draft-import'))).toHaveLength(1);
 expect(JSON.parse(fetch.mock.calls.find(([u])=>u.endsWith('pedagogy-draft-import'))[1].body)).toEqual({confirm:true,moduleId:'m',revision:'rev',lessons:[]});
 expect(fetch.mock.calls.some(([u])=>/draft-propose|draft-apply|generate/.test(u))).toBe(false);
 expect(saved).not.toHaveBeenCalled();expect(host.textContent).toContain('nenhuma chamada de IA nesta importação');
});
