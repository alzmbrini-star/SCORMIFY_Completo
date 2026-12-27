import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ComicCast from './ComicCast';

jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:h=>({...h,Authorization:'Bearer fixture'})}));

global.IS_REACT_ACT_ENVIRONMENT=true;
const data=[{name:'Ana',role:'Guia',appearance:'Azul'},{name:'Beto',role:'Colega',appearance:'Verde'}];
const base='/api/agent/sessions/draft/comic-cast';
const saved={people:[{name:'Ana',photos:[{id:'photoA'},{id:'photoB'}]}]};
const empty={people:[]};
const review={style:'HQ editorial',characters:[{...data[0],photos:saved.people[0].photos,portraitCount:1,estimatedBrl:.83,quoteId:'quoteAna'},
  {...data[1],photos:[],portraitCount:0}],portraitCount:1,estimatedUsd:.16464,estimatedBrl:.83,
  exchange:{available:true,asOfDate:'2026-12-22'},model:'gemini-3-pro-image',size:'1K',source:'https://aistudio.google.com/docs/pricing'};
let root,host;
let calls;
beforeEach(async()=>{
 calls=[];
 global.fetch=jest.fn(async (url,options)=>{
  calls.push([url,options]);
  if(url.endsWith('/portraits'))return {ok:true,json:async()=>({portraits:[]})};
  if(url.endsWith('/photoA')||url.endsWith('/photoB')){
   return options.method==='DELETE'?{ok:true,json:async()=>empty}:{ok:false};
  }
  if(url.endsWith('/preview'))return {ok:true,json:async()=>review};
  return {ok:true,json:async()=>options.method==='POST'?saved:empty};
 });
 host=document.createElement('div');document.body.append(host);root=createRoot(host);
 await act(async()=>root.render(<ComicCast sessionId="draft" characters={data}/>));
});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();});
const button=name=>[...host.querySelectorAll('button')].find(b=>b.textContent===name);
const click=async name=>act(async()=>button(name).click());

test('reads only when opened, requires permission, uploads multiple references and previews without generation',async()=>{
 expect(calls).toHaveLength(0);
 await click('Fichas de personagens com fotos · prévia e orçamento');
 expect(calls.map(c=>c[0])).toEqual([base+'/photos',base+'/portraits']);
 const fileInput=host.querySelector('fieldset input[type="file"]');
 const permit=host.querySelector('fieldset input[type="checkbox"]');
 const up=button('Anexar fotos de Ana');
 expect(fileInput.multiple).toBe(true);
 await act(async()=>{
  Object.defineProperty(fileInput,'files',{configurable:true,value:[
    new File(['one'],'fixture1.jpg',{type:'image/jpeg'}),new File(['two'],'fixture2.png',{type:'image/png'}),
  ]});
  fileInput.dispatchEvent(new Event('change',{bubbles:true}));
 });
 expect(up.disabled).toBe(true);
 await act(async()=>permit.click());
 await click('Anexar fotos de Ana');
 const uploaded=calls.find(([url,o])=>url===base+'/photos'&&o.method==='POST')[1];
 expect(uploaded.headers['Content-Type']).toBeUndefined();
 expect(uploaded.body.getAll('photos')).toHaveLength(2);
 expect(uploaded.body.get('permission')).toBe('yes');
 expect(host.textContent).toContain('Ana · 2/3 fotos');
 await click('Preparar prévia e orçamento — sem gerar');
 expect(host.textContent).toContain('1 caricatura(s) prevista(s)');
 expect(host.textContent).toMatch(/R\$\s*0,83/);
 expect(calls.filter(([_,o])=>o.method==='POST').map(([u])=>u)).toEqual([base+'/photos',base+'/preview']);
 expect(JSON.parse(calls.find(([url])=>url===base+'/preview')[1].body)).toEqual({characters:data,style:'editorial'});
 const select=host.querySelector('select');
 await act(async()=>{select.value='line';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.textContent).not.toContain('caricatura(s) prevista(s)');
});

test('approval, generation and visual reuse are separate actions',async()=>{
 const job={id:'job',character:data[0],style:'HQ editorial',estimatedBrl:.83,status:'approved',inUse:false};
 let history=[];
 const mockURL=jest.fn(()=>'blob:fixture');
 const revoke=jest.fn();
 Object.defineProperty(URL,'createObjectURL',{configurable:true,value:mockURL});
 Object.defineProperty(URL,'revokeObjectURL',{configurable:true,value:revoke});
 global.fetch.mockImplementation(async (url,options)=>{
  calls.push([url,options]);
  if(url.endsWith('/photos'))return {ok:true,json:async()=>saved};
  if(url.endsWith('/portraits'))return {ok:true,json:async()=>({portraits:history})};
  if(url.endsWith('/preview'))return {ok:true,json:async()=>review};
  if(url.endsWith('/approve')){history=[job];return {ok:true,json:async()=>job};}
  if(url.endsWith('/generate')){history=[{...job,status:'ready'}];return {ok:true,json:async()=>({ ...job,status:'sending'})};}
  if(url.endsWith('/use')){history=[{...job,status:'ready',inUse:true}];return {ok:true,json:async()=>({inUse:true})};}
  return {ok:true,blob:async()=>new Blob(['fixture'])};
 });
 await click('Fichas de personagens com fotos · prévia e orçamento');
 await click('Preparar prévia e orçamento — sem gerar');
 const quotePanel=host.querySelector('[aria-label="Prévia das fichas e orçamento das caricaturas"]');
 const accept=quotePanel.querySelector('input[type="checkbox"]');
 const approvalButton=quotePanel.querySelector('button');
 expect(approvalButton.disabled).toBe(true);
 await act(async()=>accept.click());
 await act(async()=>approvalButton.click());
 expect(calls.filter(([u])=>u.endsWith('/generate'))).toHaveLength(0);
 expect(host.textContent).toContain('Nenhuma mídia iniciada');
 await click('Gerar caricatura de Ana — única tentativa');
 expect(calls.filter(([u])=>u.endsWith('/generate'))).toHaveLength(1);
 await click('Consultar resultados — sem gerar');
 const use=button('Aprovar caricatura de Ana para os quadros');
 expect(use.disabled).toBe(true);
 await act(async()=>host.querySelector('img[alt="Caricatura de Ana"]').dispatchEvent(new Event('load')));
 expect(use.disabled).toBe(false);
 await click('Aprovar caricatura de Ana para os quadros');
 expect(host.textContent).toContain('Caricatura aprovada como referência para os quadros');
 expect(calls.filter(([u])=>u.endsWith('/generate'))).toHaveLength(1);
});
