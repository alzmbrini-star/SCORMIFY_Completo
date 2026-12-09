// Only owned lesson frames receive the clock. No access to frame DOM or LMS state.
(function(){
 'use strict';
 function mount(){
  document.querySelectorAll('iframe[data-lesson-block-clock]').forEach(function(frame){
   var elapsed=0,last=null,active=false,raf=0,loaded=frame.dataset.lessonClockLoaded==='1';
   function send(playing){if(loaded&&frame.contentWindow)frame.contentWindow.postMessage({type:'scormify-lesson-motion-clock',time:elapsed,playing:playing},'*');}
   function tick(now){raf=0;if(!active||document.hidden||!loaded)return;if(last!==null)elapsed+=Math.max(0,now-last)/1000;last=now;send(true);raf=requestAnimationFrame(tick);}
   function update(){last=null;cancelAnimationFrame(raf);raf=0;send(false);if(active&&!document.hidden&&loaded)raf=requestAnimationFrame(tick);}
   frame.addEventListener('load',function(){loaded=true;elapsed=0;update();});
   if(typeof IntersectionObserver==='function')new IntersectionObserver(function(entries){active=entries.some(function(e){return e.isIntersecting;});update();},{threshold:.1}).observe(frame);
   else {active=true;update();}
   document.addEventListener('visibilitychange',update);
  });
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();
})();
