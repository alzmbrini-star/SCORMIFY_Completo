import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ComicReview from './ComicReview';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'Content-Type':'application/json'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
const lesson={panels:[{scene:'Uma cena',caption:'Contexto',dialogues:[{speaker:'Lucas',text:'Uma fala',kind:'speech'}]},{scene:'Outra cena',caption:'Continuação',dialogues:[{speaker:'Dani',text:'Outra fala',kind:'speech'}]}],takeaway:'Conceito completo',interaction:{prompt:'O que fazer?',choices:[{text:'A',feedback:'Explicação A'},{text:'B',feedback:'Explicação B'}],correct:1}};
let host,root;
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.restoreAllMocks();});
const button=text=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent===text);
const response=data=>Promise.resolve({ok:true,json:async()=>data});

test('opening is read-only, preview and confirm are separate, sandbox has no same-origin',async()=>{
 const onSaved=jest.fn(),storyboard={slides:[{title:'Tema'}]};
 global.fetch=jest.fn().mockImplementationOnce(()=>response({revision:'r1',lessons:{0:lesson}}))
  .mockImplementationOnce(()=>response({previewId:'p1',previews:[{index:'0',html:'<p>Prévia sem imagens</p>'}]}))
  .mockImplementationOnce(()=>response({storyboard,confirmed:true}));
 await act(async()=>root.render(<ComicReview enabled sessionId="draft" storyboard={storyboard} onSaved={onSaved}/>));
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][1].method).toBeUndefined();
 expect(button('Confirmar quadros e diálogos — sem gerar mídias')).toBeUndefined();
 await act(async()=>button('Preparar prévia — sem gerar').click());
 expect(JSON.parse(fetch.mock.calls[1][1].body).confirm).toBe(false);
 expect(host.querySelector('iframe').getAttribute('sandbox')).toBe('allow-scripts');
 expect(onSaved).not.toHaveBeenCalled();
 await act(async()=>button('Confirmar quadros e diálogos — sem gerar mídias').click());
 expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({revision:'r1',previewId:'p1',confirm:true});
 expect(onSaved).toHaveBeenCalledWith(storyboard);
 expect(fetch.mock.calls.every(([url])=>url.endsWith('/comic-review'))).toBe(true);
});

test('stale revision never applies or starts generation',async()=>{
 const onSaved=jest.fn();
 global.fetch=jest.fn().mockImplementationOnce(()=>response({revision:'old',lessons:{0:lesson}}))
  .mockResolvedValue({ok:false,json:async()=>({detail:'O Storyboard mudou; recarregue.'})});
 await act(async()=>root.render(<ComicReview enabled sessionId="draft" storyboard={{slides:[{title:'Tema'}]}} onSaved={onSaved}/>));
 await act(async()=>button('Preparar prévia — sem gerar').click());
 expect(host.textContent).toContain('O Storyboard mudou');expect(onSaved).not.toHaveBeenCalled();
 expect(host.querySelector('iframe')).toBeNull();expect(fetch).toHaveBeenCalledTimes(2);
});
