import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PartialStoryboardRecovery from './PartialStoryboardRecovery';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({'X-Test':'owner'})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
global.IS_REACT_ACT_ENVIRONMENT=true;
test('partial salvage previews then confirms only the local route and escapes received markup',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host),saved=jest.fn();
 const snapshot={recoveredSlides:1,missingSlides:1,reviewSlides:0,rows:[{id:'one',title:'Recebido',status:'valid',text:'<script>unsafe()</script>',received:{id:'one',text:'original'}},{id:'two',title:'Ausente',status:'missing'}]};
 const row={batch:1,partialResponseDigest:'raw',partialReview:snapshot};
 global.fetch=jest.fn().mockResolvedValueOnce({ok:true,json:async()=>({previewId:'preview',snapshot})})
  .mockResolvedValueOnce({ok:true,json:async()=>({confirmed:true})});
 const button=()=>host.querySelector('button');
 await act(async()=>root.render(<PartialStoryboardRecovery sessionId="draft" fingerprint="fp" row={row} onSaved={saved}/>));
 expect(fetch).not.toHaveBeenCalled();expect(host.querySelector('script')).toBeNull();
 expect(host.textContent).toContain('<script>unsafe()</script>');
 await act(async()=>button().click());
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({fingerprint:'fp',sourceDigest:'raw',confirm:false});
 expect(saved).not.toHaveBeenCalled();
 await act(async()=>button().click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({confirm:true,previewId:'preview'});
 expect(fetch.mock.calls.every(([url])=>url.endsWith('/recover-partial-storyboard/1'))).toBe(true);
 expect(saved).toHaveBeenCalledTimes(1);
 await act(async()=>root.render(<PartialStoryboardRecovery sessionId="draft" fingerprint="fp" row={{...row,partialConfirmed:true}} onSaved={saved}/>));
 expect(button()).toBeNull();expect(host.textContent).toContain('retomada permanece bloqueada');
 await act(async()=>root.unmount());host.remove();
});
