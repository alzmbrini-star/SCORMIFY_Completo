import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Dialog from './SlideLayoutDialog';
jest.mock('./ui/dialog',()=>{const W=({children})=><div>{children}</div>;return {Dialog:W,DialogContent:W,DialogHeader:W,DialogTitle:W,DialogDescription:W};});
jest.mock('./ui/button',()=>({Button:({children,variant,...p})=><button {...p}>{children}</button>}));
jest.mock('../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../utils/htmlUtils',()=>({resolveAssetUrls:v=>v}));
global.IS_REACT_ACT_ENVIRONMENT=true;
const review={eligible:1,fingerprint:'revision',previewIndex:0,html:'<p>Original</p>',rows:[{id:'s',slide:1,title:'Lição',eligible:true,resolved:'split',reason:'Compatível'},{id:'q',slide:2,title:'Quiz',eligible:false,reason:'Protegido'}]};
let host,root;
beforeEach(()=>{host=document.createElement('div');document.body.append(host);root=createRoot(host);global.fetch=jest.fn(async()=>({ok:true,json:async()=>review}));});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();});
const button=text=>[...host.querySelectorAll('button')].find(e=>e.textContent===text);
const click=async text=>act(async()=>button(text).click());

test('preview does not apply; confirmation is separate and scope is explicit',async()=>{
 const save=jest.fn(),done=jest.fn(),close=jest.fn();
 await act(async()=>root.render(<Dialog projectId="p" currentSlideId="s" beforePreview={save} onSaved={done} onClose={close}/>));
 expect(button('Confirmar e aplicar layout').disabled).toBe(true);
 await click('Salvar edições e preparar prévia');
 expect(save).toHaveBeenCalledTimes(1);expect(fetch).toHaveBeenCalledTimes(1);
 expect(fetch.mock.calls[0][0]).toBe('/api/projects/p/slide-layouts/preview');
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({layout:'auto',slideIds:['s'],previewIndex:0});
 expect(host.textContent).toContain('1 protegido(s)');expect(button('Confirmar e aplicar layout').disabled).toBe(true);
 await act(async()=>host.querySelector('[aria-label="Confirmar revisão dos layouts"]').click());
 await click('Confirmar e aplicar layout');
 expect(fetch.mock.calls[1][0]).toBe('/api/projects/p/slide-layouts/apply');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({fingerprint:'revision',confirm:true,slideIds:['s']});
 expect(done).toHaveBeenCalledTimes(1);expect(close).toHaveBeenCalledTimes(1);
});

test('changing layout invalidates preview and approval; cancel never applies',async()=>{
 const close=jest.fn();await act(async()=>root.render(<Dialog sessionId="a" currentSlideId="0" onClose={close}/>));
 await click('Preparar prévia — sem aplicar');
 await act(async()=>host.querySelector('[aria-label="Confirmar revisão dos layouts"]').click());
 await act(async()=>[...host.querySelectorAll('button')].find(e=>e.textContent.startsWith('Cartões')).click());
 expect(button('Confirmar layouts para o novo curso').disabled).toBe(true);expect(host.querySelector('iframe')).toBeNull();
 await click('Cancelar sem aplicar');expect(close).toHaveBeenCalledTimes(1);expect(fetch).toHaveBeenCalledTimes(1);
});

test('all-slides Agent confirmation only stores layout choices, not course generation',async()=>{
 const done=jest.fn();await act(async()=>root.render(<Dialog sessionId="a" currentSlideId="0" onClose={()=>{}} onSaved={done}/>));
 await act(async()=>{const e=host.querySelector('[aria-label="Alcance do layout"]');e.value='all';e.dispatchEvent(new Event('change',{bubbles:true}));});
 await click('Preparar prévia — sem aplicar');expect(JSON.parse(fetch.mock.calls[0][1].body).slideIds).toEqual([]);
 await act(async()=>host.querySelector('[aria-label="Confirmar revisão dos layouts"]').click());
 await click('Confirmar layouts para o novo curso');
 expect(fetch.mock.calls[1][0]).toBe('/api/agent/sessions/a/slide-layouts/apply');
 expect(fetch.mock.calls.every(([url])=>url.includes('/slide-layouts/'))).toBe(true);expect(done).toHaveBeenCalled();
});

test('conflict drops preview and cannot reapply stale approval',async()=>{
 await act(async()=>root.render(<Dialog projectId="p" currentSlideId="s" onClose={()=>{}}/>));
 await click('Salvar edições e preparar prévia');
 await act(async()=>host.querySelector('[aria-label="Confirmar revisão dos layouts"]').click());
 fetch.mockResolvedValueOnce({ok:false,json:async()=>({detail:'O curso mudou.'})});
 await click('Confirmar e aplicar layout');expect(host.textContent).toContain('O curso mudou.');expect(button('Confirmar e aplicar layout').disabled).toBe(true);
});

