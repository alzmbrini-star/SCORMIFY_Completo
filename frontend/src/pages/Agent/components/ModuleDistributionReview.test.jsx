import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ModuleDistributionReview from './ModuleDistributionReview';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let container,root;
const plan={version:1,draftId:'draft',modules:[]};
const view={previewId:'review',totalSlides:172,activities:6,sourceItems:324,crossReferences:[],notice:'Preserva todos os slides.',modules:[{number:1,title:'Aprovado',slides:172,activities:6}]};
const saved={applied:true,totalSlides:172,modules:Array.from({length:8},(_,i)=>({number:i+1,title:'Módulo '+i}))};
const response=v=>({ok:true,json:async()=>v});
const button=t=>[...container.querySelectorAll('button')].find(e=>e.textContent===t);
async function input(value){await act(async()=>{const el=container.querySelector('textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(el,value);el.dispatchEvent(new Event('input',{bubbles:true}));});}
beforeEach(()=>{container=document.createElement('div');root=createRoot(container);global.fetch=jest.fn(async(url,opts)=>response(url.endsWith('-status')?{applied:false}:url.endsWith('-preview')?view:saved));});
afterEach(async()=>{await act(async()=>root.unmount());delete global.fetch;});
async function prepare(onApplied=jest.fn()){
 await act(async()=>root.render(<ModuleDistributionReview sessionId="draft" onApplied={onApplied}/>));
 await input(JSON.stringify(plan));await act(async()=>button('Conferir distribuição e preservação — sem aplicar').click());
}
test('initial load reads only status, not source content or writes',async()=>{
 await act(async()=>root.render(<ModuleDistributionReview sessionId="draft"/>));
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][0]).toContain('-status');expect(fetch.mock.calls[0][1].method).toBe('GET');
 expect(button('Conferir distribuição e preservação — sem aplicar').disabled).toBe(true);
});
test('preview only; apply requires explicit consent and double clicks write once',async()=>{
 const onApplied=jest.fn();await prepare(onApplied);
 const apply=button('Aplicar distribuição e guardar original — sem gerar');expect(apply.disabled).toBe(true);
 expect(container.textContent).toContain('172 slides existentes');
 expect(fetch.mock.calls.filter(([u])=>u.endsWith('-apply'))).toHaveLength(0);
 await act(async()=>container.querySelector('input[type=checkbox]').click());
 await act(async()=>{apply.click();apply.click();});
 expect(fetch.mock.calls.filter(([u])=>u.endsWith('-apply'))).toHaveLength(1);expect(onApplied).toHaveBeenCalledTimes(1);
 const write=fetch.mock.calls.find(([u])=>u.endsWith('-apply'));expect(JSON.parse(write[1].body)).toEqual({plan,previewId:'review',confirm:true});
 expect(container.textContent).toContain('8 módulos');
 expect(fetch.mock.calls.some(([u])=>u.includes('generate')||u.includes('approve-generation'))).toBe(false);
});
test('changing the map invalidates preview and consent',async()=>{
 await prepare();await input(JSON.stringify({...plan,version:2}));
 expect(container.querySelector('input[type=checkbox]')).toBeNull();expect(button('Aplicar distribuição e guardar original — sem gerar')).toBeUndefined();
});
test('saved state exposes original backup after reloading, not a second apply',async()=>{
 fetch.mockImplementation(async()=>response(saved));
 await act(async()=>root.render(<ModuleDistributionReview sessionId="draft"/>));
 expect(container.textContent).toContain('172 slides preservados');
 expect(button('Baixar cópia do rascunho original — JSON')).toBeDefined();expect(container.querySelector('textarea')).toBeNull();
 expect(fetch).toHaveBeenCalledTimes(1);
});
test('conflicting apply removes stale preview and never calls generation',async()=>{
 await prepare();fetch.mockImplementation(async()=>({ok:false,json:async()=>({detail:'O rascunho mudou.'})}));
 await act(async()=>container.querySelector('input[type=checkbox]').click());
 await act(async()=>button('Aplicar distribuição e guardar original — sem gerar').click());
 expect(container.querySelector('[role=alert]').textContent).toContain('O rascunho mudou');expect(container.querySelector('input[type=checkbox]')).toBeNull();
});
