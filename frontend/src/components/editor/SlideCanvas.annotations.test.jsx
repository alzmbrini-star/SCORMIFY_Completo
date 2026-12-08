import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import SlideCanvas from './SlideCanvas';
import {moveShapePoints} from './useAnnotationMovement';
jest.mock('../assessment/AssessmentBuilder',()=>({buildAssessmentHtml:jest.fn()}));
const mockSave=jest.fn();
jest.mock('../../contexts/ProjectContext',()=>({useProject:()=>({addAnnotation:jest.fn(),deleteAnnotation:jest.fn(),updateAnnotation:mockSave})}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const source=()=>({id:'s',width:960,height:540,duration:6,elements:[],annotations:[{id:'a',type:'rectangle',points:[{x:200,y:200},{x:100,y:80}],color:'#abcdef',fillColor:'#123456',strokeWidth:4,includeInExport:true,startTime:1,endTime:5,timelineMotion:{version:1,entrance:'zoom',emphasis:'pulse',exit:'fade',duration:1}}]});
let host,root,slide,resolveSave;
const event=(type,x,y,id=7)=>{const e=new MouseEvent(type,{bubbles:true,cancelable:true,clientX:x,clientY:y,button:0});Object.defineProperties(e,{pointerId:{value:id},pointerType:{value:'mouse'}});return e;};
const node=()=>host.querySelector('[data-testid="annotation-shape-a"]');
const rect=()=>node().querySelector('rect[fill="#123456"]');
function render(extra={}){act(()=>root.render(<SlideCanvas slide={slide} onSelectElement={()=>{}} onUpdateElement={()=>{}} {...extra}/>));host.querySelector('[data-testid="slide-canvas"]').getBoundingClientRect=()=>({left:10,top:20,width:480,height:270});}
function start(x=80,y=80){const g=node();g.setPointerCapture=jest.fn();g.hasPointerCapture=()=>true;g.releasePointerCapture=jest.fn();act(()=>g.dispatchEvent(event('pointerdown',x,y)));return g;}
const move=(x,y,id=7)=>act(()=>window.dispatchEvent(event('pointermove',x,y,id)));
async function end(){await act(async()=>{window.dispatchEvent(event('pointerup',110,100));await Promise.resolve();});}
beforeEach(()=>{global.ResizeObserver=class{observe(){}disconnect(){}};host=document.createElement('div');document.body.append(host);root=createRoot(host);slide=source();mockSave.mockReset().mockImplementation(()=>new Promise(r=>{resolveSave=r;}));render();});
afterEach(async()=>{if(resolveSave)await act(async()=>{resolveSave();await Promise.resolve();});resolveSave=null;act(()=>root.unmount());host.remove();delete global.ResizeObserver;});
test('drag uses scaled logical coordinates and saves only points once after release, keeping effects and fill',async()=>{
 const before=JSON.stringify(slide),g=start();expect(g.setPointerCapture).toHaveBeenCalledWith(7);
 move(110,100);expect(rect().getAttribute('x')).toBe('160');expect(rect().getAttribute('y')).toBe('120');expect(mockSave).not.toHaveBeenCalled();
 await end();expect(mockSave).toHaveBeenCalledTimes(1);expect(mockSave).toHaveBeenCalledWith('s','a',{points:[{x:260,y:240},{x:160,y:120}]});expect(g.releasePointerCapture).toHaveBeenCalledWith(7);
 move(300,300);expect(rect().getAttribute('x')).toBe('160');await end();expect(mockSave).toHaveBeenCalledTimes(1);
 expect(rect().getAttribute('fill')).toBe('#123456');expect(JSON.stringify(slide)).toBe(before);
});
test('click without movement does not save; unrelated pointers cannot move or end the drag',async()=>{
 start();move(110,100,99);expect(rect().getAttribute('x')).toBe('100');await end();expect(mockSave).not.toHaveBeenCalled();
});
test.each(['pointercancel','blur','escape'])('cancel %s restores the old position without a save',async kind=>{
 start();move(110,100);act(()=>window.dispatchEvent(kind==='escape'?new KeyboardEvent('keydown',{key:'Escape',bubbles:true}):kind==='blur'?new Event('blur'):event('pointercancel',110,100)));
 expect(rect().getAttribute('x')).toBe('100');await end();expect(mockSave).not.toHaveBeenCalled();
});
test('failed persistence restores canonical points and warns without automatic retry',async()=>{
 mockSave.mockRejectedValueOnce(new Error('Offline'));start();move(110,100);await end();
 expect(rect().getAttribute('x')).toBe('100');expect(host.querySelector('[role="alert"]').textContent).toContain('Não foi possível salvar');expect(mockSave).toHaveBeenCalledTimes(1);
});
test('newer drag is queued behind the first save and uses the optimistic position',async()=>{
 start();move(110,100);await end();const first=resolveSave;
 start(110,100);move(120,110);await end();expect(mockSave).toHaveBeenCalledTimes(1);expect(rect().getAttribute('x')).toBe('180');
 await act(async()=>{first();await Promise.resolve();await Promise.resolve();});
 expect(mockSave).toHaveBeenCalledTimes(2);expect(mockSave.mock.calls[1]).toEqual(['s','a',{points:[{x:280,y:260},{x:180,y:140}]}]);
});
test.each(['circle','square'])('moves %s through the same points-only path without resizing',async type=>{
 slide.annotations[0]={...slide.annotations[0],type:type==='circle'?'circle':'rectangle',points:[{x:100,y:100},{x:180,y:180}]};render();start();move(110,100);await end();
 expect(mockSave).toHaveBeenCalledWith('s','a',{points:[{x:160,y:140},{x:240,y:220}]});
 expect(slide.annotations[0].points).toEqual([{x:100,y:100},{x:180,y:180}]);
});
test('an older failure while a second pointer is down rolls back when that click ends',async()=>{
 let reject;mockSave.mockImplementationOnce(()=>new Promise((_,r)=>{reject=r;}));start();move(110,100);await end();start(110,100);
 await act(async()=>{reject(new Error('Offline'));await Promise.resolve();await Promise.resolve();});
 await end();expect(rect().getAttribute('x')).toBe('100');expect(mockSave).toHaveBeenCalledTimes(1);
});
test('changing slides cancels an active drag instead of writing into either slide',async()=>{
 start();move(110,100);slide={...slide,id:'other'};render();await end();expect(mockSave).not.toHaveBeenCalled();expect(rect().getAttribute('x')).toBe('100');
});
test('drawing mode, playback and locked shapes do not offer movement',async()=>{
 for(const extra of [{annotationMode:'rectangle'},{timelineIsPlaying:true,timelineTime:2}]){render(extra);start();move(110,100);await end();expect(mockSave).not.toHaveBeenCalled();}
 slide.annotations[0].locked=true;render();start();move(110,100);await end();expect(mockSave).not.toHaveBeenCalled();
});
test('focused shape offers arrow movement with a 10px Shift step and never changes its dimensions',async()=>{
 start();await end();await act(async()=>{node().dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true,bubbles:true}));await Promise.resolve();});
 expect(mockSave).toHaveBeenCalledWith('s','a',{points:[{x:210,y:200},{x:110,y:80}]});
});
test('selection from Layers exposes the base pose while retaining saved playback effects',()=>{
 render({selectedAnnotationId:'a',timelineTime:2.4});expect(node().style.transform).toBe('');expect(node().querySelector('[stroke-dasharray="5,5"]')).not.toBeNull();
 render({selectedAnnotationId:null,timelineTime:2.4});expect(node().style.transform).toContain('scale(');expect(slide.annotations[0].timelineMotion.entrance).toBe('zoom');
});
test('translation preserves reversed points, metadata and oversized dimensions while respecting bounds',()=>{
 const points=[{x:200,y:200,pressure:.5},{x:100,y:80}];
 expect(moveShapePoints(points,-1000,-1000,960,540)).toEqual([{x:100,y:120,pressure:.5},{x:0,y:0}]);
 expect(moveShapePoints(points,1000,1000,960,540)).toEqual([{x:960,y:540,pressure:.5},{x:860,y:420}]);
 expect(moveShapePoints(points,NaN,0,960,540)).toBe(points);
 const big=[{x:0,y:0},{x:1200,y:800}];expect(moveShapePoints(big,-20,-20,960,540)).toEqual([{x:-20,y:-20},{x:1180,y:780}]);
});
