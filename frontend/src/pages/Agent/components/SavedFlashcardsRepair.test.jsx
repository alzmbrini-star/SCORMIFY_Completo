import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import SavedFlashcardsRepair from './SavedFlashcardsRepair';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
global.IS_REACT_ACT_ENVIRONMENT=true;
let host,root;const button=t=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent===t);
const row={batch:6,status:'received',titles:['Revisão'],review:{rows:[{type:'flashcard'}]}};
const layout={kind:'cards',title:'Revisão',items:Array.from({length:6},(_,i)=>({front:'Questão '+i,back:'Resposta salva '+i}))};
beforeEach(()=>{host=document.createElement('div');document.body.append(host);root=createRoot(host);global.fetch=jest.fn()});
afterEach(()=>{act(()=>root.unmount());host.remove()});
test('explicit free preview and confirmation never dispatch generation or reset spending',async()=>{
 fetch.mockResolvedValueOnce({ok:true,json:async()=>({batch:6,revision:'a'.repeat(64),savedSlides:19,warning:'Original preservado',correctedSlide:{resourceLayout:layout}})})
 .mockResolvedValueOnce({ok:true,json:async()=>({cards:6,preservedSlides:19})});
 const changed=jest.fn();await act(async()=>root.render(<SavedFlashcardsRepair sessionId="pilot" rows={[row]} onChanged={changed}/>));expect(fetch).not.toHaveBeenCalled();
 await act(async()=>{const area=host.querySelector('textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(area,JSON.stringify(layout));area.dispatchEvent(new Event('input',{bubbles:true}))});
 expect(button('Validar seis flashcards — sem IA').disabled).toBe(false);
 await act(async()=>button('Validar seis flashcards — sem IA').click());
 expect(fetch.mock.calls[0][0]).toContain('/saved-flashcards-preview');expect(host.textContent).toContain('19 slides existentes preservados');
 await act(async()=>button('Confirmar seis flashcards — preservar originais').click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({batch:6,layout,revision:'a'.repeat(64),confirm:true});
 expect(changed).toHaveBeenCalledTimes(1);expect(host.textContent).toContain('19 slides anteriores preservados');
 expect(fetch.mock.calls.every(([url])=>!url.includes('start-')&&!url.includes('approve-')&&!url.includes('generate'))).toBe(true);
});
test('closure explicitly reads then confirms only an inactive running task',async()=>{
 fetch.mockResolvedValueOnce({ok:true,json:async()=>({revision:'b'.repeat(64),savedSlides:20,run:{active:false,status:'running'}})})
 .mockResolvedValueOnce({ok:true,json:async()=>({closed:true})});
 await act(async()=>root.render(<SavedFlashcardsRepair sessionId="pilot"/>));
 await act(async()=>button('Conferir encerramento — somente leitura').click());
 expect(fetch.mock.calls[0][1].method).toBe('GET');
 await act(async()=>button('Encerrar somente tarefa expirada — sem gerar').click());
 expect(fetch.mock.calls[1][0]).toContain('/close-expired-partial-storyboard');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({revision:'b'.repeat(64),confirm:true});
 expect(host.textContent).toContain('aprovação e reservas preservados');
});
test('active execution cannot be closed by this interface',async()=>{
 fetch.mockResolvedValue({ok:true,json:async()=>({savedSlides:19,run:{active:true,status:'running'}})});
 await act(async()=>root.render(<SavedFlashcardsRepair sessionId="pilot"/>));
 await act(async()=>button('Conferir encerramento — somente leitura').click());
 expect(button('Encerrar somente tarefa expirada — sem gerar').disabled).toBe(true);expect(fetch).toHaveBeenCalledTimes(1);
});
