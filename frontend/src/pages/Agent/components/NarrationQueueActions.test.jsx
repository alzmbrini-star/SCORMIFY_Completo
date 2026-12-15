import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Queue from './NarrationQueueActions';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
test('explicit pending-only action never sends on mount or for failed/processing rows',async()=>{
 globalThis.IS_REACT_ACT_ENVIRONMENT=true;const host=document.createElement('div'),root=createRoot(host),update=jest.fn();
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({status:'ok'})}));
 await act(async()=>root.render(<Queue projectId="p" status={{slides:[{status:'pending'}]}} onUpdate={update}/>));expect(fetch).not.toHaveBeenCalled();
 await act(async()=>host.querySelector('button').click());expect(fetch.mock.calls[0][0]).toBe('/api/agent/projects/p/generate-narration');expect(update).toHaveBeenCalledTimes(1);
 await act(async()=>root.render(<Queue projectId="p" status={{slides:[{status:'failed'},{status:'processing'},{status:'pending'}]}}/>));expect(host.querySelector('button')).toBeNull();
 await act(async()=>root.unmount());
});
test('recovery first reads and only attaches after a separate confirmation',async()=>{
 const host=document.createElement('div'),root=createRoot(host),update=jest.fn();
 global.fetch=jest.fn(async(url,options)=>({ok:true,json:async()=>options?.method==='POST'?{restored:1,message:'Vinculado'}:{id:'review',missing:1,rows:[{slide:1,slideId:'s',title:'Lição',attached:false}]}}));
 await act(async()=>root.render(<Queue projectId="p" status={{missingAttachments:1,slides:[{status:'file_ready_unattached'}]}} onUpdate={update}/>));
 expect(fetch).not.toHaveBeenCalled();await act(async()=>host.querySelector('button').click());expect(fetch.mock.calls[0][1].method).toBeUndefined();
 await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent.startsWith('Confirmar recuperação')).click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({reviewId:'review',confirm:true});expect(update).toHaveBeenCalledTimes(1);
 await act(async()=>root.unmount());
});
