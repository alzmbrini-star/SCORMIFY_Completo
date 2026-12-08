(function(root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.ScormifyTimelineMotion = api;
})(typeof window !== 'undefined' ? window : this, function() {
    'use strict';
    var entrances = [['fade','Aparecer'],['left','Deslizar da esquerda'],['right','Deslizar da direita'],['up','Subir'],['down','Descer'],['zoom','Zoom suave'],['rotate','Girar suavemente']];
    var exits = [['fade','Desaparecer'],['left','Sair pela esquerda'],['right','Sair pela direita'],['zoom','Diminuir']];
    function number(value, fallback) { var n=Number(value);return value != null && Number.isFinite(n) ? n : fallback; }
    function supports(element) { return ['text','image','shape'].indexOf(element.type) >= 0 || (element.type==='html' && element.didacticRichText===true); }
    function enabled(element) { return supports(element) && element.timelineMotion && element.timelineMotion.version === 1; }
    function frame(element, time, slideDuration, reduced) {
        var start=Math.max(0,number(element.startTime,0));
        var end=Math.max(start,number(element.endTime,number(slideDuration,10)));
        var f={opacity:number(element.style && element.style.opacity,1),x:0,y:0,scale:1,rotation:number(element.rotation,0)};
        if (!enabled(element)) return f;
        if (element.visible === false || time < start || time >= end) { f.opacity=0;return f; }
        if (reduced) return f;
        var m=element.timelineMotion, duration=Math.min(Math.max(.1,number(m.duration,.6)),(end-start)/2);
        var age=time-start, remaining=end-time;
        var p=1, kind='', leaving=false;
        if (age < duration) { p=Math.max(0,age/duration);kind=m.entrance; }
        else if (remaining < duration) { p=Math.max(0,remaining/duration);kind=m.exit;leaving=true; }
        var q=(1-p)*(1-p);
        if (kind === 'fade') f.opacity*=1-q;
        if (kind === 'left' || kind === 'right') { f.x=(kind==='left'?-60:60)*q;f.opacity*=1-q; }
        if (kind === 'up' || kind === 'down') { f.y=(kind==='up'?40:-40)*q;f.opacity*=1-q; }
        if (kind === 'zoom') { f.scale=1-.25*q;f.opacity*=1-q; }
        if (kind === 'rotate') { f.rotation-=15*q;f.opacity*=1-q; }
        // One gentle emphasis, never an endless or flashing animation.
        var emphasisAge=age-duration, available=end-start-2*duration;
        if (!kind && !leaving && m.emphasis==='pulse' && emphasisAge>=0 && emphasisAge<Math.min(1,available)) {
            f.scale=1+.06*Math.sin(Math.PI*emphasisAge/Math.min(1,available));
        }
        return f;
    }
    function style(element,time,duration,reduced) {
        var f=frame(element,time,duration,reduced);
        return {opacity:f.opacity,transform:'translate('+f.x+'px,'+f.y+'px) rotate('+f.rotation+'deg) scale('+f.scale+')'};
    }
    function mount(node,element,duration) {
        if (!enabled(element)) return;
        var start=null, reduced=typeof matchMedia==='function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
        // Reading blocks with entrance only must remain readable while the
        // learner stays on the slide. Authored exits and end times still win.
        var holdReading=element.type==='html' && element.didacticRichText===true && element.endTime==null && (!element.timelineMotion.exit || element.timelineMotion.exit==='none');
        function tick(now) {
            if (!node.isConnected) return;
            var overlay=document.getElementById('start-overlay');
            if (overlay && getComputedStyle(overlay).display!=='none') { start=null;requestAnimationFrame(tick);return; }
            if (start===null) start=now;
            var time=(now-start)/1000;
            var displayTime=holdReading?Math.min(time,Math.max(0,number(duration,10)-.001)):time;
            var s=style(element,displayTime,duration,reduced);
            node.style.opacity=String(s.opacity);node.style.transform=s.transform;
            node.style.visibility=s.opacity===0?'hidden':'visible';
            if (time<=number(element.endTime,duration)) requestAnimationFrame(tick);
        }
        tick(performance.now());
    }
    return {entrances:entrances,exits:exits,supports:supports,enabled:enabled,frame:frame,style:style,mount:mount};
});
