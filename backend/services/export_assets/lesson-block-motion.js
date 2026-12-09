(function () {
  'use strict';
  var initialClock = null;
  var motionReady = false;
  function reportReady(){if(motionReady)window.parent.postMessage({type:'scormify-lesson-motion-ready'},'*');}
  window.addEventListener('message',function(event){
    var m=event.data;
    if(event.source===window.parent&&m&&m.type==='scormify-lesson-motion-probe')reportReady();
    if(event.source===window.parent&&m&&m.type==='scormify-lesson-motion-clock'&&Number.isFinite(m.time)&&m.time>=0&&m.time<=86400&&typeof m.playing==='boolean')initialClock=m;
  });
  function mount() {
    var config={};
    try {config=JSON.parse(document.getElementById('scormify-lesson-block-motion-config-v1').textContent);} catch (_) {}
    if(config.mode==='editable-html'){mountEditable(config);return;}
    var main = document.querySelector('.ax-agent main[data-astryx-lesson]');
    if (!main || main.dataset.lessonBlockMotion) return;
    main.dataset.lessonBlockMotion = '1';
    var blocks = Array.from(main.querySelectorAll('.ax-grid>section>h1,.ax-grid>section>h2,.ax-copy>h1,.ax-copy>h2,.ax-copy>h3,.ax-copy>h4,.ax-copy>p:not(.scormify-split-paragraph),.scormify-lesson-chunk,.ax-copy>ul>li,.ax-copy>ol>li'));
    var picture = main.querySelector('.ax-grid>.astryx-card');
    var direction=config.direction||'up';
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
  function mountEditable(config){
    if(document.documentElement.dataset.editableBlockMotion)return;
    document.documentElement.dataset.editableBlockMotion='1';
    if(window.matchMedia&&window.matchMedia('(prefers-reduced-motion:reduce)').matches)return;
    var duration=typeof config.duration==='number'&&config.duration>=.2&&config.duration<=3?config.duration:.85;
    var stagger=typeof config.stagger==='number'&&config.stagger>=0&&config.stagger<=1.5?config.stagger:.22;
    var vector=({up:[0,1],down:[0,-1],left:[-1,0],right:[1,0],fade:[0,0]})[config.direction]||[0,1];
    var records=[],clock=initialClock?initialClock.time:0,external=Boolean(initialClock),observer;
    function reset(){
      if(observer)observer.disconnect();records.forEach(function(r){r.animation.cancel();});records=[];
      Array.from(document.querySelectorAll('[data-scormify-editable-block="1"]')).forEach(function(node){
        var css=getComputedStyle(node),opacity=parseFloat(css.opacity);
        // Never replace an authored CSS transform, animation, or hidden state.
        if(css.transform!=='none'||css.animationName!=='none'||css.visibility==='hidden'||css.display==='none'||opacity===0||!node.animate)return;
        var animation=node.animate([{opacity:0,transform:'translate('+vector[0]*20+'px,'+vector[1]*20+'px)'},{opacity:Number.isFinite(opacity)?opacity:1,transform:'translate(0px,0px)'}],{duration:duration*1000,easing:'cubic-bezier(.22,.7,.22,1)',fill:'backwards'});
        animation.pause();animation.currentTime=0;records.push({node:node,animation:animation,started:false,start:0});
      });
      function reveal(entries){var order=0;entries.forEach(function(entry){if(!entry.isIntersecting)return;var r=records.find(function(r){return r.node===entry.target;});if(!r||r.started)return;r.started=true;r.start=external?clock:0;r.animation.effect.updateTiming({delay:order++*stagger*1000});if(external){r.animation.currentTime=0;}else r.animation.play();if(observer)observer.unobserve(r.node);});}
      if(typeof IntersectionObserver!=='undefined'){observer=new IntersectionObserver(reveal,{threshold:.1});records.forEach(function(r){observer.observe(r.node);});}
      else reveal(records.map(function(r){return {target:r.node,isIntersecting:true};}));
    }
    window.addEventListener('message',function(event){var m=event.data;if(event.source!==window.parent||!m||m.type!=='scormify-lesson-motion-clock'||!Number.isFinite(m.time)||m.time<0||m.time>86400||typeof m.playing!=='boolean')return;var restart=external&&m.time<clock-.05;external=true;clock=m.time;if(restart)reset();records.forEach(function(r){if(r.started){r.animation.pause();r.animation.currentTime=Math.max(0,(clock-r.start)*1000);}});});
    reset();
  }
  function ready(){requestAnimationFrame(function(){requestAnimationFrame(function(){
    mount();
    var assets=Array.from(document.images).map(function(img){
      img.loading='eager';
      if(img.complete)return img.decode?img.decode().catch(function(){}):Promise.resolve();
      return new Promise(function(resolve){img.addEventListener('load',resolve,{once:true});img.addEventListener('error',resolve,{once:true});}).then(function(){return img.decode?img.decode().catch(function(){}):undefined;});
    });
    if(document.fonts)assets.push(document.fonts.ready);
    Promise.race([Promise.all(assets),new Promise(function(resolve){setTimeout(resolve,6000);})]).then(function(){
      requestAnimationFrame(function(){requestAnimationFrame(function(){motionReady=true;reportReady();});});
    });
  });});}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
})();
