import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PilotContinuationDialog from './PilotContinuationDialog';
jest.mock('../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('./ui/dialog',()=>({Dialog:({children})=><div role="dialog">{children}</div>,DialogContent:({children})=><div>{children}</div>,DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>,DialogDescription:({children})=><p>{children}</p>}));
jest.mock('./ui/button',()=>({Button:({children,variant,...props})=><button {...props}>{children}</button>}));
jest.mock('../pages/Agent/components/PilotModulesPanel',()=>({PilotBudget:()=> <section>Orçamento de Storyboard e mídias</section>}));
const modules=[1,2,3].map(n=>({key:'m'+n,title:'Unidade '+n,unit:n,slides:4,activities:3,completed:n===1,canAppend:n>1}));
const options={name:'Piloto BU',preservedSlides:8,modules,runs:[],notice:'Revise pré-requisitos.'};
const preview={previewId:'scope',mode:'track',moduleNumbers:[1,3],omittedUnits:[2],preservedSlides:8,modules:[{...modules[0],outline:[]},{...modules[2],outline:[]}],estimate:{},teachingQuotes:[{moduleId:'m3',moduleTitle:'Unidade 3',estimatedBrl:.41,complete:true}],complete:true,totalBrl:4.15};
const result=data=>({ok:true,json:async()=>data});
let host,root,props;
const button=t=>[...document.querySelectorAll('button')].find(b=>b.textContent===t);
const check=t=>[...document.querySelectorAll('input[type="checkbox"]')].find(e=>e.getAttribute('aria-label')===t);
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);props={projectId:'target',onClose:jest.fn(),onBeforeReview:jest.fn().mockResolvedValue(),onSaved:jest.fn()};
 global.fetch=jest.fn(async url=>result(url.endsWith('options')?options:preview));});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.restoreAllMocks()});
async function mount(){await act(async()=>root.render(<PilotContinuationDialog {...props}/>));}
async function track(){await mount();await act(async()=>{const e=document.querySelector('select');e.value='track';e.dispatchEvent(new Event('change',{bubbles:true}));});}
test('full curriculum is read-only on opening and existing modules are protected in continuation mode',async()=>{
 await mount();expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][1].method).toBe('GET');
 expect(host.textContent).toContain('3 unidades');expect(check('Unidade 1').disabled).toBe(true);expect(check('Unidade 2').disabled).toBe(false);
 expect(props.onBeforeReview).not.toHaveBeenCalled();expect(props.onSaved).not.toHaveBeenCalled();
});
test('independent track can select nonconsecutive units without generation or target writes',async()=>{
 await track();expect(check('Unidade 1').disabled).toBe(false);
 await act(async()=>check('Unidade 3').click());await act(async()=>check('Unidade 1').click());
 await act(async()=>button('Preparar prévia e orçamento — sem gerar').click());
 const call=fetch.mock.calls.find(([u])=>u.endsWith('/preview'));expect(JSON.parse(call[1].body)).toEqual({moduleKeys:['m3','m1'],mode:'track'});
 expect(props.onBeforeReview).toHaveBeenCalledTimes(1);expect(host.textContent).toContain('unidades 1, 3');expect(host.textContent).toContain('4,15');
 expect(fetch.mock.calls.some(([u])=>u.includes('create')||u.includes('generate')||u.endsWith('/append'))).toBe(false);
 const create=button('Criar rascunho deste recorte — sem gerar');expect(create.disabled).toBe(true);
});
test('creating only a private plan requires confirmation and cannot double-submit',async()=>{
 await track();await act(async()=>check('Unidade 1').click());await act(async()=>check('Unidade 3').click());
 await act(async()=>button('Preparar prévia e orçamento — sem gerar').click());
 fetch.mockImplementation(async url=>result(url.endsWith('create')?{id:'child',url:'/agent?draft=child'}:options));
 const confirm=[...document.querySelectorAll('input[type="checkbox"]')].find(e=>!e.hasAttribute('aria-label'));
 await act(async()=>confirm.click());await act(async()=>{button('Criar rascunho deste recorte — sem gerar').click();button('Criar rascunho deste recorte — sem gerar').click();});
 expect(fetch.mock.calls.filter(([u])=>u.endsWith('/create'))).toHaveLength(1);
 expect(host.textContent).toContain('Rascunho salvo');expect(props.onSaved).not.toHaveBeenCalled();
 expect(fetch.mock.calls.some(([u])=>u.includes('generate')||u.endsWith('/append'))).toBe(false);
});
test('append needs a separate final preview and confirmation and saves pending Editor changes first',async()=>{
 const run={id:'child',step:'generated',projectId:'stage',continuation:{mode:'continue',moduleNumbers:[2]}};
 fetch.mockImplementation(async url=>result(url.endsWith('options')?{...options,runs:[run]}:url.endsWith('append-preview')?{previewId:'final',existingSlides:8,newSlides:4,totalSlides:12,slides:[{id:'n',title:'Nova lição'}],stagingUrl:'/editor/stage'}:{applied:true}));
 await mount();await act(async()=>button('Prévia de inclusão dos módulos prontos').click());
 expect(props.onBeforeReview).toHaveBeenCalledTimes(1);expect(button('Confirmar inclusão no piloto — sem gerar novamente').disabled).toBe(true);
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/append'))).toBe(false);
 const checkbox=[...document.querySelectorAll('input[type="checkbox"]')].find(e=>!e.hasAttribute('aria-label'));
 await act(async()=>checkbox.click());await act(async()=>button('Confirmar inclusão no piloto — sem gerar novamente').click());
 const call=fetch.mock.calls.find(([u])=>u.endsWith('/append'));expect(JSON.parse(call[1].body)).toEqual({confirm:true,sessionId:'child',previewId:'final'});
 expect(props.onSaved).toHaveBeenCalledTimes(1);
});
test('save failure prevents stale append review without paid calls',async()=>{
 props.onBeforeReview.mockRejectedValue(Error('Não foi possível salvar suas edições.'));
 await track();await act(async()=>check('Unidade 2').click());await act(async()=>button('Preparar prévia e orçamento — sem gerar').click());
 expect(host.textContent).toContain('Não foi possível salvar');expect(fetch).toHaveBeenCalledTimes(1);
});
