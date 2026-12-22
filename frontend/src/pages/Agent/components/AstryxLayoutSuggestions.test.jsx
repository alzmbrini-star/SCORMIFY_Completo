import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {AstryxSuggestionDialog} from './AstryxLayoutSuggestions';

jest.mock('../../../components/ui/dialog',()=>{
  const W=({children})=><div>{children}</div>;
  return {Dialog:W,DialogContent:W,DialogDescription:W,DialogHeader:W,DialogTitle:W};
});
jest.mock('../../../components/ui/button',()=>({Button:({children,variant,...p})=><button {...p}>{children}</button>}));
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../../utils/htmlUtils',()=>({resolveAssetUrls:v=>v}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
global.IS_REACT_ACT_ENVIRONMENT=true;

const rows=[
  {id:'0',order:1,title:'Abertura',options:['astryx-editorial','reading'],recommended:'astryx-editorial',reason:'Título',suggestedGradient:'iris'},
  {id:'1',order:2,title:'Módulos',options:['astryx-journey','reading'],recommended:'astryx-journey',reason:'Mapa do curso',suggestedGradient:'oceano'},
  {id:'2',order:3,title:'Quiz',options:[],reason:'Atividade protegida'},
];
const base={revision:'saved-revision',fingerprint:'initial',canConfirm:true,slideId:'1',
  choices:{0:'astryx-editorial',1:'astryx-journey'},gradients:{0:null,1:null},
  intensities:{0:'soft',1:'soft'},intensityCatalog:[{id:'soft',name:'Suave'},{id:'visible',name:'Mais visível'}],
  catalog:[{id:'astryx-editorial',name:'Capa editorial'},{id:'astryx-journey',name:'Trilha visual'},{id:'reading',name:'Leitura'}],
  gradientCatalog:[{id:'iris',name:'Violeta'},{id:'oceano',name:'Verde'}],html:'<p>Prévia</p>'};
const reply=(values={})=>({...base,...values,rows:rows.map(r=>({...r,
  choice:(values.choices||base.choices)[r.id],gradient:(values.gradients||base.gradients)[r.id],
  intensity:(values.intensities||base.intensities)[r.id]}))});
const ok=data=>({ok:true,json:async()=>data});
let host,root;
const button=name=>[...host.querySelectorAll('button')].find(b=>b.textContent===name);
const click=name=>act(async()=>button(name).click());
const change=(name,value)=>act(async()=>{
  const e=host.querySelector('select[aria-label="'+name+'"]');
  e.value=value;e.dispatchEvent(new Event('change',{bubbles:true}));
});
const requestAt=i=>JSON.parse(global.fetch.mock.calls[i][1].body);

beforeEach(()=>{
  host=document.createElement('div');document.body.append(host);root=createRoot(host);
  global.fetch=jest.fn(async()=>ok(reply()));
});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();});

test('preview stays read-only; per-slide changes reset approval; confirmation saves only this plan',async()=>{
  const onSaved=jest.fn(),onClose=jest.fn();
  await act(async()=>root.render(<AstryxSuggestionDialog sessionId="draft" initialSlideId="1" onSaved={onSaved} onClose={onClose}/>));
  await click('Preparar sugestões — sem gerar');
  expect(requestAt(0)).toEqual({slideId:'1'});
  expect(button('Confirmar escolhas').disabled).toBe(true);
  expect(host.textContent).toContain('2 de 3 slides compatíveis');
  expect(host.textContent).toContain('Preservado — Atividade protegida');
  await act(async()=>host.querySelector('input[type="checkbox"]').click());
  const choices={0:'astryx-editorial',1:'reading'};
  global.fetch.mockResolvedValueOnce(ok(reply({choices,fingerprint:'layout-edited'})));
  await change('Composição para este slide','reading');
  expect(requestAt(1)).toMatchObject({revision:'saved-revision',choices,gradients:{0:null,1:null}});
  expect(button('Confirmar escolhas').disabled).toBe(true);
  const gradients={0:null,1:'oceano'};
  global.fetch.mockResolvedValueOnce(ok(reply({choices,gradients,fingerprint:'background-edited'})));
  await change('Fundo deste slide','oceano');
  expect(requestAt(2).gradients).toEqual(gradients);
  expect(onSaved).not.toHaveBeenCalled();
  await act(async()=>host.querySelector('input[type="checkbox"]').click());
  const config={slideLayouts:choices,astryxLayoutGradients:{1:'oceano'}};
  global.fetch.mockResolvedValueOnce(ok({config,message:'Escolhas salvas'}));
  await click('Confirmar escolhas');
  expect(global.fetch.mock.calls.map(([url])=>url.split('/').pop())).toEqual(['preview','preview','preview','confirm']);
  expect(requestAt(3)).toMatchObject({confirm:true,fingerprint:'background-edited',choices,gradients});
  expect(onSaved).toHaveBeenCalledWith(config);expect(onClose).toHaveBeenCalledTimes(1);
});

