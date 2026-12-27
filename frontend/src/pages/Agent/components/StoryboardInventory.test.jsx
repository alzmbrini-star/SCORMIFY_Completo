import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import StoryboardInventory from './StoryboardInventory';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test-Auth':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../../components/ui/dialog',()=>({Dialog:({open,children})=>open?<div role="dialog">{children}</div>:null,DialogContent:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>,DialogDescription:({children})=><p>{children}</p>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);global.fetch=jest.fn();});
afterEach(()=>{act(()=>root.unmount());container.remove();});
const button=text=>Array.from(container.querySelectorAll('button')).find(el=>el.textContent===text);
const result={revision:'a'.repeat(64),totalSlides:15,totalBatches:10,reusableBatches:0,missingBatches:10,reviewBatches:0,
 rows:[{batch:1,status:'missing',slides:[{number:1,title:'Conteúdo preservado'}]}],
 quote:{complete:true,brl:28.25,maximumCalls:12,model:'gpt-4o',basis:'Sem retries ou imagens',issues:[],exchange:{available:true,rate:5.7407,asOfDate:'2026-12-11',source:'BCB'}},notice:'Somente leitura'};
test('only explicit authenticated GET; closing never approves or generates',async()=>{
 global.fetch.mockResolvedValue({ok:true,json:async()=>result});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft"/>));
 expect(fetch).not.toHaveBeenCalled();
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 expect(fetch).toHaveBeenCalledTimes(1);
 expect(fetch).toHaveBeenCalledWith('/api/agent/sessions/draft/storyboard-inventory',{method:'GET',headers:{'X-Test-Auth':'owner'}});
 expect(container.textContent).toContain('28,25');expect(container.textContent).toContain('10 faltantes');
 await act(async()=>button('Fechar sem gerar').click());
 expect(container.querySelector('[role="dialog"]')).toBeNull();expect(fetch).toHaveBeenCalledTimes(1);
});
test('failure does not retry or switch to generation',async()=>{
 global.fetch.mockResolvedValue({ok:false,json:async()=>({detail:'Acesso negado'})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft"/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 expect(container.querySelector('[role="alert"]').textContent).toBe('Acesso negado');
 expect(fetch).toHaveBeenCalledTimes(1);
});

test('HQ received response is inspectable as escaped text without extra requests',async()=>{
 const received={...result,rows:[{batch:1,status:'response_saved_review',slides:[{number:1,title:'Empatia'}],comicReview:[{title:'Empatia',ordinaryWords:19,teachingWords:65,valid:true,text:'<script>unsafe()</script>',comicLesson:{takeaway:'Conceito preservado'}}]}],quote:{...result.quote,complete:false,brl:null}};
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>received});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft"/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 expect(container.textContent).toContain('Conferir resposta HQ salva — sem gerar');
 expect(container.textContent).toContain('19 palavras no bloco comum · 65 no ensino com quadrinhos');
 expect(container.querySelector('script')).toBeNull();
 expect(container.textContent).toContain('<script>unsafe()</script>');
 expect(fetch).toHaveBeenCalledTimes(1);
});

test('saved flashcard envelope preview is inert and only uses the original inventory read',async()=>{
 const deck={intro:'Revise o conceito.',items:Array.from({length:6},(_,i)=>({front:`Cartão ${i+1}`,back:i===5?'<img src=x onerror=unsafe()>':`Resposta ${i+1}`}))};
 const item={batch:9,status:'response_saved_review',slides:[{number:10,title:'Prática de Análise Crítica'}],
  flashcardEnvelopePreview:{title:'Prática de Análise Crítica',format:'objeto direto',deck}};
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>({...result,rows:[item],quote:{...result.quote,complete:false,brl:null}})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft"/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 const details=[...container.querySelectorAll('details')].find(d=>d.textContent.includes('Prévia dos flashcards recebidos — sem gerar'));
 await act(async()=>details.querySelector('summary').click());
 expect(details.textContent).toContain('Encontrados 6 cartões completos');
 expect(details.textContent).toContain('<img src=x onerror=unsafe()>');
 expect(details.querySelector('img')).toBeNull();
 expect(fetch).toHaveBeenCalledTimes(1);
 expect(button('Salvar os cartões recebidos — sem retomar')).toBeUndefined();
 expect(button('Aprovar teto e gerar somente faltantes')).toBeUndefined();
});

