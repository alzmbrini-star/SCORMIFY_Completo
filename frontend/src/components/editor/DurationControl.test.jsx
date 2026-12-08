import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import DurationControl from './DurationControl';
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,save;
const slider=()=>host.querySelector('input[type=range]'),input=()=>host.querySelector('input[type=text]');
const fire=(node,type)=>act(()=>node.dispatchEvent(new Event(type==='blur'?'focusout':type,{bubbles:true})));
const range=n=>act(()=>{slider().value=String(n);slider().dispatchEvent(new Event('input',{bubbles:true}));});
const type=text=>act(()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input(),text);input().dispatchEvent(new Event('input',{bubbles:true}));});
const key=(node,value,type='keydown')=>act(()=>node.dispatchEvent(new KeyboardEvent(type,{key:value,bubbles:true,cancelable:true})));
beforeEach(()=>{host=document.createElement('div');document.body.append(host);root=createRoot(host);save=jest.fn();act(()=>root.render(<DurationControl value={.6} onChange={save}/>));});
afterEach(()=>{act(()=>root.unmount());host.remove();});
test('drag previews locally and commits once on release, not on every input or blur',()=>{
 expect(save).not.toHaveBeenCalled();fire(slider(),'pointerdown');range(.9);range(1.4);range(2.9);
 expect(input().value).toBe('2.9');expect(save).not.toHaveBeenCalled();fire(slider(),'pointerup');expect(save).toHaveBeenCalledTimes(1);expect(save).toHaveBeenCalledWith(2.9);
 fire(slider(),'blur');expect(save).toHaveBeenCalledTimes(1);
});
test('comma entry and Enter retain exact value and blur does not duplicate the change',()=>{
 act(()=>input().focus());type('2,9');expect(save).not.toHaveBeenCalled();key(input(),'Enter');expect(save).toHaveBeenCalledWith(2.9);fire(input(),'blur');expect(save).toHaveBeenCalledTimes(1);
});
test.each(['','-','NaN','0','3.1'])('rejects invalid entry %s without emitting NaN or altering the saved duration',text=>{
 type(text);fire(input(),'blur');expect(save).not.toHaveBeenCalled();expect(host.querySelector('[role=alert]')).not.toBeNull();key(input(),'Escape');expect(input().value).toBe('0.6');
});
test('keyboard slider steps commit on keyup, cancellation restores the original value',()=>{
 key(slider(),'ArrowRight');range(.7);expect(save).not.toHaveBeenCalled();key(slider(),'ArrowRight','keyup');expect(save).toHaveBeenCalledWith(.7);
 fire(slider(),'pointerdown');range(2);fire(slider(),'pointercancel');fire(slider(),'pointerup');expect(input().value).toBe('0.6');expect(save).toHaveBeenCalledTimes(1);
});
test('old out-of-range values are kept and are never silently rounded or clamped on mount',()=>{
 act(()=>root.render(<DurationControl value={4.25} onChange={save}/>));expect(input().value).toBe('4.25');expect(slider().max).toBe('4.25');expect(save).not.toHaveBeenCalled();
});
test('a new resource discards an unfinished draft rather than applying it to another element',()=>{
 type('2,8');act(()=>root.render(<DurationControl key="another" value={1.3} onChange={save}/>));expect(input().value).toBe('1.3');expect(save).not.toHaveBeenCalled();
});
test('moving from numeric input to slider keeps the drag draft while earlier props update',()=>{
 act(()=>input().focus());type('1,2');fire(slider(),'pointerdown');fire(input(),'blur');range(2.4);
 act(()=>root.render(<DurationControl value={1.2} onChange={save}/>));expect(input().value).toBe('2.4');fire(slider(),'pointerup');expect(save.mock.calls.map(c=>c[0])).toEqual([1.2,2.4]);
});
