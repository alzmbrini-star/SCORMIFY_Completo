import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import axios from 'axios';
import SlideKilnImport from './SlideKilnImport';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));
jest.mock('./ui/button',()=>({Button:props=><button {...props}/>}));
let div,root;
global.IS_REACT_ACT_ENVIRONMENT=true;
beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);root=createRoot(div);jest.clearAllMocks();});
afterEach(()=>{act(()=>root.unmount());div.remove();});
test('unconfigured provider never uploads or converts',async()=>{
 axios.get.mockResolvedValue({data:{configured:false}});
 await act(async()=>root.render(<SlideKilnImport onComplete={jest.fn()}/>));
 expect(div.textContent).toContain('SLIDEKILN_API_KEY');expect(div.querySelector('input[type=file]')).toBeNull();expect(axios.post).not.toHaveBeenCalled();
});

test('image preflight is visible before approval and never converts automatically',async()=>{
 const job={id:'quality',status:'awaiting_approval',filename:'logo.pptx',slides:1,imageQuality:{checked:1,lowResolution:0,limitedZoom:1,unverified:0,items:[{slide:1,name:'Logo ITA',pixels:[222,58],displayPixels:[222,58],recommendedPixels:[444,116],category:'limitedZoom'}]}};
 axios.get.mockImplementation(url=>Promise.resolve({data:url.endsWith('/config')?{configured:true,canApprove:true}:url.endsWith('/jobs')?[job]:job}));
 await act(async()=>root.render(<SlideKilnImport onComplete={jest.fn()}/>));
 const panel=div.querySelector('[aria-label="Qualidade das imagens do PPT"]');
 expect(panel.textContent).toContain('222 × 58');expect(panel.textContent).toContain('444 × 116');
 expect(panel.textContent).toContain('não garante qualidade perfeita');
 expect(panel.textContent).toContain('Alta fidelidade');
 expect(axios.post).not.toHaveBeenCalled();
});
test('file selection only prepares quote; conversion requires both checks',async()=>{
 axios.get.mockResolvedValue({data:{configured:true,canApprove:true}});
 axios.post.mockResolvedValue({data:{id:'q',status:'awaiting_approval',filename:'a.pptx',slides:8,budget:{maxBrl:5.75,maxUsd:1,exchange:{rate:5.7446,asOfDate:'2026-11-26'},notice:'Limite aprovado por arquivo'}}});
 await act(async()=>root.render(<SlideKilnImport onComplete={jest.fn()}/>));
 const input=div.querySelector('input[type=file]');Object.defineProperty(input,'files',{value:[new File(['test'],'a.pptx')],configurable:true});
 await act(async()=>input.dispatchEvent(new Event('change',{bubbles:true})));
 expect(axios.post).toHaveBeenCalledTimes(1);expect(axios.post.mock.calls[0][0]).toMatch(/\/quote$/);
 const button=[...div.querySelectorAll('button')].find(b=>b.textContent==='Aprovar e converter este arquivo');expect(button.disabled).toBe(true);
 const checks=div.querySelectorAll('input[type=checkbox]');await act(async()=>checks[0].click());expect(button.disabled).toBe(true);
 await act(async()=>checks[1].click());expect(button.disabled).toBe(false);
 expect(axios.post).toHaveBeenCalledTimes(1);
});

test('history restores failed import after reopening and recovery never approves a new conversion',async()=>{
 const previous={id:'old',status:'unknown',canRecover:true,filename:'cliente.pptx',slides:30,message:'Pacote excedeu o limite anterior'};
 const done={...previous,status:'completed',canRecover:false,projectId:'recovered-project'};
 let recovered=false;
 axios.get.mockImplementation(url=>Promise.resolve({data:url.endsWith('/config')?{configured:true,canApprove:true}:url.endsWith('/jobs')?[previous]:recovered?done:previous}));
 axios.post.mockImplementation(url=>{expect(url).toMatch(/\/old\/recover$/);recovered=true;return Promise.resolve({data:{...previous,status:'recovering',canRecover:false}});});
 const onComplete=jest.fn();
 await act(async()=>root.render(<SlideKilnImport onComplete={onComplete}/>));
 expect(div.textContent).toContain('cliente.pptx');expect(div.textContent).toContain('Pacote excedeu o limite anterior');
 expect(div.querySelector('[role=alert]').textContent).toContain('Pacote excedeu');
 await act(async()=>root.unmount());root=createRoot(div);
 await act(async()=>root.render(<SlideKilnImport onComplete={onComplete}/>));
 expect(div.textContent).toContain('cliente.pptx');
 const button=[...div.querySelectorAll('button')].find(b=>b.textContent==='Recuperar pacote existente — sem reconverter');
 await act(async()=>button.click());
 expect(axios.post).toHaveBeenCalledTimes(1);
 expect(axios.post.mock.calls[0][0]).not.toMatch(/approve|quote$/);
 expect(onComplete).toHaveBeenCalledWith('recovered-project');
});

test('refresh only reads statuses and does not trigger paid conversion',async()=>{
 axios.get.mockImplementation(url=>Promise.resolve({data:url.endsWith('/config')?{configured:true,canApprove:true}:[]}));
 await act(async()=>root.render(<SlideKilnImport onComplete={jest.fn()}/>));
 const button=[...div.querySelectorAll('button')].find(b=>b.textContent==='Atualizar acompanhamento');
 await act(async()=>button.click());
 expect(axios.post).not.toHaveBeenCalled();
 expect(axios.get.mock.calls.filter(([url])=>url.endsWith('/jobs'))).toHaveLength(2);
});
