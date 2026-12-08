import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import WhiteboardDialog,{WhiteboardPlanPreview} from './WhiteboardDialog';
import {ensureTimelineFonts} from '../../../lib/timelineFonts';
jest.mock('../../../lib/timelineFonts',()=>({ensureTimelineFonts:jest.fn(()=>Promise.resolve())}));
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../components/ui/dialog',()=>({Dialog:({open,children})=>open?<div>{children}</div>:null,DialogContent:({children})=><div>{children}</div>,DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h1>{children}</h1>,DialogFooter:({children})=><div>{children}</div>}));
jest.mock('../../../components/ui/select',()=>{const React=require('react'),Context=React.createContext();return {Select:({children,onValueChange})=><Context.Provider value={onValueChange}>{children}</Context.Provider>,SelectTrigger:({children})=><div>{children}</div>,SelectValue:()=>null,SelectContent:({children})=><div>{children}</div>,SelectItem:({children,value})=>{const change=React.useContext(Context);return <button onClick={()=>change(value)}>{children}</button>;}};});
jest.mock('../../../components/ui/button',()=>({Button:({children,size,variant,...p})=><button {...p}>{children}</button>}));
jest.mock('../../../components/ui/input',()=>({Input:p=><input {...p}/>}));
jest.mock('../../../components/ui/textarea',()=>({Textarea:p=><textarea {...p}/>}));
jest.mock('../../../components/ui/label',()=>({Label:({children,...p})=><label {...p}>{children}</label>}));
jest.mock('../../../components/ui/switch',()=>({Switch:({checked,onCheckedChange,...p})=><input {...p} type="checkbox" checked={checked} onChange={e=>onCheckedChange(e.target.checked)}/>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,oldInnerText;
beforeEach(()=>ensureTimelineFonts.mockResolvedValue());
beforeEach(()=>{oldInnerText=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'innerText');Object.defineProperty(HTMLElement.prototype,'innerText',{configurable:true,get(){return this.textContent;},set(value){this.textContent=value;}});localStorage.clear();host=document.createElement('div');document.body.append(host);root=createRoot(host);global.fetch=jest.fn(async()=>({ok:true,json:async()=>({fonts:[{id:'caveat',label:'Caveat (manuscrita)'},{id:'cabin_sketch',label:'Chalk — Cabin Sketch (giz)'},{id:'fredericka_the_great',label:'Chalk — Fredericka the Great (giz)'}]})}));ensureTimelineFonts.mockClear();});
afterEach(()=>{act(()=>root.unmount());host.remove();localStorage.clear();if(oldInnerText)Object.defineProperty(HTMLElement.prototype,'innerText',oldInnerText);else delete HTMLElement.prototype.innerText;});
test('Whiteboard offers both Chalk fonts, updates text preview and never starts a render on selection',async()=>{
 await act(async()=>root.render(<WhiteboardDialog open projectId="test" slideId="s" defaultText="Ação e cooperação"/>));
 for(const [name,css] of [['Cabin Sketch','Cabin Sketch'],['Fredericka the Great','Fredericka the Great']]){
  const option=[...host.querySelectorAll('button')].find(b=>b.textContent===`Chalk — ${name} (giz)`);
  expect(option).toBeDefined();await act(async()=>option.click());
  expect(host.querySelector('[data-testid="whiteboard-text-editor"]').style.fontFamily).toContain(css);
 }
 expect(ensureTimelineFonts).toHaveBeenCalled();expect(global.fetch.mock.calls.every(([,init])=>!init?.method||init.method==='GET')).toBe(true);
 expect(host.querySelector('[data-testid="whiteboard-text-editor"]').textContent).toContain('Ação e cooperação');
});
test('plan text preview uses the selected Chalk family without altering operations',()=>{
 const plan={ops:[{type:'text',text:'Empatia',x:100,y:100,font_size:72,color:'#2563eb'}]},before=JSON.stringify(plan);
 act(()=>root.render(<WhiteboardPlanPreview plan={plan} fontFamily="fredericka_the_great"/>));
 expect(host.querySelector('text').getAttribute('font-family')).toContain('Fredericka the Great');expect(JSON.stringify(plan)).toBe(before);
});
