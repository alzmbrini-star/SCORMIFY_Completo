import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import RemainingCostCard from './RemainingCostCard';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('quote uses saved-script metadata and never approves or generates on mount',async()=>{
 const host=document.createElement('div');document.body.appendChild(host);const root=createRoot(host);
 const estimate={id:'q',complete:true,estimatedBrl:4.41,suggestedReserveBrl:.88,items:[{kind:'narration_character',label:'Narração',quantity:4004,brl:1.84}],
 narration:{slides:10,characters:4004,source:'saved-script'},exchange:{available:true,rate:5.7407},pricing:{},notice:'Consulta sem geração'};
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({estimate})}));
 const media={'0':{type:'ai_image'}};
 await act(async()=>{root.render(<RemainingCostCard sessionId="draft" mediaConfig={media}/>)});
 await act(async()=>{await new Promise(resolve=>setTimeout(resolve,360))});
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][0]).toBe('/api/agent/sessions/draft/remaining-cost-estimate');
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({mediaConfig:media,includeAssessmentImages:false});
 expect(host.textContent).toContain('10 roteiros salvos completos');expect(host.textContent).toContain('4,41');
 expect(Array.from(host.querySelectorAll('button')).find(b=>b.textContent.startsWith('Registrar aprovação')).disabled).toBe(true);
 await act(async()=>root.unmount());host.remove();
});
