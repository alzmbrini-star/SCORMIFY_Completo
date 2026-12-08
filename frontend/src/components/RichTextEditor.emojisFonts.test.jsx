import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {RichTextEditor} from './RichTextEditor';
import {ensureTimelineFonts} from '../lib/timelineFonts';
jest.mock('../lib/timelineFonts',()=>({...jest.requireActual('../lib/timelineFonts'),ensureTimelineFonts:jest.fn(()=>Promise.resolve())}));
jest.mock('./ui/popover',()=>({Popover:({children})=><div>{children}</div>,PopoverTrigger:({children})=><>{children}</>,PopoverContent:({children})=><div>{children}</div>}));
jest.mock('./ui/select',()=>({Select:({children})=><div>{children}</div>,SelectContent:({children})=><div>{children}</div>,SelectItem:({children})=><div>{children}</div>,SelectTrigger:({children})=><div>{children}</div>,SelectValue:()=>null}));
jest.mock('./ui/button',()=>({Button:({children,size,variant,...p})=><button {...p}>{children}</button>}));
jest.mock('./ui/label',()=>({Label:({children,...p})=><label {...p}>{children}</label>}));
jest.mock('./ui/input',()=>({Input:p=><input {...p}/>}));
jest.mock('./ui/textarea',()=>({Textarea:p=><textarea {...p}/>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,previousCommand,previousRaf;
const editor=()=>host.querySelector('[contenteditable]');
const button=label=>host.querySelector('button[aria-label="'+label+'"]');
const click=node=>act(()=>node.click());
function select(node,start,end=start){const r=document.createRange();r.setStart(node,start);r.setEnd(node,end);window.getSelection().removeAllRanges();window.getSelection().addRange(r);return r;}
const openEmoji=()=>act(()=>button('Inserir emoji').dispatchEvent(new MouseEvent('mousedown',{bubbles:true})));
beforeEach(async()=>{host=document.createElement('div');document.body.append(host);root=createRoot(host);previousRaf=window.requestAnimationFrame;window.requestAnimationFrame=fn=>{fn();return 1;};previousCommand=document.execCommand;document.execCommand=jest.fn(()=>false);ensureTimelineFonts.mockReset().mockResolvedValue();});
afterEach(()=>{act(()=>root.unmount());host.remove();window.getSelection().removeAllRanges();document.execCommand=previousCommand;window.requestAnimationFrame=previousRaf;});
test('emoji replaces only the saved selection, even after the palette takes focus',async()=>{
 const save=jest.fn(),html='<p><strong>Equipe</strong> <a href="https://example.com">link</a></p>';
 await act(async()=>root.render(<RichTextEditor content={html} onChange={save}/>));select(editor().querySelector('strong').firstChild,0,6);openEmoji();
 window.getSelection().removeAllRanges();click(button('Inserir emoji: Trabalho em equipe'));
 expect(editor().querySelector('strong').textContent).toBe('🤝');expect(editor().querySelector('a').getAttribute('href')).toBe('https://example.com');expect(save).toHaveBeenCalledTimes(1);expect(save.mock.calls[0][0]).not.toContain('<img');
});
test('emoji insertion handles multi-codepoint characters and search accepts accents',async()=>{
 await act(async()=>root.render(<RichTextEditor content="<p>Olá </p>" onChange={()=>{}}/>));const node=editor().querySelector('p').firstChild;select(node,4);openEmoji();click(button('Inserir emoji: Professora'));
 expect(editor().textContent).toBe('Olá 👩🏽‍🏫');expect(window.getSelection().isCollapsed).toBe(true);
});
test('without a caret in this editor emoji appends, never writes into another work surface',async()=>{
 const outside=document.createElement('p');outside.textContent='Intacto';document.body.append(outside);
 await act(async()=>root.render(<RichTextEditor content="<p>Curso</p>" onChange={()=>{}}/>));select(outside.firstChild,0,7);openEmoji();click(button('Inserir emoji: Ideia'));
 expect(outside.textContent).toBe('Intacto');expect(editor().textContent).toBe('Curso💡');outside.remove();
});
test('Chalk choices preserve the range while loading and call only the font command',async()=>{
 await act(async()=>root.render(<RichTextEditor content="<p><strong>ação</strong> restante</p>" onChange={()=>{}}/>));const text=editor().querySelector('strong').firstChild;select(text,0,4);
 act(()=>host.querySelector('[title="Fonte"]').dispatchEvent(new MouseEvent('mousedown',{bubbles:true})));
 window.getSelection().removeAllRanges();const choose=[...host.querySelectorAll('button')].find(b=>b.textContent==='Chalk — Cabin Sketch');
 await act(async()=>choose.click());expect(ensureTimelineFonts).toHaveBeenCalled();expect(document.execCommand).toHaveBeenCalledWith('fontName',false,'"Cabin Sketch", cursive');expect(window.getSelection().toString()).toBe('ação');expect(editor().querySelector('strong').textContent).toBe('ação');
 expect([...host.querySelectorAll('button')].some(b=>b.textContent==='Chalk — Fredericka the Great')).toBe(true);
});
test('font-load failure shows a notice and does not change the text or formatting',async()=>{
 const save=jest.fn();ensureTimelineFonts.mockRejectedValueOnce(Error('Offline'));
 await act(async()=>root.render(<RichTextEditor content="<p>Intacto</p>" onChange={save}/>));
 await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Chalk — Cabin Sketch').click());
 expect(save).not.toHaveBeenCalled();expect(editor().innerHTML).toBe('<p>Intacto</p>');expect(host.querySelector('[role=alert]').textContent).toContain('fonte Chalk');
});

test('content changed during asynchronous font loading is not overwritten',async()=>{
 let release;ensureTimelineFonts.mockImplementation(()=>new Promise(resolve=>{release=resolve;}));const save=jest.fn();
 await act(async()=>root.render(<RichTextEditor content="<p>Inicial</p>" onChange={save}/>));
 click([...host.querySelectorAll('button')].find(b=>b.textContent==='Chalk — Cabin Sketch'));
 await act(async()=>root.render(<RichTextEditor content="<p>Mais recente</p>" onChange={save}/>));
 await act(async()=>release());
 expect(editor().innerHTML).toBe('<p>Mais recente</p>');expect(document.execCommand).not.toHaveBeenCalledWith('fontName',expect.anything(),expect.anything());
 expect(host.querySelector('[role=alert]').textContent).toContain('texto mudou');
});

test('stale emoji range does not overwrite externally updated content',async()=>{
 const save=jest.fn();await act(async()=>root.render(<RichTextEditor content="<p>Inicial</p>" onChange={save}/>));openEmoji();
 await act(async()=>root.render(<RichTextEditor content="<p>Mais recente</p>" onChange={save}/>));click(button('Inserir emoji: Ideia'));
 expect(editor().innerHTML).toBe('<p>Mais recente</p>');expect(save).not.toHaveBeenCalled();expect(host.querySelector('[role=alert]').textContent).toContain('texto mudou');
});
