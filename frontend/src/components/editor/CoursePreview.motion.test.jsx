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
jest.mock('../../lib/timelineFonts',()=>({ensureTimelineFonts:()=>Promise.resolve()}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('actual course preview animates formatted HTML without changing its contents',async()=>{
 jest.useFakeTimers();
 global.ResizeObserver=class{observe(){}disconnect(){}};
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 const htmlContent='<p style="font-size:24px;color:#123456"><strong>Texto grande</strong> <a href="https://example.com">link</a></p>';
 const course={slides:[{id:'s',width:960,height:540,duration:10,elements:[{id:'rte',type:'html',x:10,y:10,width:700,height:200,htmlContent,timelineMotion:{version:1,entrance:'left',duration:1}}]}]};
 const before=JSON.stringify(course);
 try{
  await act(async()=>root.render(<CoursePreview course={course} projectId="local-test" onClose={()=>{}}/>));
  const frame=host.querySelector('iframe[title="HTML Content"]');
  expect(frame).not.toBeNull();const wrapper=frame.parentElement;
  expect(wrapper.style.opacity).toBe('0');
  const documentBefore=frame.getAttribute('srcdoc');expect(documentBefore).toContain(htmlContent);
  act(()=>host.querySelector('[aria-label="Reproduzir"]').click());
  act(()=>jest.advanceTimersByTime(500));
  expect(Number(wrapper.style.opacity)).toBeCloseTo(.75);
  expect(wrapper.style.transform).toContain('-15px');
  expect(frame.getAttribute('srcdoc')).toBe(documentBefore);
  expect(JSON.stringify(course)).toBe(before);
 }finally{act(()=>root.unmount());host.remove();jest.useRealTimers();delete global.ResizeObserver;}
});
