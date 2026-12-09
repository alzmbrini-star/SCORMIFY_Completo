import {lessonBlockSettings,blockFrame,captureLessonBlock} from './lessonBlockVideo';
import {drawTimelineLayer} from './clientVideoExport';
jest.mock('html2canvas',()=>jest.fn());
const element={type:'html',astryxDesign:true,htmlContent:'<div>scormify-lesson-block-motion-v1</div>',lessonBlockMotion:{version:1,direction:'left',duration:2,titleDuration:2,imageDuration:2,stagger:.6},startTime:1,endTime:8,x:100,y:50,width:400,height:300,style:{opacity:.8}};
test('data-only video timing retains settings, legacy defaults and protects activities',()=>{
 const before=JSON.stringify(element),s=lessonBlockSettings(element);
 expect(s.duration).toBe(2);expect(s.stagger).toBe(.6);
 expect(blockFrame(s,{delayIndex:2},1).opacity).toBe(0);
 expect(blockFrame(s,{delayIndex:2},3.2).opacity).toBe(1);
 expect(blockFrame(s,{delayIndex:2},1.4).x).toBeLessThan(0);
 expect(blockFrame(s,{delayIndex:2},0,true)).toEqual({opacity:1,x:-0,y:0});
 expect(lessonBlockSettings({...element,lessonBlockMotion:{version:1}}).duration).toBe(.85);
 expect(lessonBlockSettings({...element,assessmentConfig:{questions:[1]}})).toBeNull();
 expect(lessonBlockSettings({...element,htmlContent:'<button>scormify-lesson-block-motion-v1</button>'})).toBeNull();
 expect(JSON.stringify(element)).toBe(before);
});
test('capture isolates a block and counts only visible reading nodes without changing saved HTML',()=>{
 const root=document.createElement('div');root.innerHTML='<div class="ax-agent"><main data-astryx-lesson><div class="ax-grid"><section><h2>Title</h2><div class="ax-copy"><p>Body</p></div></section><div class="astryx-card"><img alt="Original"></div></div></main></div>';
 const rect={left:0,top:0,width:100,height:20,bottom:20};root.getBoundingClientRect=()=>rect;
 root.querySelectorAll('h2,p,.astryx-card').forEach(n=>{n.getBoundingClientRect=()=>rect;});
 const record=captureLessonBlock(root,1);expect(record.count).toBe(3);expect(record.delayIndex).toBe(1);
 expect(root.style.visibility).not.toBe('hidden');expect(root.querySelector('p').style.visibility).toBe('visible');expect(root.querySelector('h2').style.visibility).toBe('hidden');
});
test('canvas block layers preserve clip, outer opacity/rotation and supplied timing',()=>{
 const before=JSON.stringify(element),ctx={save:jest.fn(),restore:jest.fn(),translate:jest.fn(),rotate:jest.fn(),scale:jest.fn(),drawImage:jest.fn()};
 const layer={element,bitmap:{},frame:{x:0,y:0,scale:1},settings:lessonBlockSettings(element),blockRecord:{delayIndex:2,rect:{x:20,y:60,width:100,height:30}}};
 drawTimelineLayer(ctx,layer,.5,10);expect(ctx.drawImage).not.toHaveBeenCalled();
 drawTimelineLayer(ctx,layer,2,10);expect(ctx.drawImage).not.toHaveBeenCalled();
 drawTimelineLayer(ctx,layer,4.2,10);expect(ctx.globalAlpha).toBe(.8);expect(ctx.drawImage).toHaveBeenCalledWith(layer.bitmap,-180,-90,100,30);
 ctx.drawImage.mockClear();drawTimelineLayer(ctx,layer,8,10);expect(ctx.drawImage).not.toHaveBeenCalled();expect(JSON.stringify(element)).toBe(before);
});

test('editable HTML and native lines reuse timing without admitting protected widgets',()=>{
 const native={type:'text',content:'One\nTwo',lessonBlockMotion:{version:1,mode:'native-lines',direction:'right',duration:1.5,stagger:.4}};
 const html={...element,astryxDesign:false,lessonBlockMotion:{...element.lessonBlockMotion,mode:'editable-html'}};
 expect(lessonBlockSettings(native)).toMatchObject({direction:'right',duration:1.5,stagger:.4});
 expect(lessonBlockSettings(html)).toMatchObject({direction:'left',duration:2,stagger:.6});
 expect(lessonBlockSettings({...html,quizConfig:{questions:[1]}})).toBeNull();
 expect(lessonBlockSettings({...html,htmlContent:'<form>scormify-lesson-block-motion-v1</form>'})).toBeNull();
});

test('editable layout capture keeps images static and skips author-transformed blocks',()=>{
 const root=document.createElement('div');root.innerHTML='<h2 data-scormify-editable-block="1">Title</h2><p data-scormify-editable-block="1" style="transform:rotate(4deg)">Custom motion</p><p data-scormify-editable-block="1">Body</p><img alt="Original">';
 const rect={left:0,top:0,width:100,height:20,bottom:20};root.getBoundingClientRect=()=>rect;
 root.querySelectorAll('*').forEach(n=>{n.getBoundingClientRect=()=>rect;});
 const record=captureLessonBlock(root,'base','editable-html');expect(record.count).toBe(2);
 expect(root.querySelector('img').style.visibility).toBe('');
 expect(root.querySelector('p').style.visibility).toBe('');
 expect(root.querySelector('h2').style.visibility).toBe('hidden');
});
