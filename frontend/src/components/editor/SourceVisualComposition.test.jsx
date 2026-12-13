import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import axios from 'axios';
import SourceVisualComposition from './SourceVisualComposition';
jest.mock('axios');
jest.mock('../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../utils/htmlUtils',()=>({resolveAssetUrls:x=>x}));
jest.mock('../ui/dialog',()=>({Dialog:({open,children})=>open?<div>{children}</div>:null,DialogContent:({children})=><div>{children}</div>,DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>,DialogDescription:({children})=><p>{children}</p>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let container,root;
const project={id:'p',updatedAt:'v1',course:{slides:[{id:'s'}]}};
const review={fingerprint:'token',sourceCount:67,pendingCount:36,previewIndex:0,html:'<p>Preview</p>',rows:[{id:'s',slide:1,title:'Origem',panels:2}]};
const button=text=>Array.from(container.querySelectorAll('button')).find(b=>b.textContent===text);
beforeEach(()=>{jest.clearAllMocks();container=document.createElement('div');root=createRoot(container);axios.get.mockResolvedValue({data:review});axios.post.mockResolvedValue({data:{}});});
afterEach(async()=>{await act(async()=>root.unmount());});
async function prepare(done=jest.fn()){
 await act(async()=>root.render(<SourceVisualComposition project={project} onSaved={done}/>));
 await act(async()=>button('Revisar composição dos originais — sem IA').click());
 expect(axios.get).not.toHaveBeenCalled();
 await act(async()=>button('Preparar revisão dos originais — sem aplicar').click());
 expect(container.textContent).toContain('67 slides serão mantidos');
}
test('preview and cancel never apply and only explicit confirmed click writes once',async()=>{
 const saved=jest.fn();await prepare(saved);
 expect(axios.post).not.toHaveBeenCalled();
 const apply=button('Confirmar composição em todos os originais — sem IA');expect(apply.disabled).toBe(true);
 await act(async()=>container.querySelector('input').click());
 await act(async()=>{apply.click();apply.click();});
 expect(axios.post).toHaveBeenCalledTimes(1);expect(saved).toHaveBeenCalledTimes(1);
 expect(axios.post.mock.calls[0][1]).toEqual({confirm:true,fingerprint:'token'});
});
test('changed local project blocks confirmation',async()=>{
 await prepare();await act(async()=>container.querySelector('input').click());
 await act(async()=>root.render(<SourceVisualComposition project={{...project,updatedAt:'v2'}} onSaved={jest.fn()}/>));
 await act(async()=>button('Confirmar composição em todos os originais — sem IA').click());
 expect(axios.post).not.toHaveBeenCalled();expect(container.querySelector('[role=alert]').textContent).toContain('curso mudou');
});
test('cancel leaves course unchanged',async()=>{
 await prepare();await act(async()=>button('Cancelar sem aplicar').click());
 expect(axios.post).not.toHaveBeenCalled();expect(container.querySelector('iframe')).toBeNull();
});
