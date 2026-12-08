import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import CoursePreview from './CoursePreview';
jest.mock('../ui/button',()=>({Button:({children,...props})=><button {...props}>{children}</button>}));
jest.mock('../ui/scroll-area',()=>({ScrollArea:({children})=><div>{children}</div>}));
jest.mock('../ui/slider',()=>({Slider:()=>null}));
jest.mock('./GuidedPathPreview',()=>()=>null);
jest.mock('../quiz/QuizPlayer',()=>()=>null);
jest.mock('../scenario/ScenarioPlayer',()=>()=>null);
jest.mock('../assessment/AssessmentBuilder',()=>({buildAssessmentHtml:jest.fn()}));
jest.mock('../../lib/timelineFonts',()=>({...jest.requireActual('../../lib/timelineFonts'),ensureTimelineFonts:()=>Promise.resolve(),readyTimelineFonts:()=>Promise.resolve()}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('drawing shapes keep fill, stroke and center while animating in the actual preview',async()=>{
 jest.useFakeTimers();global.ResizeObserver=class{observe(){}disconnect(){}};
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 const shape={id:'draw',type:'rectangle',points:[{x:100,y:80},{x:300,y:200}],color:'#abcdef',strokeWidth:4,fillColor:'#123456',startTime:0,endTime:6,timelineMotion:{version:1,entrance:'zoom',duration:1}};
 const course={slides:[{id:'s',width:960,height:540,duration:6,elements:[],annotations:[shape]}]},before=JSON.stringify(course);
 try{
  await act(async()=>root.render(<CoursePreview course={course} projectId="local-test" onClose={()=>{}}/>));
  const g=host.querySelector('[data-testid="preview-annotation-draw"]'),rect=g.querySelector('rect');
  expect(rect.getAttribute('fill')).toBe('#123456');expect(rect.getAttribute('stroke')).toBe('#abcdef');
  expect(g.style.transformOrigin).toBe('200px 140px');expect(g.style.opacity).toBe('0');
  act(()=>host.querySelector('[aria-label="Reproduzir"]').click());act(()=>jest.advanceTimersByTime(500));
  expect(Number(g.style.opacity)).toBeCloseTo(.75);expect(g.style.transform).toContain('scale(0.9375)');
  expect(JSON.stringify(course)).toBe(before);
 }finally{act(()=>root.unmount());host.remove();jest.useRealTimers();delete global.ResizeObserver;}
});
test.each(['plain','old-chalk','new-chalk'])('actual course preview animates formatted HTML %s without changing its contents',async(kind)=>{
 jest.useFakeTimers();
 global.ResizeObserver=class{observe(){}disconnect(){}};
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
  const htmlContent=(kind==='old-chalk'?'<link data-scormify-editor-fonts rel="stylesheet" href="/api/editor-fonts.css?v=chalk-v1">':'')+'<p style="font-size:24px;color:#123456;'+(kind!=='plain'?'font-family:Fredericka the Great':'')+'"><strong>Texto grande</strong> <a href="https://example.com">link</a></p>';
 const course={slides:[{id:'s',width:960,height:540,duration:10,elements:[{id:'rte',type:'html',x:10,y:10,width:700,height:200,htmlContent,timelineMotion:{version:1,entrance:'left',duration:1}}]}]};
 const before=JSON.stringify(course);
 try{
  await act(async()=>root.render(<CoursePreview course={course} projectId="local-test" onClose={()=>{}}/>));
  const frame=host.querySelector('iframe[title="HTML Content"]');
  expect(frame).not.toBeNull();const wrapper=frame.parentElement;
  expect(wrapper.style.opacity).toBe('0');
  const documentBefore=frame.getAttribute('srcdoc');expect(documentBefore).toContain(htmlContent.slice(htmlContent.indexOf('<p')));
  if(kind!=='plain')expect(documentBefore).toContain('data-scormify-editor-fonts');
  act(()=>host.querySelector('[aria-label="Reproduzir"]').click());
  act(()=>jest.advanceTimersByTime(500));
  expect(Number(wrapper.style.opacity)).toBeCloseTo(.75);
  expect(wrapper.style.transform).toContain('-15px');
  expect(frame.getAttribute('srcdoc')).toBe(documentBefore);
  expect(JSON.stringify(course)).toBe(before);
 }finally{act(()=>root.unmount());host.remove();jest.useRealTimers();delete global.ResizeObserver;}
});
