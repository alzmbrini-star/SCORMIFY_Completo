import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {renderToStaticMarkup} from 'react-dom/server';
import DidacticImportPanel from './DidacticImportPanel';
import DidacticMediaPanel,{visualSuggestion} from './DidacticMediaPanel';
import DidacticSourceReview from './DidacticSourceReview';
import DidacticOrganizationAIReview from './DidacticOrganizationAIReview';
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({Authorization:'Bearer TEST_ONLY'})}));
jest.mock('./RemainingCostCard',()=>()=> <section>Orçamento em reais antes de gerar</section>);
jest.mock('./MediaAssessmentOptions',()=>()=> <section>Atividades propostas</section>);
let host,root;
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);global.fetch=jest.fn();});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.clearAllMocks();});
const slides=[
 {id:'source1',type:'content',title:'Escuta',sourceExcerpt:'Escute antes de responder.',didacticSourceBlocks:['b1'],elements:[{content:'<p>Escute antes de responder.</p>'}]},
 {id:'source2',type:'content',title:'Original visual',sourceExcerpt:'Legenda original',didacticSourceBlocks:['b2'],elements:[{content:'<img src="/original.png">'}]},
 {id:'activity',type:'scenario',title:'Decisão',derivedActivity:'scenario'}
];
test('new mode explains original preservation, local preview and paid activity approval without removing current paths',()=>{
 const markup=renderToStaticMarkup(<DidacticImportPanel ensureSession={()=>{}} onReady={()=>{}}/>);
 for(const text of ['Estruturação Didática','sem reescrever','sem IA ou créditos','após revisão e aprovação do orçamento','DOCX, PPTX e PDF'])expect(markup).toContain(text);
 expect(markup).toContain('multiple=""');expect(markup).toContain('disabled=""');
});
test('multipart import calls only the new source route and never a converter or generation endpoint',async()=>{
 const ready=jest.fn(),ensure=jest.fn(async()=> 'draft');
 fetch.mockResolvedValue({ok:true,json:async()=>({structure:{modules:[]},config:{contentMode:'didactic_structuring'}})});
 await act(async()=>root.render(<DidacticImportPanel ensureSession={ensure} onReady={ready}/>));
 const input=host.querySelector('input[type=file]');Object.defineProperty(input,'files',{value:[new File(['test only'],'a.docx'),new File(['test only'],'b.pdf')]});
 await act(async()=>input.dispatchEvent(new Event('change',{bubbles:true})));
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Preparar estrutura')).click());
 expect(fetch).toHaveBeenCalledTimes(1);const [url,options]=fetch.mock.calls[0];
 expect(url).toBe('/api/agent/sessions/draft/didactic-import');expect(options.headers.Authorization).toBe('Bearer TEST_ONLY');
 expect(options.body.getAll('files')).toHaveLength(2);
 expect(JSON.parse(options.body.get('settings')).contentMode).toBe('didactic_structuring');
 expect(ready).toHaveBeenCalledTimes(1);
});
test('illustration proposals are opt-in, avoid original images and preserve client selections without calling AI',async()=>{
 const set=jest.fn();const previous={'0':{type:'none'},'1':{type:'didactic_upload',didacticImageUrl:'/client.png'}};
 await act(async()=>root.render(<DidacticMediaPanel storyboard={{slides}} mediaConfig={previous} setMediaConfig={set} sessionId="draft" onConfirm={()=>{}}/>));
 expect(host.querySelector('select').value).toBe('none');
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Propor ilustrações')).click());
 const next=set.mock.calls[0][0](previous);
 expect(next['0'].type).toBe('ai_image');expect(next['1']).toEqual(previous['1']);
 expect(next['0'].didacticImagePrompt).toBe(visualSuggestion(slides[0]));expect(fetch).not.toHaveBeenCalled();
 expect(visualSuggestion({...slides[0],sourceExcerpt:'x'.repeat(5000)}).length).toBeLessThanOrEqual(1500);
});
test('client image upload is authenticated, selects only an additional resource and never generates AI media',async()=>{
 const set=jest.fn();fetch.mockResolvedValue({ok:true,json:async()=>({url:'/api/projects/temp/assets/client_123.png',originalName:'cliente.png'})});
 await act(async()=>root.render(<DidacticMediaPanel storyboard={{slides}} mediaConfig={{'0':{type:'didactic_upload'}}} setMediaConfig={set} sessionId="draft" onConfirm={()=>{}}/>));
 const input=host.querySelector('input[type=file]');Object.defineProperty(input,'files',{value:[new File(['test only'],'cliente.png',{type:'image/png'})]});
 await act(async()=>input.dispatchEvent(new Event('change',{bubbles:true})));
 expect(fetch).toHaveBeenCalledTimes(1);
 expect(fetch.mock.calls[0][0]).toBe('/api/agent/sessions/draft/didactic-image-upload');
 expect(fetch.mock.calls[0][1].headers.Authorization).toBe('Bearer TEST_ONLY');
 const next=set.mock.calls.at(-1)[0]({});expect(next['0'].type).toBe('didactic_upload');
 expect(next['0'].didacticImageUrl).toBe('/api/projects/temp/assets/client_123.png');
});
test('saving preview choices never approves costs or calls course generation',async()=>{
 const confirm=jest.fn();fetch.mockResolvedValue({ok:true,json:async()=>({saved:true,generated:false,approved:false})});
 await act(async()=>root.render(<DidacticMediaPanel storyboard={{slides}} mediaConfig={{'0':{type:'none'}}} setMediaConfig={jest.fn()} sessionId="draft" onConfirm={confirm}/>));
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Salvar escolhas da prévia')).click());
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][0]).toBe('/api/agent/sessions/draft/didactic-media-preview');
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({mediaConfig:{'0':{type:'none'}},slideIds:slides.map(s=>s.id)});
 expect(confirm).not.toHaveBeenCalled();expect(host.textContent).toContain('Nenhum orçamento aprovado');
});
test('unresolved extraction blocks source confirmation; auditing does not invoke generation',async()=>{
 const callback=jest.fn();fetch.mockResolvedValue({ok:true,json:async()=>({sources:[],blocking:['Gráfico pendente'],approved:false,revision:'r'})});
 await act(async()=>root.render(<DidacticSourceReview sessionId="draft" storyboard={{slides:[]}} onApproved={callback}/>));
 const button=Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Confirmar prévia'));
 expect(button.disabled).toBe(true);expect(host.textContent).toContain('Gráfico pendente');
 expect(fetch.mock.calls[0][0]).toBe('/api/agent/sessions/draft/didactic-audit');
 expect(fetch).toHaveBeenCalledTimes(1);
});
test('optional AI module suggestion requires explicit price approval and a separate apply confirmation',async()=>{
 const saved=jest.fn(),structure={modules:[{id:'m',title:'Proposta revisável',slides:[{id:'s',didacticSourceBlocks:['b1'],sourceRefs:['b1'],sourceExcerpt:'Original preservado'}]}]};
 fetch.mockResolvedValueOnce({ok:true,json:async()=>({quote:{id:'q',complete:true,model:'gpt-4o',estimatedBrl:.4,basis:'TEST ONLY'}})})
  .mockResolvedValueOnce({ok:true,json:async()=>({preview:{id:'p',structure}})})
  .mockResolvedValueOnce({ok:true,json:async()=>({structure})});
 await act(async()=>root.render(<DidacticOrganizationAIReview sessionId="draft" onSaved={saved}/>));
 expect(fetch).not.toHaveBeenCalled();
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Consultar orçamento')).click());
 const approve=Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Aprovar custo'));
 expect(approve.disabled).toBe(true);expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>{
  const input=host.querySelector('input[inputmode=decimal]');
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'1');
  input.dispatchEvent(new Event('input',{bubbles:true}));
 });
 await act(async()=>host.querySelector('input[type=checkbox]').click());
 await act(async()=>approve.click());
 expect(fetch).toHaveBeenCalledTimes(2);expect(saved).not.toHaveBeenCalled();
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({confirm:true,quoteId:'q',ceilingBrl:1});
 expect(host.textContent).toContain('ainda não aplicada');
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Aplicar proposta')).click());
 expect(fetch).toHaveBeenCalledTimes(3);expect(saved).toHaveBeenCalledWith(structure);
});
test('background import is polled rather than posting the same source again',async()=>{
 const ready=jest.fn();
 fetch.mockResolvedValueOnce({ok:true,json:async()=>({status:'processing'})})
  .mockResolvedValueOnce({ok:true,json:async()=>({status:'completed',structure:{modules:[]},config:{contentMode:'didactic_structuring'}})});
 await act(async()=>root.render(<DidacticImportPanel ensureSession={async()=> 'draft'} onReady={ready}/>));
 const input=host.querySelector('input[type=file]');Object.defineProperty(input,'files',{value:[new File(['test only'],'a.docx')]});
 await act(async()=>input.dispatchEvent(new Event('change',{bubbles:true})));
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Preparar estrutura')).click());
 expect(fetch).toHaveBeenCalledTimes(2);expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/draft/didactic-import-status');
 expect(fetch.mock.calls.filter(([,o])=>o.method==='POST')).toHaveLength(1);expect(ready).toHaveBeenCalledTimes(1);
});
