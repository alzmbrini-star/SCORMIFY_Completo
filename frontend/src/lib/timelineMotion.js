(function(root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.ScormifyTimelineMotion = api;
})(typeof window !== 'undefined' ? window : this, function() {
    'use strict';
    var entrances = [['fade','Aparecer'],['left','Deslizar da esquerda'],['right','Deslizar da direita'],['up','Subir'],['down','Descer'],['zoom','Zoom suave'],['rotate','Girar suavemente']];
    var exits = [['fade','Desaparecer'],['left','Sair pela esquerda'],['right','Sair pela direita'],['zoom','Diminuir']];
    function number(value, fallback) { var n=Number(value);return value != null && Number.isFinite(n) ? n : fallback; }
    var formattedCache=typeof WeakMap==='function'?new WeakMap():null;
    function formattedText(element) {
        if (!element || element.type!=='html') return false;
        if (element.source==='slidekiln' || ['assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig','guidedActivity','simulatorConfig'].some(function(key){return !!element[key];})) return false;
        var raw=typeof element.htmlContent==='string'?element.htmlContent:'';
        var cached=formattedCache && formattedCache.get(element);
        if(cached && cached.raw===raw && cached.didactic===(element.didacticRichText===true))return cached.result;
        var original=raw;
        if(raw.indexOf('__B64__:')===0){try{raw=atob(raw.slice(8));}catch(_){return false;}}
        var result=false;
        // Approved didactic documents retain their existing responsive helpers,
        // but an activity marker still vetoes animation of a protected widget.
        var widget=/<(?:iframe|button|input|form|canvas|video|audio|select|textarea)\b|assessment-data|scenario-data|data-(?:case-study|sim-engine|human-simulator|game)/i.test(raw);
        if(element.didacticRichText===true && !widget)result=true;
        else if(raw && !widget && !/<!|<\?|\s(?:on[\w-]+|contenteditable|role)\s*=/i.test(raw)){
            // Rich-text fragments only. Full documents and executable/custom
            // tags are not inferred to be text, even when they contain a <p>.
            var tags=/<\/?([a-z][\w:-]*)\b/gi,match,allowed=true,hasTextTag=false;
            while((match=tags.exec(raw))){
                if(!/^(p|div|span|h[1-6]|strong|b|em|i|u|s|strike|del|ins|mark|small|sub|sup|br|hr|ul|ol|li|blockquote|pre|code|a|img|figure|figcaption|table|thead|tbody|tfoot|tr|th|td|col|colgroup)$/i.test(match[1])){allowed=false;break;}
                if(!/^(img|br|hr|col|colgroup)$/i.test(match[1]))hasTextTag=true;
            }
            result=allowed && hasTextTag;
        }
        if(formattedCache)formattedCache.set(element,{raw:original,didactic:element.didacticRichText===true,result:result});
        return result;
    }
    function supports(element) { return !!element && (['text','image','shape'].indexOf(element.type) >= 0 || formattedText(element)); }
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
        var holdReading=formattedText(element) && element.endTime==null && (!element.timelineMotion.exit || element.timelineMotion.exit==='none');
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
    return {entrances:entrances,exits:exits,supports:supports,formattedText:formattedText,enabled:enabled,frame:frame,style:style,mount:mount};
});
