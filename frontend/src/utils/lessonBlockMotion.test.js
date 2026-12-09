import {syncLessonBlockMotion} from './lessonBlockMotion';
test('clock only reaches opted-in lesson frames and never interactive frames',()=>{
 const root=document.createElement('div');document.body.appendChild(root);
 root.innerHTML='<iframe data-lesson-block-motion="1"></iframe><iframe title="Assessment"></iframe>';
 const frames=root.querySelectorAll('iframe');
 const lesson=jest.spyOn(frames[0].contentWindow,'postMessage').mockImplementation(()=>{});
 const assessment=jest.spyOn(frames[1].contentWindow,'postMessage').mockImplementation(()=>{});
 syncLessonBlockMotion(root,.8,true);
 expect(lesson).toHaveBeenCalledWith({type:'scormify-lesson-motion-clock',time:.8,playing:true},'*');
 syncLessonBlockMotion(root,0,false);
 expect(lesson).toHaveBeenLastCalledWith({type:'scormify-lesson-motion-clock',time:0,playing:false},'*');
 syncLessonBlockMotion(root,NaN,true);expect(lesson).toHaveBeenCalledTimes(2);expect(assessment).not.toHaveBeenCalled();
 root.remove();
});
