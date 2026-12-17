import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PilotModulesPanel,{PilotStoryboardGate,PilotBudget} from './PilotModulesPanel';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../../components/ui/dialog',()=>({Dialog:({open,children})=>open?<div role="dialog">{children}</div>:null,DialogContent:({children})=><div>{children}</div>,DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>,DialogDescription:({children})=><p>{children}</p>}));
jest.mock('../../../components/ui/button',()=>({Button:({children,variant,...props})=><button {...props}>{children}</button>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let container,root;
const modules=[{key:'one',number:1,title:'Primeiro',slides:3,activities:1},{key:'two',number:2,title:'Segundo',slides:4,activities:2}];
const estimate={id:'quote',complete:true,estimatedBrl:5,knownSubtotalBrl:5,reusedStoryboard:0,
 storyboard:{complete:true,brl:2,quantity:3,basis:'Provisão'},media:{items:[{kind:'image',quantity:3,label:'Imagens',brl:3}]},exchange:{available:true,rate:5,asOfDate:'2026-12-14',source:'Teste'}};
const view={previewId:'preview',pilot:{selectedModules:1,originalModules:2,selectedSlides:3,originalSlides:7},estimate,modules:[{...modules[0],outline:[{id:'s',type:'content',title:'Conceito original'}]}]};
const response=data=>({ok:true,json:async()=>data});
const button=text=>Array.from(container.querySelectorAll('button')).find(b=>b.textContent===text);
beforeEach(()=>{container=document.createElement('div');root=createRoot(container);global.fetch=jest.fn(async url=>response(url.endsWith('pilot-options')?{modules}:url.endsWith('pilot-preview')?view:url.endsWith('pilot-review')?{estimate,attemptUsed:false}:{id:'child',url:'/agent?draft=child'}));});
afterEach(async()=>{await act(async()=>root.unmount());delete global.fetch;});
async function prepare(){await act(async()=>root.render(<PilotModulesPanel sessionId="source" structure={{}}/>));await act(async()=>container.querySelector('input[type=checkbox]').click());await act(async()=>button('Preparar prévia e orçamento — sem gerar').click());}
test('mount and selection do not generate or create; preview sends only selected module',async()=>{
 await prepare();expect(container.textContent).toContain('1 de 2 módulos');expect(container.textContent).toContain('Conceito original');
 const post=fetch.mock.calls.find(([u])=>u.endsWith('pilot-preview'));expect(JSON.parse(post[1].body)).toEqual({moduleKeys:['one']});
 expect(fetch.mock.calls.some(([u])=>/generate|pilot-create/.test(u))).toBe(false);
 await act(async()=>button('Fechar sem gerar').click());expect(container.querySelector('[role=dialog]')).toBeNull();
});
test('creating isolated draft needs explicit confirmation and never starts generation',async()=>{
 await prepare();const create=button('Criar rascunho piloto — sem gerar');expect(create.disabled).toBe(true);
 await act(async()=>container.querySelector('[role=dialog] input').click());await act(async()=>{create.click();create.click();});
 expect(fetch.mock.calls.filter(([u])=>u.endsWith('pilot-create')).length).toBe(1);
 const call=fetch.mock.calls.find(([u])=>u.endsWith('pilot-create'));expect(JSON.parse(call[1].body)).toEqual({moduleKeys:['one'],previewId:'preview',confirm:true});
 expect(container.querySelector('a').getAttribute('href')).toBe('/agent?draft=child');
 expect(fetch.mock.calls.some(([u])=>u.includes('generate'))).toBe(false);
});
test('Storyboarding gate consults only; requires separate approval before callback',async()=>{
 const generate=jest.fn();await act(async()=>root.render(<PilotStoryboardGate sessionId="child" onGenerate={generate}/>));
 await act(async()=>button('Consultar orçamento do Storyboard piloto — sem gerar').click());expect(generate).not.toHaveBeenCalled();
 const apply=button('Aprovar orçamento e gerar Storyboard do piloto');expect(apply.disabled).toBe(true);
 await act(async()=>container.querySelector('input').click());await act(async()=>{apply.click();apply.click();});
 expect(generate).toHaveBeenCalledTimes(1);
 expect(fetch.mock.calls.filter(([u])=>u.endsWith('pilot-approve-storyboard')).length).toBe(1);
});
test('missing text prices prevent paid approval',async()=>{
 fetch.mockImplementation(async()=>response({estimate:{...estimate,complete:false,missing:['Preço'],storyboard:{...estimate.storyboard,complete:false,brl:null}},attemptUsed:false}));
 await act(async()=>root.render(<PilotStoryboardGate sessionId="child" onGenerate={jest.fn()}/>));await act(async()=>button('Consultar orçamento do Storyboard piloto — sem gerar').click());
 expect(container.querySelector('input').disabled).toBe(true);expect(button('Aprovar orçamento e gerar Storyboard do piloto').disabled).toBe(true);
 expect(container.textContent).toContain('A confirmar');
});

test('HQ outline budget displays honest range without generation or approval',async()=>{
 const planning={...estimate,media:{planningOnly:true,items:[{kind:'content_image',quantity:3,quantityRange:{min:2,max:3},label:'Ilustrações HQ',brl:3}]}};
 await act(async()=>root.render(<PilotBudget estimate={planning}/>));
 expect(container.textContent).toContain('2–3 imagens (total usa o máximo)');
 expect(container.textContent).toContain('sem criar ou validar cenas inexistentes');
 expect(fetch).not.toHaveBeenCalled();expect(container.querySelector('button')).toBeNull();
});
