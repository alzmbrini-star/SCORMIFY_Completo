import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ComicReaderDialog from './ComicReaderDialog';
jest.mock('./ui/dialog',()=>Object.fromEntries(['Dialog','DialogContent','DialogHeader','DialogTitle','DialogDescription'].map(name=>[name,({children})=><div>{children}</div>])));
jest.mock('./ui/button',()=>({Button:({children,...props})=><button {...props}>{children}</button>}));
jest.mock('../contexts/AuthContext',()=>({authHeaders:()=>({'Authorization':'test-session'})}));
jest.mock('../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../utils/htmlUtils',()=>({resolveAssetUrls:source=>source.replace('/api/projects/','https://backend.test/api/projects/')}));
global.IS_REACT_ACT_ENVIRONMENT=true;
let div,root,props;
beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);root=createRoot(div);props={projectId:'p',onClose:jest.fn(),onSaved:jest.fn(),onBeforeReview:jest.fn()};global.fetch=jest.fn();});
afterEach(()=>{act(()=>root.unmount());div.remove();});
const response=data=>({ok:true,json:async()=>data});
test('read-only preview resolves images; explicit approval sends fingerprint once and reports backup',async()=>{
 fetch.mockResolvedValueOnce(response({fingerprint:'abc',originalSlides:41,resultSlides:24,chapters:[{sources:[3,5],title:'HQ',html:'<img src="/api/projects/p/assets/a.png">'}]})).mockResolvedValueOnce(response({backupId:'backup'}));
 await act(async()=>root.render(<ComicReaderDialog {...props}/>));
 expect(fetch).not.toHaveBeenCalled();
 await act(async()=>[...div.querySelectorAll('button')].find(b=>b.textContent.includes('Preparar')).click());
 expect(props.onBeforeReview).toHaveBeenCalledTimes(1);
 expect(fetch.mock.calls[0][1].method).toBe('GET');
 expect(div.querySelector('iframe').getAttribute('srcdoc')).toContain('https://backend.test/api/projects/');
 const apply=[...div.querySelectorAll('button')].find(b=>b.textContent.includes('Aplicar'));
 expect(apply.disabled).toBe(true);
 await act(async()=>div.querySelector('input[type=checkbox]').click());
 await act(async()=>apply.click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({fingerprint:'abc',confirm:true});
 expect(props.onSaved).toHaveBeenCalledTimes(1);
 expect(div.textContent).toContain('Cópia anterior preservada: backup');
 expect([...div.querySelectorAll('button')].some(b=>b.textContent.includes('Aplicar'))).toBe(false);
});
test('failed preview has no apply action and does not issue a mutation',async()=>{
 fetch.mockResolvedValueOnce({ok:false,json:async()=>({detail:'Sem permissão'})});
 await act(async()=>root.render(<ComicReaderDialog {...props}/>));
 await act(async()=>[...div.querySelectorAll('button')].find(b=>b.textContent.includes('Preparar')).click());
 expect(div.querySelector('[role=alert]').textContent).toBe('Sem permissão');
 expect(fetch).toHaveBeenCalledTimes(1);expect(props.onSaved).not.toHaveBeenCalled();
});

test('imports only an approved reading revision and requires explicit confirmation',async()=>{
 const revision={projectId:'p',rows:[{slideId:'s1',reading:'<section>Texto</section>'}]};
 fetch.mockResolvedValueOnce(response({fingerprint:'reading',chapters:[{slide:6,titles:['Título completo'],changed:true}]}))
  .mockResolvedValueOnce(response({applied:1,backupId:'prior'}));
 const button=text=>[...div.querySelectorAll('button')].find(b=>b.textContent.includes(text));
 await act(async()=>root.render(<ComicReaderDialog {...props}/>));
 await act(async()=>button('Importar revisão').click());
 const file=div.querySelector('input[type=file]');
 Object.defineProperty(file,'files',{value:[{size:150,text:async()=>JSON.stringify(revision)}]});
 await act(async()=>file.dispatchEvent(new Event('change',{bubbles:true})));
 expect(fetch).not.toHaveBeenCalled();
 await act(async()=>button('Conferir revisão').click());
 expect(fetch.mock.calls[0][0]).toBe('/api/projects/p/comic-reader/reading-preview');
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(revision);
 expect(div.textContent).toContain('Título completo');
 const apply=button('Aplicar somente');
 expect(apply.disabled).toBe(true);
 await act(async()=>div.querySelector('input[type=checkbox]').click());
 await act(async()=>apply.click());
 expect(fetch.mock.calls[1][0]).toBe('/api/projects/p/comic-reader/reading-apply');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({fingerprint:'reading',confirm:true,revision});
 expect(props.onBeforeReview).not.toHaveBeenCalled();
 expect(props.onSaved).toHaveBeenCalledTimes(1);
 expect(props.onClose).toHaveBeenCalledTimes(1);
});

test('asymmetric composition requests only the selected slide and the explicit preview token',async()=>{
 const choices={slides:27,options:[{id:'second',slide:2,title:'Primeiros passos',profiles:[{id:'opening-reply',label:'Réplica'}]},
  {id:'other',slide:25,title:'Aplicação',profiles:[{id:'panorama-left',label:'Panorama'}]}]};
 fetch.mockResolvedValueOnce(response(choices))
  .mockResolvedValueOnce(response({slides:27,fingerprint:'layout-proof',rows:[{id:'second',slide:2,title:'Primeiros passos',html:'<img src="/api/projects/p/assets/a.png">',changed:true}]}))
  .mockResolvedValueOnce(response({slides:27,applied:[2]}));
 const button=text=>[...div.querySelectorAll('button')].find(b=>b.textContent.includes(text));
 await act(async()=>root.render(<ComicReaderDialog {...props}/>));
 await act(async()=>button('Composição assimétrica').click());
 expect(fetch.mock.calls[0][0]).toBe('/api/projects/p/comic-reader/composition-options');
 expect(fetch.mock.calls[0][1].method).toBe('GET');
 expect(button('Preparar prévia da composição').disabled).toBe(true);
 await act(async()=>{
  const input=div.querySelector('select');input.value='opening-reply';input.dispatchEvent(new Event('change',{bubbles:true}));
 });
 await act(async()=>button('Preparar prévia da composição').click());
 const selection={rows:[{slideId:'second',profile:'opening-reply'}]};
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual(selection);
 expect(div.querySelector('iframe').getAttribute('srcdoc')).toContain('https://backend.test/api/projects/');
 const apply=button('Aplicar somente a composição');
 expect(apply.disabled).toBe(true);
 await act(async()=>div.querySelector('input[type=checkbox]').click());
 await act(async()=>apply.click());
 expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({fingerprint:'layout-proof',confirm:true,selection});
 expect(props.onBeforeReview).not.toHaveBeenCalled();
 expect(props.onSaved).toHaveBeenCalledTimes(1);
});

test('imports a scoped two-panel crop as an editable preview selection, never as a save',async()=>{
 const panels=[{top:20,bottom:4,focusX:39},{top:22,bottom:19,focusX:63}];
 fetch.mockResolvedValueOnce(response({slides:27,options:[
  {id:'s19',slide:19,title:'Análise',profiles:[{id:'full-bleed',label:'Arte até as bordas'}]}
 ]})).mockResolvedValueOnce(response({slides:27,fingerprint:'crop',rows:[{id:'s19',slide:19,title:'Análise',html:'original',changed:true}]}));
 const button=label=>[...div.querySelectorAll('button')].find(b=>b.textContent.includes(label));
 await act(async()=>root.render(<ComicReaderDialog {...props}/>));
 await act(async()=>button('Composição assimétrica').click());
 let input=div.querySelector('input[type=file]');
 Object.defineProperty(input,'files',{value:[{size:200,text:async()=>JSON.stringify({projectId:'p',rows:[{slide:19,panels}]})}]});
 await act(async()=>input.dispatchEvent(new Event('change',{bubbles:true})));
 expect(fetch).toHaveBeenCalledTimes(1);
 expect(div.querySelector('select').value).toBe('full-bleed');
 await act(async()=>button('Preparar prévia da composição').click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({rows:[{slideId:'s19',profile:'full-bleed',panels}]});
 expect(button('Aplicar somente a composição').disabled).toBe(true);
});

test('pasting scoped crop settings works without file access or network mutation',async()=>{
 const data={projectId:'p',rows:[{slide:19,leftWeight:43,frameHeight:40,panels:[{top:20},{bottom:19}]}]};
 fetch.mockResolvedValueOnce(response({slides:27,options:[
  {id:'s19',slide:19,title:'Análise',profiles:[{id:'full-bleed',label:'Arte até as bordas'}]}
 ]})).mockResolvedValueOnce(response({slides:27,fingerprint:'crop',rows:[{id:'s19',slide:19,title:'Análise',html:'original',changed:true}]}));
 const button=label=>[...div.querySelectorAll('button')].find(b=>b.textContent.includes(label));
 await act(async()=>root.render(<ComicReaderDialog {...props}/>));
 await act(async()=>button('Composição assimétrica').click());
 await act(async()=>{
  const field=div.querySelector('textarea');
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(field,JSON.stringify(data));
  field.dispatchEvent(new Event('input',{bubbles:true}));
 });
 await act(async()=>button('Carregar ajustes colados').click());
 expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>button('Preparar prévia da composição').click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({rows:[{slideId:'s19',profile:'full-bleed',leftWeight:43,frameHeight:40,panels:data.rows[0].panels}]});
 expect(button('Aplicar somente a composição').disabled).toBe(true);
});
