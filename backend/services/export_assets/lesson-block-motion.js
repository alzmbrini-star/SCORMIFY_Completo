(function () {
  'use strict';
  var initialClock = null;
  window.addEventListener('message',function(event){
    var m=event.data;
    if(event.source===window.parent&&m&&m.type==='scormify-lesson-motion-clock'&&Number.isFinite(m.time)&&m.time>=0&&m.time<=86400&&typeof m.playing==='boolean')initialClock=m;
  });
  function mount() {
    var main = document.querySelector('.ax-agent main[data-astryx-lesson]');
    if (!main || main.dataset.lessonBlockMotion) return;
    main.dataset.lessonBlockMotion = '1';
    var blocks = Array.from(main.querySelectorAll('.ax-grid>section>h1,.ax-grid>section>h2,.ax-copy>h1,.ax-copy>h2,.ax-copy>h3,.ax-copy>h4,.ax-copy>p:not(.scormify-split-paragraph),.scormify-lesson-chunk,.ax-copy>ul>li,.ax-copy>ol>li'));
    var picture = main.querySelector('.ax-grid>.astryx-card');
    var direction='up', config={};
    try {config=JSON.parse(document.getElementById('scormify-lesson-block-motion-config-v1').textContent);direction=config.direction;} catch (_) {}
    function seconds(value,fallback,min,max){return typeof value==='number'&&Number.isFinite(value)&&value>=min&&value<=max?value*1000:fallback;}
    var duration=seconds(config.duration,850,.2,3), titleDuration=seconds(config.titleDuration,900,.2,3), imageDuration=seconds(config.imageDuration,1000,.2,3), stagger=seconds(config.stagger,220,0,1.5);
    var vector=({up:[0,1],down:[0,-1],left:[-1,0],right:[1,0],fade:[0,0]})[direction]||[0,1];
    var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion:reduce)').matches;
    var animations = [], observer, external = Boolean(initialClock), clock = initialClock?initialClock.time:0;
    function add(el, duration, delay, dy, scrollStart) {
      if (!el || reduced || !el.animate) return;
      var animation = el.animate([{opacity:0,transform:'translate('+vector[0]*dy+'px,'+vector[1]*dy+'px)'},{opacity:1,transform:'translate(0px,0px)'}],
        {duration:duration,delay:delay,easing:'cubic-bezier(.22,.7,.22,1)',fill:'backwards'});
      var record = {animation:animation, scrollStart:scrollStart || 0};
      animations.push(record);
      if (external) { animation.pause(); animation.currentTime = Math.max(0,(clock-record.scrollStart)*1000); }
    }
    function reset() {
      animations.forEach(function(r){r.animation.cancel();}); animations=[];
      if (observer) observer.disconnect();
      blocks.forEach(function(el){el.style.opacity='';});
      if (reduced) return;
      var reading=main.querySelector('.ax-reading'), shown=0;
      observer=typeof IntersectionObserver==='undefined'?null:new IntersectionObserver(function(entries){
        entries.forEach(function(entry){
          if(!entry.isIntersecting)return;
          entry.target.style.opacity='';add(entry.target,duration,0,20,external?clock:0);observer.unobserve(entry.target);
        });
      },{root:reading,threshold:.12});
      blocks.forEach(function(el,i){
        var rect=el.getBoundingClientRect(), area=reading&&reading.getBoundingClientRect();
        if(observer&&area&&reading.contains(el)&&(rect.top>=area.bottom||rect.bottom<=area.top)){
          el.style.opacity='0';observer.observe(el);
        }else{
          add(el,i===0?titleDuration:duration,shown*stagger,i===0?14:20,0);shown++;
        }
      });
      add(picture,imageDuration,400,14,0);
    }
    window.addEventListener('message',function(event){
      var msg=event.data;
      if(event.source!==window.parent||!msg||msg.type!=='scormify-lesson-motion-clock'||
          !Number.isFinite(msg.time)||msg.time<0||msg.time>86400||typeof msg.playing!=='boolean')return;
      var restart=external && msg.time<clock-.05;
      external=true;clock=msg.time;
      if(restart)reset();
      animations.forEach(function(r){r.animation.pause();r.animation.currentTime=Math.max(0,(clock-r.scrollStart)*1000);});
    });
    // Export players rebuild each slide's document. The sequence plays locally,
    // without timers in the server, API requests or a provider dependency.
    reset();
  }
  function ready(){requestAnimationFrame(function(){requestAnimationFrame(mount);});}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
})();
