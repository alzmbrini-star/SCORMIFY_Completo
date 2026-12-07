import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import EditorChat from './EditorChat';
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
jest.mock('../../contexts/AuthContext',()=>({authHeaders:()=>({Authorization:'Bearer test'})}));
jest.mock('../../utils/apiUrl',()=>({getApiUrl:()=> 'https://api.example'}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('../ui/button',()=>({Button:({children,variant,size,...props})=><button {...props}>{children}</button>}));
jest.mock('../ui/textarea',()=>({Textarea:props=><textarea {...props}/>}));
jest.mock('../ui/badge',()=>({Badge:({children,...props})=><span {...props}>{children}</span>}));
jest.mock('../ui/scroll-area',()=>{const React=require('react');return {ScrollArea:React.forwardRef(({children,...props},ref)=><div ref={ref} {...props}>{children}</div>)};});
let container,root;
beforeEach(()=>{container=document.createElement('div');document.body.append(container);root=createRoot(container);HTMLElement.prototype.scrollTo=jest.fn();global.fetch=jest.fn();});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();jest.restoreAllMocks();});
test('didactic proposal is visual and sends a distinct explicit confirmation only once',async()=>{
 const updated=jest.fn();fetch.mockResolvedValue({ok:true,json:async()=>({reply:'Revise',ops:[],textPreview:{id:'didactic-one',kind:'didactic',rows:[{field:'Slide 1',count:1,before:'Texto',after:'Fonte 24px',sampleText:'Texto',sampleStyle:{fontSize:24,fontColor:'#172554'}}],warnings:['Não altera questões']}})});
 await act(async()=>root.render(<EditorChat projectId="p" currentSlideId="s" onCourseUpdate={updated}/>));
 await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent.startsWith('Sugira destaques')).click());
 expect(updated).not.toHaveBeenCalled();expect(container.textContent).toContain('Fonte 24px');
 fetch.mockResolvedValue({ok:true,json:async()=>({reply:'Salvo',ops:[{type:'didactic_highlights'}],refreshRequired:true})});
 const confirm=[...container.querySelectorAll('button')].find(b=>b.textContent==='Confirmar destaques');
 await act(async()=>{confirm.click();confirm.click();});
 expect(fetch).toHaveBeenCalledTimes(2);expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({didacticAction:'confirm',previewId:'didactic-one',confirm:true});
 expect(updated).toHaveBeenCalledTimes(1);
});
test('sends actual current slide and selection for the image-shadow command and refreshes only on applied ops',async()=>{
  const updated=jest.fn(),slides=[{id:'slide-2',elements:[]}];
  fetch.mockResolvedValue({ok:true,json:async()=>({reply:'Atualizei a sombra de 1 imagem.',ops:[{type:'set_image_shadow'}],slides})});
  await act(async()=>root.render(<EditorChat projectId="project-1" currentSlideId="slide-2" selectedElementId="image-4" onCourseUpdate={updated}/>));
  const button=[...container.querySelectorAll('button')].find(b=>b.textContent==='Remover sombra da imagem selecionada');
  await act(async()=>button.click());
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({message:'Remover sombra da imagem selecionada',currentSlideId:'slide-2',selectedElementId:'image-4'});
  expect(updated).toHaveBeenCalledWith(slides);
  expect(container.textContent).toContain('Atualizei a sombra de 1 imagem.');
});
test('shows clarification without reloading a course when no operation was applied',async()=>{
  const updated=jest.fn();
  fetch.mockResolvedValue({ok:true,json:async()=>({reply:'Selecione uma imagem no Editor.',ops:[],slides:[]})});
  await act(async()=>root.render(<EditorChat projectId="p" onCourseUpdate={updated}/>));
  await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent==='Aplicar sombra média em todas as imagens').click());
  expect(updated).not.toHaveBeenCalled();
  expect(container.textContent).toContain('Selecione uma imagem no Editor.');
});

test('text preview requires separate confirmation, deduplicates clicks and refreshes only after save',async()=>{
 const updated=jest.fn(),preview={id:'preview-1',rows:[{field:'Slide 31 · questão',count:1,before:'SCPRMIFY',after:'SCORMIFY'}],warnings:['Imagens preservadas'],occurrences:1};
 fetch.mockResolvedValue({ok:true,json:async()=>({reply:'Prévia pronta',ops:[],textPreview:preview})});
 await act(async()=>root.render(<EditorChat projectId="p" onCourseUpdate={updated}/>));
 await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent.startsWith('Substitua')).click());
 expect(fetch).toHaveBeenCalledTimes(1);expect(updated).not.toHaveBeenCalled();
 expect(container.textContent).toContain('Antes: SCPRMIFY');expect(container.textContent).toContain('Depois: SCORMIFY');
 let finish;fetch.mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));
 const confirm=[...container.querySelectorAll('button')].find(b=>b.textContent==='Confirmar correção');
 await act(async()=>{confirm.click();confirm.click();});
 expect(fetch).toHaveBeenCalledTimes(2);
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({textEditAction:'confirm',previewId:'preview-1',confirm:true});
 await act(async()=>finish({ok:true,json:async()=>({reply:'Correção aplicada',ops:[{type:'correct_text'}],refreshRequired:true})}));
 expect(updated).toHaveBeenCalledTimes(1);expect(confirm.disabled).toBe(true);
});

test('cancel never applies and stale confirmations show an error without automatic retry',async()=>{
 const updated=jest.fn();fetch.mockResolvedValue({ok:true,json:async()=>({reply:'Prévia',ops:[],textPreview:{id:'one',rows:[],warnings:[]}})});
 await act(async()=>root.render(<EditorChat projectId="p" onCourseUpdate={updated}/>));
 await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent.startsWith('Substitua')).click());
 fetch.mockResolvedValue({ok:false,json:async()=>({detail:'O curso mudou após a prévia.'})});
 await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent==='Confirmar correção').click());
 expect(fetch).toHaveBeenCalledTimes(2);expect(updated).not.toHaveBeenCalled();expect(container.textContent).toContain('Não repetiremos automaticamente');
 fetch.mockResolvedValue({ok:true,json:async()=>({reply:'Cancelada',ops:[]})});
 await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent==='Cancelar correção').click());
 expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({textEditAction:'cancel',confirm:false});
 expect(updated).not.toHaveBeenCalled();
});