test('saving an exact received deck refreshes the inventory without resuming',async()=>{
 const started=jest.fn();
 const previewId='c'.repeat(64);
 const row={batch:9,status:'response_saved_review',slides:[{number:10,title:'Prática de Análise Crítica'}],
  flashcardEnvelopePreview:{previewId,title:'Prática de Análise Crítica',format:'objeto direto',
   deck:{items:Array.from({length:6},(_,i)=>({front:`Cartão ${i}`,back:`Resposta ${i}`}))}}};
 const before={...result,rows:[row],quote:{...result.quote,complete:false,brl:null}};
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>before})
  .mockResolvedValueOnce({ok:true,json:async()=>({saved:true,cards:6})})
  .mockResolvedValueOnce({ok:true,json:async()=>({...result,reusableBatches:9,missingBatches:17})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft" onStarted={started}/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 await act(async()=>button('Salvar os cartões recebidos — sem retomar').closest('details').querySelector('summary').click());
 expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>button('Salvar os cartões recebidos — sem retomar').click());
 expect(fetch).toHaveBeenCalledTimes(3);
 expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/confirm-received-flashcard-envelope/9');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({previewId,confirm:true});
 expect(fetch.mock.calls.map(([,r])=>r.method)).toEqual(['GET','POST','GET']);
 expect(container.textContent).toContain('6 cartões salvos no rascunho');
 expect(container.textContent).toContain('9 aproveitáveis, 17 faltantes');
 expect(started).not.toHaveBeenCalled();
});

test('received timeline keeps three stages and saves without any generation request',async()=>{
 const started=jest.fn();
 const previewId='d'.repeat(64);
 const row={batch:13,status:'response_saved_review',slides:[{number:14,title:'Sequência visual'}],
  receivedTimelinePreview:{previewId,title:'Sequência visual',
   timeline:['Analisar um dado','Separar o que é observado','Registrar o resultado'].map((text,i)=>({label:`Etapa ${i+1}`,text}))}};
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>({...result,rows:[row]})})
  .mockResolvedValueOnce({ok:true,json:async()=>({saved:true,steps:3})})
  .mockResolvedValueOnce({ok:true,json:async()=>({...result,reusableBatches:13,missingBatches:13})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft" onStarted={started}/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 await act(async()=>button('Salvar linha do tempo — sem retomar').closest('details').querySelector('summary').click());
 expect(container.textContent).toContain('Registrar o resultado');
 expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>button('Salvar linha do tempo — sem retomar').click());
 expect(fetch.mock.calls.map(([,r])=>r.method)).toEqual(['GET','POST','GET']);
 expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/confirm-received-timeline/13');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({previewId,confirm:true});
 expect(container.textContent).toContain('Linha do tempo salva com 3 etapas');
 expect(started).not.toHaveBeenCalled();
});

test('diagnosis shows inert text without a save or generation action',async()=>{
 const row={batch:15,status:'response_saved_review',slides:[{number:16,title:'Mapeamento de Processos'}],
  receivedTimelineDiagnosis:{title:'Mapeamento de Processos',format:'Markdown',length:320,recoverable:true,
   preview:[{label:'Etapa 1',text:'<script>unsafe()</script>'}]}};
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>({...result,rows:[row],quote:{...result.quote,complete:false}})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft"/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 const panel=[...container.querySelectorAll('details')].find(x=>x.textContent.includes('Diagnóstico da resposta'));
 await act(async()=>panel.querySelector('summary').click());
 expect(panel.textContent).toContain('<script>unsafe()</script>');
 expect(panel.querySelector('script,button')).toBeNull();
 expect(fetch).toHaveBeenCalledTimes(1);
});

