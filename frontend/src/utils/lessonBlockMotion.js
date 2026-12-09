export function syncLessonBlockMotion(root,time,playing) {
  if(!Number.isFinite(time)||time<0)return;
  for(const frame of root?.querySelectorAll('iframe[data-lesson-block-motion="1"]')||[])
    frame.contentWindow?.postMessage({type:'scormify-lesson-motion-clock',time,playing:Boolean(playing)},'*');
}
