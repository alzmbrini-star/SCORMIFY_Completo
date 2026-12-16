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
