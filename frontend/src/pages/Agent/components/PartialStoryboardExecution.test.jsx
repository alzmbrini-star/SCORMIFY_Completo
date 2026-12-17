import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PartialStoryboardExecution from './PartialStoryboardExecution';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
global.IS_REACT_ACT_ENVIRONMENT=true;
let host,root;
beforeEach(()=>{host=document.createElement('div');document.body.append(host);root=createRoot(host);global.fetch=jest.fn()});
afterEach(()=>{act(()=>root.unmount());host.remove()});
const report={revision:'revision',partialBatches:1,quote:{complete:true,brl:20.47}};
test('no send on render; explicit consent and ceiling use only partial approval/start once',async()=>{
 const started=jest.fn();fetch.mockResolvedValueOnce({ok:true,json:async()=>({approvalId:'approval'})}).mockResolvedValueOnce({ok:true,json:async()=>({status:'processing'})});
 await act(async()=>root.render(<PartialStoryboardExecution sessionId="draft" data={report} onStarted={started}/>));
 expect(fetch).not.toHaveBeenCalled();expect(host.querySelector('button').disabled).toBe(true);
 await act(async()=>host.querySelector('input[type="checkbox"]').click());
 await act(async()=>host.querySelector('button').click());
 expect(fetch.mock.calls.map(([url])=>url)).toEqual(['/api/agent/sessions/draft/approve-partial-storyboard','/api/agent/sessions/draft/start-partial-storyboard']);
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({revision:'revision',ceilingBrl:20.47,confirm:true});
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({approvalId:'approval'});
 expect(started).toHaveBeenCalledTimes(1);
});
test('consumed approval has no start button and does not submit anything',async()=>{
 await act(async()=>root.render(<PartialStoryboardExecution sessionId="draft" data={{...report,partialExecution:{consumed:true,approvalId:'old',ceilingBrl:20.47,reservedCalls:11,reservedBrl:20.47}}} onStarted={jest.fn()}/>));
 expect(host.querySelector('button')).toBeNull();expect(fetch).not.toHaveBeenCalled();
 expect(host.textContent).toContain('não reinicia');
});
test('failure never switches to generic generation or retries',async()=>{
 fetch.mockResolvedValue({ok:false,json:async()=>({detail:'Teto excedido'})});
 await act(async()=>root.render(<PartialStoryboardExecution sessionId="draft" data={report} onStarted={jest.fn()}/>));
 await act(async()=>host.querySelector('input[type="checkbox"]').click());
 await act(async()=>host.querySelector('button').click());
 expect(fetch).toHaveBeenCalledTimes(1);expect(host.querySelector('[role="alert"]').textContent).toBe('Teto excedido');
});
