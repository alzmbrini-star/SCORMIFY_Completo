import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import RichTextEditor from './RichTextEditor';
jest.mock('./ui/popover',()=>({Popover:({children})=><div>{children}</div>,PopoverTrigger:({children})=><>{children}</>,PopoverContent:({children})=><div>{children}</div>}));
jest.mock('./ui/select',()=>({Select:({children})=><div>{children}</div>,SelectContent:({children})=><div>{children}</div>,SelectItem:({children})=><div>{children}</div>,SelectTrigger:({children})=><div>{children}</div>,SelectValue:()=>null}));
jest.mock('./ui/button',()=>({Button:({children,size,variant,...p})=><button {...p}>{children}</button>}));
jest.mock('./ui/label',()=>({Label:({children,...p})=><label {...p}>{children}</label>}));
jest.mock('./ui/input',()=>({Input:p=><input {...p}/>}));
jest.mock('./ui/textarea',()=>({Textarea:p=><textarea {...p}/>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,oldCommand,oldRaf;
beforeEach(()=>{host=document.createElement('div');document.body.append(host);root=createRoot(host);oldCommand=document.execCommand;oldRaf=window.requestAnimationFrame;window.requestAnimationFrame=fn=>{fn();return 1;};document.execCommand=jest.fn(()=>true);});
afterEach(()=>{act(()=>root.unmount());host.remove();window.getSelection().removeAllRanges();document.execCommand=oldCommand;window.requestAnimationFrame=oldRaf;});
test('opening legacy text preserves explicit CSS over the old font size attribute',async()=>{
 const change=jest.fn();await act(async()=>root.render(<RichTextEditor content={'<p><font size="7" color="red" style="font-size:36px;color:blue"><strong>Texto</strong></font></p>'} onChange={change}/>));
 const editor=host.querySelector('[contenteditable]'),span=editor.querySelector('span');
 expect(span.style.fontSize).toBe('36px');expect(span.style.color).toBe('blue');expect(span.querySelector('strong').textContent).toBe('Texto');
 expect(editor.style.fontSize).toBe('14px');expect(change.mock.calls[0][0]).toContain('font-size:36px');
});
test('toolbar shows existing 50px exactly and does not pretend it is the closest preset',async()=>{
 await act(async()=>root.render(<RichTextEditor content={'<p><span style="font-size:50px">Texto</span></p>'} onChange={()=>{}}/>));
 const text=host.querySelector('[contenteditable] span').firstChild,range=document.createRange();range.selectNodeContents(text);
 window.getSelection().removeAllRanges();window.getSelection().addRange(range);
 act(()=>document.dispatchEvent(new Event('selectionchange')));
 expect(host.querySelector('[title="Tamanho da fonte"]').textContent).toBe('50px');
 const item=[...host.querySelectorAll('button')].find(b=>b.textContent==='36px');
 expect(item).toBeDefined();
});
test('font menu retains old presets and offers larger sizes through 72px without automatic changes',async()=>{
 const change=jest.fn();await act(async()=>root.render(<RichTextEditor content="<p>Intacto</p>" onChange={change}/>));
 const labels=[...host.querySelectorAll('button')].map(b=>b.textContent);
 for(const size of [10,12,14,16,18,24,36,40,48,60,72])expect(labels).toContain(size+'px');
 expect(labels).not.toContain('96px');expect(change).not.toHaveBeenCalled();
});
