import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ComicDraftArt from './ComicDraftArt';

jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:(h={})=>({...h,'X-Auth':'owner'})}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('private panel production requires its own explicit action and never generates a course',async()=>{
 const c=document.createElement('div');document.body.appendChild(c);const root=createRoot(c);
 const summary={previewId:'proof',slides:27,panels:21,referencePanels:9,questionSlides:[4,9,11,19],estimatedBrl:19.77};
 const prepared={plan:{id:'run',status:'prepared',panels:21,ceilingBrl:19.77},frames:[]};
 const complete={plan:{...prepared.plan,status:'complete'},frames:[]};
 const reply=value=>({ok:true,json:async()=>value});
 global.fetch=jest.fn()
  .mockResolvedValueOnce(reply({plan:null,frames:[]}))
  .mockResolvedValueOnce(reply(summary)).mockResolvedValueOnce(reply({...summary,saved:true}))
  .mockResolvedValueOnce(reply(prepared)).mockResolvedValueOnce(reply({status:'running'}))
  .mockResolvedValueOnce(reply(complete));
 const button=label=>[...c.querySelectorAll('button')].find(b=>b.textContent===label);
 try{
  await act(async()=>root.render(<ComicDraftArt sessionId="draft"/>));
  expect(fetch).toHaveBeenCalledTimes(1);
  const field=c.querySelector('textarea');
  await act(async()=>{
   Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype,'value').set.call(field,'{"expectedPanels":21,"ceilingBrl":"19.77"}');
   field.dispatchEvent(new Event('input',{bubbles:true}));
  });
  await act(async()=>button('Preparar plano de quadros — sem gerar').click());
  expect(JSON.parse(fetch.mock.calls[1][1].body).confirm).toBe(false);
  expect(button('Gerar só os 21 quadros aprovados')).toBeUndefined();
  await act(async()=>button('Aplicar só as revisões ao rascunho').click());
  expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({previewId:'proof',confirm:true,expectedPanels:21});
  expect(fetch.mock.calls.filter(([path])=>path.endsWith('/start'))).toHaveLength(0);
  await act(async()=>button('Gerar só os 21 quadros aprovados').click());
  expect(fetch.mock.calls.filter(([path])=>path==='/api/agent/sessions/draft/comic-draft-art/start')).toHaveLength(1);
  expect(fetch.mock.calls.every(([path])=>path.includes('/comic-draft-art'))).toBe(true);
 }finally{act(()=>root.unmount());c.remove();}
});

test('explicit saved assembly sends only the approved inventory, then links the new project',async()=>{
 const c=document.createElement('div');const root=createRoot(c);
 const result={projectId:'assembled',slides:27,frames:21,aiCalls:0};
 const reply=value=>({ok:true,json:async()=>value});
 global.fetch=jest.fn().mockResolvedValueOnce(reply({slides:27,
  plan:{id:'run',status:'complete',panels:21,ceilingBrl:19.77},
  frames:Array.from({length:21},(_,i)=>({id:i,slide:i+2,panel:1,status:'ready'}))})).mockResolvedValueOnce(reply(result));
 try{
  await act(async()=>root.render(<ComicDraftArt sessionId="draft"/>));
  expect(fetch).toHaveBeenCalledTimes(1);
  await act(async()=>[...c.querySelectorAll('button')].find(b=>b.textContent.startsWith('Montar novo curso')).click());
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/comic-draft-art/assemble');
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({planId:'run',expectedSlides:27,expectedFrames:21});
  expect(c.querySelector('a').getAttribute('href')).toBe('/editor/assembled');
 }finally{act(()=>root.unmount());}
});
