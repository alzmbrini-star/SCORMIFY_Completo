import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Controls,{backgroundDraft,backgroundCss} from './SlideBackgroundControls';
jest.mock('../ui/button',()=>({Button:({children,variant,size,...p})=><button {...p}>{children}</button>}));
global.IS_REACT_ACT_ENVIRONMENT=true;
let div,root,apply,slide;
beforeEach(()=>{div=document.createElement('div');document.body.append(div);root=createRoot(div);apply=jest.fn().mockResolvedValue({});slide={id:'s',background:'#ffffff'};});
afterEach(()=>{act(()=>root.unmount());div.remove();});
const render=()=>act(async()=>root.render(<Controls slide={slide} count={13} onApply={apply}/>));
const button=text=>[...div.querySelectorAll('button')].find(b=>b.textContent===text);
test('draft has no writes, selected and confirmed all have distinct scopes',async()=>{
 await render();expect(apply).not.toHaveBeenCalled();
 const select=div.querySelector('select');await act(async()=>{select.value='linear';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(div.querySelectorAll('input[type=color]').length).toBe(2);expect(apply).not.toHaveBeenCalled();
 await act(async()=>button('Aplicar somente neste slide').click());expect(apply).toHaveBeenLastCalledWith(expect.objectContaining({mode:'linear',scope:'selected',confirmAll:false}));
 await act(async()=>button('Aplicar em todos os slides').click());expect(apply).toHaveBeenCalledTimes(1);
 await act(async()=>button('Confirmar em todos').click());expect(apply).toHaveBeenLastCalledWith(expect.objectContaining({scope:'all',confirmAll:true}));
});
test('switching slides resets the preview and bulk confirmation without applying',async()=>{
 await render();await act(async()=>button('Aplicar em todos os slides').click());
 slide={id:'second',background:'linear-gradient(90deg, #112233 0%, #aabbcc 100%)'};await render();
 expect(button('Confirmar em todos')).toBeUndefined();expect(apply).not.toHaveBeenCalled();
 expect(div.querySelector('select').value).toBe('linear');
 expect(backgroundCss(backgroundDraft(slide.background))).toBe(slide.background);
});
test('gradient controls constrain intrinsic fieldset and input widths in the properties panel',async()=>{
 slide.background='linear-gradient(135deg, #ffffff 0%, #112233 100%)';await render();
 expect(div.querySelector('fieldset').className).toContain('min-w-0');
 for(const input of div.querySelectorAll('input,select'))expect(input.className).toContain('min-w-0');
 for(const btn of div.querySelectorAll('button'))expect(btn.className).toContain('whitespace-normal');
 expect(apply).not.toHaveBeenCalled();
});
