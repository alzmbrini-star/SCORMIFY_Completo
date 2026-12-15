import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import NarrationCostSummary,{useNarrationReference} from './NarrationCostSummary';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,host;
beforeEach(()=>{host=document.createElement('div');document.body.appendChild(host);root=createRoot(host);global.fetch=jest.fn()});
afterEach(()=>{act(()=>root.unmount());host.remove()});
const reference={rate:{model:'eleven_multilingual_v2',unitUsd:.00008,source:'https://elevenlabs.io/pricing/api',checkedAt:'2026-12-15'},exchange:{available:true,rate:5.7407,asOfDate:'2026-12-11'}};
test('4004 saved characters show BRL 1.84 and reference not a claimed account plan',async()=>{
 await act(async()=>root.render(<NarrationCostSummary characters={4004} reference={reference}/>));
 expect(host.textContent).toContain('1,84');expect(host.textContent).toContain('4.004');expect(host.textContent).toContain('0.3203');
 expect(host.textContent).not.toContain('Starter');expect(host.textContent).toContain('não consulta sua assinatura');expect(fetch).not.toHaveBeenCalled();
});
test('absent reference is unknown not free',async()=>{
 await act(async()=>root.render(<NarrationCostSummary characters={4004} reference={null}/>));
 expect(host.textContent).toContain('A confirmar');expect(host.textContent).not.toContain('R$ 0,00');
});
test('hook only performs authenticated GET never audio or approval',async()=>{
 fetch.mockResolvedValue({ok:true,json:async()=>reference});
 function View(){const value=useNarrationReference(true);return <NarrationCostSummary characters={4004} reference={value}/>}
 await act(async()=>root.render(<View/>));
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch).toHaveBeenCalledWith('/api/agent/narration-reference',{method:'GET',headers:{'X-Test':'owner'}});
 expect(host.textContent).toContain('1,84');
});
