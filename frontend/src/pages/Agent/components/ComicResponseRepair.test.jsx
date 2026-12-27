import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ComicResponseRepair from './ComicResponseRepair';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
test('manual completion requires preview then confirmation, never a generation route',async()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host),saved=jest.fn();
 const row={batch:1,comicResponseDigest:'raw-hash',comicReview:[{id:'missing',title:'Introdução',missingComicLesson:true}]};
 global.fetch=jest.fn().mockResolvedValueOnce({ok:true,json:async()=>({previewId:'preview',review:[{title:'Introdução',text:'Texto recebido'}]})})
  .mockResolvedValueOnce({ok:true,json:async()=>({confirmed:true,originalPreserved:true})});
 const button=text=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent===text);
 await act(async()=>root.render(<ComicResponseRepair sessionId="draft" fingerprint="fp" row={row} onSaved={saved}/>));
 expect(fetch).not.toHaveBeenCalled();
 await act(async()=>button('Completar quadros ausentes — sem IA').click());
 expect(host.textContent).toContain('ID: missing');
 expect(button('Confirmar campos HQ ausentes — preservar original')).toBeUndefined();
 await act(async()=>button('Validar complementação — sem IA').click());
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({fingerprint:'fp',sourceDigest:'raw-hash',confirm:false});
 expect(saved).not.toHaveBeenCalled();
 await act(async()=>button('Confirmar campos HQ ausentes — preservar original').click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({previewId:'preview',confirm:true});
 expect(saved).toHaveBeenCalledTimes(1);
 expect(fetch.mock.calls.every(([url])=>url.endsWith('/comic-response-review/1'))).toBe(true);
 await act(async()=>root.unmount());host.remove();
});

test('unknown speaker exposes an explicit choice and a read-only before/after preview',async()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host),saved=jest.fn();
 const issue={slideId:'intro',panel:1,line:0,originalSpeaker:'Dani',text:'Qual é o problema observado?'};
 const row={batch:1,comicResponseDigest:'raw-hash',comicReview:[{id:'intro',title:'Introdução',speakerIssues:[issue],speakerOptions:['André','Milca']}]};
 global.fetch=jest.fn().mockResolvedValueOnce({ok:true,json:async()=>({previewId:'preview',speakerChanges:[{...issue,speaker:'Milca'}],review:[],aiCalls:0,applied:false})});
 const button=text=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent===text);
 try{
  await act(async()=>root.render(<ComicResponseRepair sessionId="draft" fingerprint="fp" row={row} onSaved={saved}/>));
  await act(async()=>button('Corrigir nomes nos diálogos — sem IA').click());
  expect(host.textContent).toContain('Dani: Qual é o problema observado?');
  expect(button('Preparar prévia dos diálogos — sem gerar').disabled).toBe(true);
  expect(button('Salvar apenas os nomes revisados — sem retomar')).toBeUndefined();
  await act(async()=>{const select=host.querySelector('select');select.value='Milca';select.dispatchEvent(new Event('change',{bubbles:true}));});
  await act(async()=>button('Preparar prévia dos diálogos — sem gerar').click());
  expect(fetch).toHaveBeenCalledTimes(1);
  const [url,options]=fetch.mock.calls[0];
  expect(url).toBe('/api/agent/sessions/draft/comic-response-review/1');
  expect(JSON.parse(options.body)).toEqual({fingerprint:'fp',sourceDigest:'raw-hash',speakerFixes:[{slideId:'intro',panel:1,line:0,speaker:'Milca'}],confirm:false});
  expect(host.textContent).toContain('Dani → Milca');
  expect(host.textContent).toContain('Nenhuma correção foi aplicada');
  expect(saved).not.toHaveBeenCalled();
  await act(async()=>{const select=host.querySelector('select');select.value='André';select.dispatchEvent(new Event('change',{bubbles:true}));});
  expect(button('Salvar apenas os nomes revisados — sem retomar')).toBeUndefined();
 }finally{await act(async()=>root.unmount());host.remove();}
});
