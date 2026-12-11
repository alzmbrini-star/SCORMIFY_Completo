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
jest.mock('../ui/dialog',()=>{const React=require('react'),State=React.createContext(null);return {Dialog:({open,onOpenChange,children})=><State.Provider value={{open,onOpenChange}}>{children}</State.Provider>,DialogTitle:({children})=><h2>{children}</h2>,DialogContent:({children,onInteractOutside,...props})=>{const s=React.useContext(State);return s.open?<div role="dialog" {...props} onKeyDown={e=>{if(e.key==='Escape')s.onOpenChange(false);}}>{children}</div>:null;}};});
jest.mock('../ui/scroll-area',()=>{const React=require('react');return {ScrollArea:React.forwardRef(({children,...props},ref)=><div ref={ref} {...props}>{children}</div>)};});
let container,root;
beforeEach(()=>{container=document.createElement('div');document.body.append(container);root=createRoot(container);HTMLElement.prototype.scrollTo=jest.fn();global.fetch=jest.fn();});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();jest.restoreAllMocks();});
const practicePreview={id:'pause-preview',kind:'practice',warnings:['Conteúdos preservados'],rows:[{sourceSlideId:'s',topic:'Escuta',field:'Após slide 1',before:'Conceito original',previewHtml:'<p>Desafio</p>',spec:{kind:'choice',prompt:'Como ouvir com atenção?',options:['Interromper','Escutar'],correct:1,feedback:'Escutar ajuda a compreender o outro.'}}]};
const practiceOffer={id:'offer',sources:[{sourceSlideId:'s',index:0,title:'Escuta',sourceKind:'texto editável'}],skipped:[]};
const click=async(text)=>act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent===text).click());
const ok=data=>({ok:true,json:async()=>data});
test('expanded review keeps local edits and navigation when returning to Chat, without network writes',async()=>{
 const second={...practicePreview.rows[0],sourceSlideId:'s2',topic:'Limites',field:'Após slide 2'};
 fetch.mockResolvedValue(ok({reply:'Recuperada',ops:[],textPreview:{...practicePreview,rows:[...practicePreview.rows,second]}}));
 const updated=jest.fn(),toggle=jest.fn();await act(async()=>root.render(<EditorChat projectId="p" onCourseUpdate={updated} onToggleExpanded={toggle}/>));
 await click('Ampliar Chat');expect(toggle).toHaveBeenCalledTimes(1);expect(fetch).not.toHaveBeenCalled();
 await click('Recuperar prévia salva — sem IA');await click('Abrir revisão ampliada');
 expect(container.querySelector('[role="dialog"]')).not.toBeNull();
 await click('Próxima pausa →');expect(container.querySelector('[aria-label="Assunto da pausa no Editor"]').value).toBe('Limites');
 const area=container.querySelector('[aria-label="Feedback da pausa no Editor"]');
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(area,'Explique o acordo e confirme as responsabilidades.');area.dispatchEvent(new Event('input',{bubbles:true}));});
 await click('Voltar ao Chat');expect(container.querySelector('[role="dialog"]')).toBeNull();
 expect(container.querySelector('[aria-label="Feedback da pausa no Editor"]').value).toContain('confirme as responsabilidades');
 expect(container.querySelector('[aria-label="Assunto da pausa no Editor"]').value).toBe('Limites');
 expect(container.querySelector('[aria-label="Aprovar pausas no curso existente"]').disabled).toBe(true);
 await click('Abrir revisão ampliada');await act(async()=>container.querySelector('[role="dialog"]').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
 expect(container.querySelector('[role="dialog"]')).toBeNull();expect(fetch).toHaveBeenCalledTimes(1);expect(updated).not.toHaveBeenCalled();
});
test('saved practice preview recovers without consent or AI and does not refresh the course',async()=>{
 const saved=jest.fn(),updated=jest.fn();fetch.mockResolvedValue(ok({reply:'Prévia recuperada',ops:[],textPreview:practicePreview}));
 await act(async()=>root.render(<EditorChat projectId="p" beforePracticePrepare={saved} courseState={{slides:[{id:'s'}]}} onCourseUpdate={updated}/>));
 await click('Recuperar prévia salva — sem IA');expect(saved).toHaveBeenCalledTimes(1);
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({practiceAction:'status'});expect(updated).not.toHaveBeenCalled();
 expect(container.querySelector('[aria-label="Aprovar pausas no curso existente"]').checked).toBe(false);
});
test('background preparation polls status only, never repeats the paid start',async()=>{
 jest.useFakeTimers();
 try{
  fetch.mockResolvedValueOnce(ok({reply:'Fontes',ops:[],practiceOffer})).mockResolvedValueOnce(ok({reply:'Iniciada',ops:[],practiceJob:{id:'job',state:'running'}})).mockResolvedValueOnce(ok({reply:'Pronta',ops:[],textPreview:practicePreview}));
  await act(async()=>root.render(<EditorChat projectId="p"/>));await click('Prepare Pausas para praticar no slide atual, com prévia');
  await act(async()=>container.querySelector('[aria-label="Autorizar uma consulta IA para pausas"]').click());await click('Preparar prévia com IA');
  expect(container.textContent).toContain('Acompanhando a mesma consulta');await act(async()=>jest.advanceTimersByTime(3000));
  expect(fetch.mock.calls.map(c=>JSON.parse(c[1].body).practiceAction)).toEqual([undefined,'start','status']);
  expect(container.querySelector('[data-testid="editor-practice-review"]')).not.toBeNull();
 }finally{jest.useRealTimers();}
});
test('imports an already written JSON as pending preview without consent, paid calls or course refresh',async()=>{
 const updated=jest.fn();fetch.mockResolvedValueOnce(ok({reply:'Fontes',ops:[],practiceOffer})).mockResolvedValueOnce(ok({reply:'Importada',ops:[],textPreview:practicePreview}));
 await act(async()=>root.render(<EditorChat projectId="p" onCourseUpdate={updated}/>));await click('Prepare Pausas para praticar no slide atual, com prévia');
 const proposal={version:1,courseTitle:'Empatia',slideCount:4,pauses:[{slideNumber:1,sourceTitle:'Escuta',topic:'Escuta',spec:practicePreview.rows[0].spec}]};
 const file=container.querySelector('[aria-label="Arquivo da prévia de pausas (JSON)"]');
 Object.defineProperty(file,'files',{value:[{size:900,text:async()=>JSON.stringify(proposal)}]});
 await act(async()=>file.dispatchEvent(new Event('change',{bubbles:true})));
 await click('Salvar prévia importada — sem IA');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({practiceAction:'import',offerId:'offer',proposal});expect(updated).not.toHaveBeenCalled();
 expect(container.querySelector('[aria-label="Aprovar pausas no curso existente"]').checked).toBe(false);
});
test('practice saves once, requires separate AI consent and approval, and refreshes once on confirmation',async()=>{
 const saved=jest.fn(),updated=jest.fn();
 fetch.mockResolvedValueOnce(ok({reply:'Fontes',ops:[],practiceOffer})).mockResolvedValueOnce(ok({reply:'Prévia',ops:[],textPreview:practicePreview})).mockResolvedValueOnce(ok({reply:'Incluídas',ops:[{type:'practice_pauses'}],refreshRequired:true}));
 await act(async()=>root.render(<EditorChat projectId="p" currentSlideId="s" courseState={{slides:[{id:'s'}]}} beforePracticePrepare={saved} onCourseUpdate={updated}/>));
 await click('Prepare Pausas para praticar no slide atual, com prévia');
 expect(saved).toHaveBeenCalledTimes(1);expect(fetch).toHaveBeenCalledTimes(1);expect(updated).not.toHaveBeenCalled();
 expect([...container.querySelectorAll('button')].find(b=>b.textContent==='Preparar prévia com IA').disabled).toBe(true);
 await act(async()=>container.querySelector('[aria-label="Autorizar uma consulta IA para pausas"]').click());
 await click('Preparar prévia com IA');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({practiceAction:'start',offerId:'offer',aiConsent:true});
 const confirm=[...container.querySelectorAll('button')].find(b=>b.textContent==='Confirmar inclusão das pausas');expect(confirm.disabled).toBe(true);
 await act(async()=>container.querySelector('[aria-label="Aprovar pausas no curso existente"]').click());
 await act(async()=>{confirm.click();confirm.click();});
 expect(fetch).toHaveBeenCalledTimes(3);expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({practiceAction:'confirm',previewId:'pause-preview',confirm:true});
 expect(updated).toHaveBeenCalledTimes(1);
});
test('local changes after offer block a paid preparation without overwriting or retry',async()=>{
 const saved=jest.fn(),updated=jest.fn();fetch.mockResolvedValue(ok({reply:'Fontes',ops:[],practiceOffer}));
 const props={projectId:'p',currentSlideId:'s',beforePracticePrepare:saved,onCourseUpdate:updated};
 await act(async()=>root.render(<EditorChat {...props} courseState={{slides:[{id:'s'}]}}/>));
 await click('Prepare Pausas para praticar no slide atual, com prévia');
 await act(async()=>root.render(<EditorChat {...props} courseState={{slides:[{id:'s',title:'Edição posterior'}]}}/>));
 await act(async()=>container.querySelector('[aria-label="Autorizar uma consulta IA para pausas"]').click());
 await click('Preparar prévia com IA');expect(fetch).toHaveBeenCalledTimes(1);expect(updated).not.toHaveBeenCalled();expect(container.textContent).toContain('nada será sobrescrito');
});
test('editing a practice proposal requires regenerated local preview before approval',async()=>{
 fetch.mockResolvedValueOnce(ok({reply:'Fontes',ops:[],practiceOffer})).mockResolvedValueOnce(ok({reply:'Prévia',ops:[],textPreview:practicePreview})).mockResolvedValueOnce(ok({reply:'Revisada',ops:[],textPreview:{...practicePreview,id:'revised'}}));
 await act(async()=>root.render(<EditorChat projectId="p"/>));await click('Prepare Pausas para praticar no slide atual, com prévia');
 await act(async()=>container.querySelector('[aria-label="Autorizar uma consulta IA para pausas"]').click());await click('Preparar prévia com IA');
 const input=container.querySelector('[aria-label="Assunto da pausa no Editor"]');
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'Comunicação');input.dispatchEvent(new Event('input',{bubbles:true}));});
 expect(container.textContent).toContain('versão anterior');expect(container.querySelector('[aria-label="Aprovar pausas no curso existente"]').disabled).toBe(true);
 await click('Atualizar prévia sem IA');expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({practiceAction:'revise',rows:[{topic:'Comunicação'}]});
 expect(container.querySelector('[aria-label="Aprovar pausas no curso existente"]').checked).toBe(false);
});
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
