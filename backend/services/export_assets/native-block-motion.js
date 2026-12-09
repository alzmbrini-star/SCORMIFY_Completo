(function(root,factory){var api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.ScormifyNativeBlocks=api;})(typeof window!=='undefined'?window:this,function(){
 'use strict';
 function enabled(e){return !!e&&e.type==='text'&&e.lessonBlockMotion&&e.lessonBlockMotion.mode==='native-lines';}
 function progress(age,duration){var x=Math.max(0,Math.min(1,age/duration)),lo=0,hi=1,t=x;function cubic(t,a,b){return 3*(1-t)*(1-t)*t*a+3*(1-t)*t*t*b+t*t*t;}for(var i=0;i<22;i++){t=(lo+hi)/2;if(cubic(t,.22,.22)<x)lo=t;else hi=t;}return x===0?0:x===1?1:cubic(t,.7,1);}
 function style(e,index,time,reduced){var m=e.lessonBlockMotion||{},p=reduced?1:progress(time-Math.max(0,Number(e.startTime)||0)-index*(m.stagger==null?.22:m.stagger),m.duration||.85),v=({up:[0,1],down:[0,-1],left:[-1,0],right:[1,0],fade:[0,0]})[m.direction]||[0,1];return {opacity:p,transform:'translate('+v[0]*20*(1-p)+'px,'+v[1]*20*(1-p)+'px)'};}
 function escape(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
 function markup(e){if(!enabled(e))return escape(e.content||'');var m=Object.assign({},e.lessonBlockMotion,{startTime:e.startTime||0});return '<span style="display:block;white-space:pre-wrap" data-native-block-motion="'+escape(JSON.stringify(m))+'">'+String(e.content||'').replace(/\r\n?/g,'\n').split('\n').map(function(line){return '<span data-native-block-line style="display:block">'+(line?escape(line):'<br>')+'</span>';}).join('')+'</span>';}
 function install(){
  if(typeof document==='undefined'||document.documentElement.dataset.nativeBlockRuntime)return;
  document.documentElement.dataset.nativeBlockRuntime='1';
  var records=new Map(),pending=false;
  function update(r){r.animations.forEach(function(a){if(r.active&&!document.hidden)a.play();else a.pause();});}
  function scan(){
   pending=false;
   records.forEach(function(r,node){if(!node.isConnected){r.observer&&r.observer.disconnect();r.animations.forEach(function(a){a.cancel();});records.delete(node);}});
   document.querySelectorAll('[data-native-block-motion]').forEach(function(node){
    if(records.has(node))return;var m;try{m=JSON.parse(node.getAttribute('data-native-block-motion'));}catch(_){return;}
    var r={active:false,animations:[],observer:null};records.set(node,r);
    if(window.matchMedia&&window.matchMedia('(prefers-reduced-motion:reduce)').matches)return;
    node.querySelectorAll('[data-native-block-line]').forEach(function(line,i){
     if(!line.animate)return;var initial=style({lessonBlockMotion:m,startTime:0},i,0,false);
     var a=line.animate([{opacity:0,transform:initial.transform},{opacity:1,transform:'translate(0px,0px)'}],{duration:(m.duration||.85)*1000,delay:(Math.max(0,Number(m.startTime)||0)+i*(m.stagger==null?.22:m.stagger))*1000,easing:'cubic-bezier(.22,.7,.22,1)',fill:'backwards'});
     a.pause();a.currentTime=0;r.animations.push(a);
    });
    if(typeof IntersectionObserver!=='undefined'){r.observer=new IntersectionObserver(function(entries){r.active=entries.some(function(e){return e.isIntersecting;});update(r);},{threshold:.1});r.observer.observe(node);}else{r.active=true;update(r);}
   });
  }
  function schedule(){if(!pending){pending=true;requestAnimationFrame(scan);}}
  document.addEventListener('visibilitychange',function(){records.forEach(update);});
  function ready(){scan();new MutationObserver(schedule).observe(document.body,{childList:true,subtree:true});}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
 }
 return {enabled:enabled,style:style,markup:markup,install:install};
});