test.each([
 ['Capa editorial','astryx-editorial'],
 ['Explicação com diagrama','astryx-diagram'],
 ['Comparação em cartões','astryx-comparison'],
])('Astryx: %s previews the saved course without saving or applying',async(name,layout)=>{
 const save=jest.fn(),close=jest.fn();
 await act(async()=>root.render(<Dialog projectId="p" currentSlideId="s" beforePreview={save} onClose={close}/>));
 await act(async()=>[...host.querySelectorAll('button')].find(e=>e.querySelector('strong')?.textContent===name).click());
 await click('Preparar prévia — sem aplicar');
 expect(save).not.toHaveBeenCalled();
 expect(fetch).toHaveBeenCalledTimes(1);
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({layout,slideIds:['s']});
 expect(button('Confirmar e aplicar layout').disabled).toBe(true);
 await click('Cancelar sem aplicar');
 expect(fetch).toHaveBeenCalledTimes(1);
});

const gradientReview={...review,changed:1,rows:[{...review.rows[0],gradient:'oceano',intensity:'visible',changed:true},review.rows[1]]};
const select=async(label,value)=>act(async()=>{const el=host.querySelector(`[aria-label="${label}"]`);el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}));});
const openGradients=async()=>act(async()=>[...host.querySelectorAll('button')].find(e=>e.querySelector('strong')?.textContent==='Degradês escuros').click());

test.each([['one',['s']],['all',[]]])('Editor previews dark gradients without saving, then confirms only the reviewed scope (%s)',async(scope,ids)=>{
 const save=jest.fn(),done=jest.fn();
 fetch.mockResolvedValue({ok:true,json:async()=>gradientReview});
 await act(async()=>root.render(<Dialog projectId="p" currentSlideId="s" beforePreview={save} onSaved={done} onClose={()=>{}}/>));
 await openGradients();
 await select('Alcance do layout',scope);
 await select('Fundo Astryx','oceano');
 await select('Intensidade do degradê','visible');
 await click('Preparar prévia — sem aplicar');
 expect(save).not.toHaveBeenCalled();
 expect(fetch).toHaveBeenCalledTimes(1);
 expect(fetch.mock.calls[0][0]).toBe('/api/projects/p/astryx-gradients/preview');
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({gradient:'oceano',intensity:'visible',slideIds:ids,previewIndex:0});
 expect(host.textContent).toContain('Verde-petróleo · Mais visível');
 expect(button('Confirmar e aplicar fundo Astryx').disabled).toBe(true);
 await act(async()=>host.querySelector('[aria-label="Confirmar revisão dos degradês"]').click());
 await click('Confirmar e aplicar fundo Astryx');
 expect(fetch.mock.calls[1][0]).toBe('/api/projects/p/astryx-gradients/apply');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({gradient:'oceano',intensity:'visible',slideIds:ids,fingerprint:'revision',confirm:true});
 expect(save).not.toHaveBeenCalled();expect(done).toHaveBeenCalledTimes(1);
});

test('changing intensity or removing the gradient requires a new review; no-op and cancel never apply',async()=>{
 fetch.mockResolvedValue({ok:true,json:async()=>gradientReview});
 await act(async()=>root.render(<Dialog projectId="p" currentSlideId="s" onClose={()=>{}}/>));
 await openGradients();
 await click('Preparar prévia — sem aplicar');
 await act(async()=>host.querySelector('[aria-label="Confirmar revisão dos degradês"]').click());
 await select('Intensidade do degradê','visible');
 expect(host.querySelector('iframe')).toBeNull();
 expect(button('Confirmar e aplicar fundo Astryx').disabled).toBe(true);
 await select('Fundo Astryx','original');
 expect(host.querySelector('[aria-label="Intensidade do degradê"]')).toBeNull();
 fetch.mockResolvedValueOnce({ok:true,json:async()=>({...gradientReview,changed:0})});
 await click('Preparar prévia — sem aplicar');
 expect(JSON.parse(fetch.mock.calls[1][1].body).gradient).toBe('original');
 expect(button('Confirmar e aplicar fundo Astryx').disabled).toBe(true);
 await click('Cancelar sem aplicar');
 expect(fetch.mock.calls.every(([url])=>url.endsWith('/preview'))).toBe(true);
});
