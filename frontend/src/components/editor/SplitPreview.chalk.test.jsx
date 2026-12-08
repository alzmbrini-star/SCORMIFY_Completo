import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import SplitPreview from './SplitPreview';
import {readyTimelineFonts} from '../../lib/timelineFonts';
jest.mock('../../lib/timelineFonts',()=>({...jest.requireActual('../../lib/timelineFonts'),readyTimelineFonts:jest.fn(()=>Promise.resolve())}));
jest.mock('../ui/button',()=>({Button:({children,size,variant,...p})=><button {...p}>{children}</button>}));
jest.mock('../ui/scroll-area',()=>({ScrollArea:({children})=><div>{children}</div>}));
jest.mock('./GuidedPathPreview',()=>()=>null);
jest.mock('../quiz/NativeQuizPreview',()=>()=>null);
jest.mock('../scenario/ScenarioPlayer',()=>()=>null);
jest.mock('../assessment/AssessmentBuilder',()=>({buildAssessmentHtml:jest.fn()}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,frame;
beforeEach(()=>{jest.useFakeTimers();frame=null;jest.spyOn(performance,'now').mockReturnValue(0);jest.spyOn(window,'requestAnimationFrame').mockImplementation(cb=>{frame=cb;return 1;});jest.spyOn(window,'cancelAnimationFrame').mockImplementation(()=>{frame=null;});readyTimelineFonts.mockResolvedValue();global.ResizeObserver=class{observe(){}disconnect(){}};host=document.createElement('div');document.body.append(host);root=createRoot(host);});
afterEach(()=>{act(()=>root.unmount());host.remove();jest.restoreAllMocks();jest.useRealTimers();delete global.ResizeObserver;});
test('each independently saved Chalk phrase loads its font and preserves HTML during motion',async()=>{
 const texts=['Fredericka the Great','Cabin Sketch'].map((font,i)=>({id:String(i),type:'html',htmlContent:`<p><span style="font-family:&quot;${font}&quot;;font-size:36px;color:#ffffff">Frase ${i+1} ação 🤝</span></p>`,startTime:0,endTime:10,timelineMotion:{version:1,entrance:'left',duration:1}}));
 const circle={id:'circle',type:'circle',points:[{x:20,y:40},{x:140,y:160}],fillColor:'#ffff00',color:'#ff0000',startTime:0,endTime:10,timelineMotion:{version:1,entrance:'zoom',duration:1}};
 const course={slides:[{id:'s',width:960,height:540,duration:10,elements:texts,annotations:[circle]}]},before=JSON.stringify(course);
 await act(async()=>root.render(<SplitPreview course={course} currentSlideIndex={0} projectId="qa" onSlideChange={()=>{}}/>));
 const frames=[...host.querySelectorAll('iframe')],documents=frames.map(f=>f.getAttribute('srcdoc'));
 expect(frames).toHaveLength(2);documents.forEach((html,i)=>{expect(html).toContain('data-scormify-editor-fonts');expect(html).toContain(texts[i].htmlContent);});
 expect(readyTimelineFonts).toHaveBeenCalled();expect(frames[1].parentElement.style.opacity).toBe('0');
 const g=host.querySelector('[data-testid="split-preview-annotation-circle"]');expect(g.querySelector('ellipse').getAttribute('fill')).toBe('#ffff00');expect(g.querySelector('ellipse').getAttribute('stroke')).toBe('#ff0000');
 act(()=>host.querySelector('[aria-label="Reproduzir"]').click());expect(frame).not.toBeNull();act(()=>frame(500));
 expect(Number(frames[1].parentElement.style.opacity)).toBeCloseTo(.75);expect(parseFloat(frames[1].parentElement.style.transform.split('(')[1])).toBeCloseTo(-15,0);
 frames.forEach((f,i)=>expect(f.getAttribute('srcdoc')).toBe(documents[i]));expect(JSON.stringify(course)).toBe(before);
});
test('legacy unfilled drawings remain transparent and protected activities do not acquire timeline motion',async()=>{
 const element={id:'q',type:'html',htmlContent:'<button>Questão</button>',timelineMotion:{version:1,entrance:'left',duration:1}};
 await act(async()=>root.render(<SplitPreview currentSlideIndex={0} onSlideChange={()=>{}} course={{slides:[{id:'s',duration:10,elements:[element],annotations:[{id:'r',type:'rectangle',points:[{x:1,y:2},{x:30,y:40}]}]}]}}/>));
 expect(host.querySelector('rect').getAttribute('fill')).toBe('none');expect(host.querySelector('iframe').parentElement.style.transform).toBe('');
});

test.each(['file','embed'])('lateral preview animates the live video wrapper without remounting %s',async(kind)=>{
 const e={id:'v',type:'video',...(kind==='file'?{src:'assets/test.mp4'}:{embedUrl:'https://iframe.mediadelivery.net/embed/1/2?token=original'}),startTime:0,endTime:6,timelineMotion:{version:1,entrance:'left',duration:1,intensity:2}},course={slides:[{id:'s',duration:6,elements:[e]}]},before=JSON.stringify(course);
 await act(async()=>root.render(<SplitPreview course={course} currentSlideIndex={0} onSlideChange={()=>{}} projectId="qa"/>));
 const media=host.querySelector(kind==='file'?'video':'iframe[title="Video"]'),src=media.getAttribute('src');
 const wrapper=media.parentElement.parentElement;expect(wrapper.style.opacity).toBe('0');
 act(()=>host.querySelector('[aria-label="Reproduzir"]').click());act(()=>frame(500));
 expect(wrapper.style.transform).toContain('-30px');expect(wrapper.style.opacity).toBe('0.75');
 expect(host.querySelector(kind==='file'?'video':'iframe[title="Video"]')).toBe(media);expect(media.getAttribute('src')).toBe(src);expect(JSON.stringify(course)).toBe(before);
});