test('bulk backgrounds target compatible slides only and closing never saves',async()=>{
  const onSaved=jest.fn(),onClose=jest.fn();
  await act(async()=>root.render(<AstryxSuggestionDialog sessionId="draft" initialSlideId="1" onSaved={onSaved} onClose={onClose}/>));
  await click('Preparar sugestões — sem gerar');
  global.fetch.mockResolvedValueOnce(ok(reply({gradients:{0:'iris',1:'oceano'}})));
  await change('Fundos para todos os compatíveis','suggested');
  expect(requestAt(1).gradients).toEqual({0:'iris',1:'oceano'});
  global.fetch.mockResolvedValueOnce(ok(reply({gradients:{0:'iris',1:'iris'}})));
  await change('Fundos para todos os compatíveis','iris');
  expect(requestAt(2).gradients).toEqual({0:'iris',1:'iris'});
  await click('Fechar sem salvar');
  expect(global.fetch.mock.calls.every(([url])=>url.endsWith('/preview'))).toBe(true);
  expect(onSaved).not.toHaveBeenCalled();expect(onClose).toHaveBeenCalled();
});

test('a stale draft cannot be confirmed again without review',async()=>{
  await act(async()=>root.render(<AstryxSuggestionDialog sessionId="draft"/>));
  await click('Preparar sugestões — sem gerar');
  await act(async()=>host.querySelector('input[type="checkbox"]').click());
  global.fetch.mockResolvedValueOnce({ok:false,json:async()=>({detail:'Rascunho mudou'})});
  await click('Confirmar escolhas');
  expect(host.querySelector('[role="alert"]').textContent).toBe('Rascunho mudou');
  expect(button('Confirmar escolhas').disabled).toBe(true);
  expect(host.querySelector('iframe')).toBeNull();
});

test('intensity can change one gradient or all colored backgrounds without saving or recoloring',async()=>{
  const gradients={0:'iris',1:'oceano'};
  global.fetch.mockResolvedValueOnce(ok(reply({gradients})));
  await act(async()=>root.render(<AstryxSuggestionDialog sessionId="draft" initialSlideId="1"/>));
  await click('Preparar sugestões — sem gerar');
  expect(host.querySelector('select[aria-label="Intensidade deste slide"]').value).toBe('soft');
  await act(async()=>host.querySelector('input[type="checkbox"]').click());
  global.fetch.mockResolvedValueOnce(ok(reply({gradients,intensities:{0:'soft',1:'visible'}})));
  await change('Intensidade deste slide','visible');
  expect(requestAt(1)).toMatchObject({gradients,intensities:{0:'soft',1:'visible'}});
  expect(button('Confirmar escolhas').disabled).toBe(true);
  global.fetch.mockResolvedValueOnce(ok(reply({gradients,intensities:{0:'visible',1:'visible'}})));
  await change('Intensidade para todos os degradês','visible');
  expect(requestAt(2)).toMatchObject({gradients,intensities:{0:'visible',1:'visible'}});
  expect(host.textContent).toContain('Capa editorial · Violeta · Mais visível');
  expect(global.fetch.mock.calls.every(([url])=>url.endsWith('/preview'))).toBe(true);
});
