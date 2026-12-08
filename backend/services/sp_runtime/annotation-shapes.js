// Section-local shape clock. Replay affects drawings only, never quiz/SCORM state.
(function(root){
  'use strict';
  var clocks=new WeakMap();
  function start(section){
    var svg=section.querySelector('[data-sp-shapes]'),motion=root.ScormifyTimelineMotion;
    if(!svg||!motion)return;
    var previous=clocks.get(svg);if(previous)cancelAnimationFrame(previous);
    var duration=Number(svg.dataset.duration)||10;
    var layers=Array.from(svg.querySelectorAll('[data-sp-annotation]')).map(function(node){
      try{return {node:node,item:JSON.parse(node.dataset.spAnnotation)};}catch(e){return null;}
    }).filter(Boolean);
    var began=performance.now();
    function draw(now){
      var time=Math.max(0,(now-began)/1000),reduced=!!(root.matchMedia&&root.matchMedia('(prefers-reduced-motion: reduce)').matches);
      layers.forEach(function(layer){
        var item=layer.item,budget=motion.timing(item,duration),visible=time>=budget.start&&time<budget.end;
        var style=motion.style(item,time,duration,reduced);
        layer.node.style.opacity=visible?style.opacity:0;
        layer.node.style.transform=style.transform;
        layer.node.style.transformOrigin=style.transformOrigin;
        layer.node.style.transformBox=style.transformBox;
      });
      if(time<duration)clocks.set(svg,requestAnimationFrame(draw));else clocks.delete(svg);
    }
    draw(began);
    var replay=section.querySelector('.sp-replay-shapes');
    if(replay&&!replay.dataset.bound){replay.dataset.bound='true';replay.addEventListener('click',function(){start(section);});}
  }
  root.ScormifySinglePageShapes={start:start};
})(window);