test('five editorial steps are previewed, then bound to an explicit save without resuming',async()=>{
 const started=jest.fn();
 const steps=Array.from({length:5},(_,i)=>({
  label:`Etapa ${i+1}`,text:'Explicação da etapa',example:'Aplicação no atendimento'
 }));
 const revision='a'.repeat(64);
 const row={batch:15,status:'response_saved_review',slides:[{number:16,title:'Mapeamento de Processos'}],
  receivedTimelineDiagnosis:{title:'Mapeamento de Processos',format:'texto ou Markdown fora do JSON',length:36,recoverable:false}};
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>({...result,rows:[row],quote:{...result.quote,complete:false}})})
  .mockResolvedValueOnce({ok:true,json:async()=>({title:'Mapeamento de Processos',timeline:steps,previewId:revision})})
  .mockResolvedValueOnce({ok:true,json:async()=>({saved:true,steps:5})})
  .mockResolvedValueOnce({ok:true,json:async()=>({...result,reusableBatches:15,missingBatches:11})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft" onStarted={started}/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 const field=container.querySelector('textarea');
 await act(async()=>field.closest('details').querySelector('summary').click());
 await act(async()=>{
  Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype,'value').set.call(field,JSON.stringify(steps));
  field.dispatchEvent(new Event('input',{bubbles:true}));
 });
 expect(button('Salvar cinco etapas — preservar original')).toBeUndefined();
 await act(async()=>button('Validar prévia editorial — sem salvar').click());
 expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/preview-editorial-timeline/15');
 await act(async()=>button('Salvar cinco etapas — preservar original').click());
 expect(fetch.mock.calls[2][0]).toBe('/api/agent/sessions/draft/confirm-editorial-timeline/15');
 expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({steps,previewId:revision,confirm:true});
 expect(fetch.mock.calls[3][1].method).toBe('GET');
 expect(container.textContent).toContain('15 aproveitáveis, 11 faltantes');
 expect(started).not.toHaveBeenCalled();
});

test('spending requires separate checkbox and uses dedicated protected routes exactly once',async()=>{
 const started=jest.fn(async()=>{});
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>result})
  .mockResolvedValueOnce({ok:true,json:async()=>({approvalId:'b'.repeat(36)})})
  .mockResolvedValueOnce({ok:true,json:async()=>({status:'processing'})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft" onStarted={started}/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 expect(button('Aprovar teto e gerar somente faltantes').disabled).toBe(true);
 await act(async()=>container.querySelector('input[type="checkbox"]').click());
 await act(async()=>button('Aprovar teto e gerar somente faltantes').click());
 expect(fetch).toHaveBeenCalledTimes(3);
 expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/approve-storyboard-spend');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({revision:result.revision,ceilingBrl:28.25,confirm:true});
 expect(fetch.mock.calls[2][0]).toBe('/api/agent/sessions/draft/generate-storyboard-budgeted');
 expect(started).toHaveBeenCalledTimes(1);
});

test('resume keeps original approval and never creates another budget',async()=>{
 const started=jest.fn(async()=>{});
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>({...result,execution:{consumed:true,canResume:true,approvalId:'old',ceilingBrl:'28.25',reservedCalls:9,reservedBrl:12.23}})})
  .mockResolvedValueOnce({ok:true,json:async()=>({status:'processing'})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft" onStarted={started}/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 expect(button('Aprovar teto e gerar somente faltantes')).toBeUndefined();
 await act(async()=>button('Retomar aprovação existente — sem repetir envios').click());
 expect(fetch).toHaveBeenCalledTimes(2);
 expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/resume-storyboard-budgeted');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({approvalId:'old'});
 expect(started).toHaveBeenCalledTimes(1);
});

test('conceptual completion is a separate explicit choice using the same approval',async()=>{
 const started=jest.fn(async()=>{});
 const received={...result,rows:[{batch:9,status:'response_saved_review',slides:[{number:14,title:'Simulador',type:'simulator'}]}],execution:{consumed:true,canResume:true,approvalId:'old',ceilingBrl:'28.25',reservedCalls:11,reservedBrl:16.94}};
 global.fetch.mockResolvedValueOnce({ok:true,json:async()=>received}).mockResolvedValueOnce({ok:true,json:async()=>({status:'processing'})});
 await act(async()=>root.render(<StoryboardInventory sessionId="draft" onStarted={started}/>));
 await act(async()=>button('Consultar lotes salvos e orçamento — sem gerar').click());
 expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>button('Concluir com simulador conceitual e resumo — mesmo teto').click());
 expect(fetch).toHaveBeenCalledTimes(2);
 expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/complete-conceptual-storyboard-budgeted');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({approvalId:'old',confirmConceptual:true});
 expect(started).toHaveBeenCalledTimes(1);
});
