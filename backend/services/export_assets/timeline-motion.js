(function(root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.ScormifyTimelineMotion = api;
})(typeof window !== 'undefined' ? window : this, function() {
    'use strict';
    var entrances = [['fade','Aparecer'],['left','Deslizar da esquerda'],['right','Deslizar da direita'],['up','Subir'],['down','Descer'],['zoom','Zoom suave'],['rotate','Girar suavemente'],['diagonal','Diagonal suave'],['expand','Expandir suave']];
    var exits = [['fade','Desaparecer'],['left','Sair pela esquerda'],['right','Sair pela direita'],['zoom','Diminuir'],['up','Subir suavemente'],['down','Descer suavemente']];
    var emphases = [['pulse','Pulso suave'],['float','Flutuar suave'],['sway','Balanço suave']];
    function number(value, fallback) { var n=Number(value);return value != null && Number.isFinite(n) ? n : fallback; }
    function intensity(config) { return Math.max(.25,Math.min(3,number(config && config.intensity,1))); }
    var formattedCache=typeof WeakMap==='function'?new WeakMap():null;
    function formattedText(element) {
        if (!element || element.type!=='html') return false;
        if (element.source==='slidekiln' || ['assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig','guidedActivity','simulatorConfig'].some(function(key){return !!element[key];})) return false;
        var raw=typeof element.htmlContent==='string'?element.htmlContent:'';
        var cached=formattedCache && formattedCache.get(element);
        if(cached && cached.raw===raw && cached.didactic===(element.didacticRichText===true))return cached.result;
        var original=raw;
        if(raw.indexOf('__B64__:')===0){try{raw=atob(raw.slice(8));}catch(_){return false;}}
        // Older Chalk saves included our display-only font link. Ignore only
        // that exact helper when classifying text; do not relax widget guards.
        raw=raw.replace(/<link data-scormify-editor-fonts rel="stylesheet" href="[^"<>]*\/api\/editor-fonts\.css\?v=chalk-v1"\s*>/gi,'');
        var result=false;
        // Approved didactic documents retain their existing responsive helpers,
        // but an activity marker still vetoes animation of a protected widget.
        var widget=/<(?:iframe|button|input|form|canvas|video|audio|select|textarea)\b|assessment-data|scenario-data|data-(?:case-study|sim-engine|human-simulator|game)/i.test(raw);
        if(element.lessonBlockMotion && element.lessonBlockMotion.mode==='editable-html' && !widget){
            var checked=raw.replace(/<script\b[^>]*\bid=["']scormify-lesson-block-motion(?:-config)?-v1["'][^>]*>[\s\S]*?<\/script\s*>/gi,'');
            result=!/<script\b/i.test(checked);
        }
        else if(element.didacticRichText===true && !widget)result=true;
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
    function annotationShape(element) { return !!element && ['circle','rectangle'].indexOf(element.type)>=0 && Array.isArray(element.points) && element.points.length>=2; }
    function annotationFill(element) { return /^#[0-9a-f]{6}$/i.test(element && element.fillColor || '')?element.fillColor:'none'; }
    function videoElement(element) {
        return !!element && element.type==='video' && element.source!=='slidekiln' &&
            !['assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig','guidedActivity','simulatorConfig'].some(function(key){return !!element[key];}) &&
            !/video-quiz-data|data-(?:case-study|sim-engine|human-simulator|game)/i.test(element.htmlContent||'');
    }
    function supports(element) { return !!element && (['text','image','shape'].indexOf(element.type) >= 0 || videoElement(element) || formattedText(element) || annotationShape(element)); }
    function enabled(element) { return supports(element) && element.timelineMotion && element.timelineMotion.version === 1; }
    // Pure playback budgeting: never rewrite an authored duration or clip.
    function timing(element, slideDuration) {
        var e=element||{},m=e.timelineMotion||{};
        var start=Math.max(0,number(e.startTime,0)),end=Math.max(start,number(e.endTime,number(slideDuration,10))),length=end-start;
        var requested=Math.max(.1,number(m.duration,.6)),base=Math.min(requested,length/2);
        var hasIn=entrances.some(function(v){return v[0]===m.entrance;}),hasOut=exits.some(function(v){return v[0]===m.exit;});
        var wants=emphases.some(function(v){return v[0]===m.emphasis;}),count=Number(hasIn)+Number(hasOut),emphasis=0,transition=base;
        // Reserve one complete, gentle emphasis when possible, or at least .4s.
        // Shorter gestures are omitted instead of being squeezed into a flash.
        var available=Math.max(0,length-count*.1);
        if(wants && available+1e-9>=.4) {
            emphasis=Math.min(1,available);
            transition=count?Math.min(requested,Math.max(0,(length-emphasis)/count)):0;
        }
        var entrance=hasIn?transition:0,exit=hasOut?transition:0;
        return {start:start,end:end,length:length,requested:requested,entranceDuration:entrance,exitDuration:exit,emphasisDuration:emphasis,emphasisStart:entrance,
            adjusted:(hasIn&&entrance+1e-9<requested)||(hasOut&&exit+1e-9<requested),
            short:wants&&length+1e-9<1+count*.1,skipped:wants&&!emphasis,recommended:1+count*.1};
    }
    function frame(element, time, slideDuration, reduced) {
        var budget=timing(element,slideDuration),start=budget.start,end=budget.end;
        var f={opacity:number(element.style && element.style.opacity,1),x:0,y:0,scale:1,rotation:number(element.rotation,0)};
        if (!enabled(element)) return f;
        if (element.visible === false || time < start || time >= end) { f.opacity=0;return f; }
        if (reduced) return f;
        var m=element.timelineMotion;
        var age=time-start, remaining=end-time;
        var p=1, kind='', leaving=false;
        if (budget.entranceDuration>0 && age < budget.entranceDuration) { p=Math.max(0,age/budget.entranceDuration);kind=m.entrance; }
        else if (budget.exitDuration>0 && remaining < budget.exitDuration) { p=Math.max(0,remaining/budget.exitDuration);kind=m.exit;leaving=true; }
        var q=(1-p)*(1-p);
        if (kind === 'fade') f.opacity*=1-q;
        if (kind === 'left' || kind === 'right') { f.x=(kind==='left'?-60:60)*q;f.opacity*=1-q; }
        if (kind === 'up' || kind === 'down') { f.y=(kind==='up'?40:-40)*(leaving?-1:1)*q;f.opacity*=1-q; }
        if (kind === 'zoom') { f.scale=1-.25*q;f.opacity*=1-q; }
        if (kind === 'rotate') { f.rotation-=15*q;f.opacity*=1-q; }
        if (kind === 'diagonal') { f.x=-40*q;f.y=30*q;f.opacity*=1-q; }
        if (kind === 'expand') { f.scale=1+.12*q;f.opacity*=1-q; }
        // One gentle emphasis, never an endless or flashing animation.
        var emphasisAge=age-budget.emphasisStart;
        if (!kind && !leaving && budget.emphasisDuration>0 && emphasisAge>=0 && emphasisAge<budget.emphasisDuration) {
            var progress=emphasisAge/budget.emphasisDuration,wave=Math.sin(Math.PI*progress);
            if(m.emphasis==='pulse')f.scale=1+.06*wave;
            if(m.emphasis==='float')f.y=-8*wave||0;
            if(m.emphasis==='sway')f.rotation+=3*Math.sin(2*Math.PI*progress)*wave;
        }
        // Default 1 is byte-for-byte compatible in calculated frames. Scale
        // only authored gestures, never the base rotation or clip/opacity.
        var strength=intensity(m),baseRotation=number(element.rotation,0);
        if(strength===1)return f;
        f.x*=strength;f.y*=strength;f.scale=1+(f.scale-1)*strength;
        f.rotation=baseRotation+(f.rotation-baseRotation)*strength;
        return f;
    }
    function style(element,time,duration,reduced) {
        var f=frame(element,time,duration,reduced);
        var result={opacity:f.opacity,transform:'translate('+f.x+'px,'+f.y+'px) rotate('+f.rotation+'deg) scale('+f.scale+')'};
        if(annotationShape(element)) {
            var a=element.points[0],b=element.points[1];
            result.transformOrigin=((number(a.x,0)+number(b.x,0))/2)+'px '+((number(a.y,0)+number(b.y,0))/2)+'px';
            result.transformBox='view-box';
        }
        return result;
    }
    // Export-owned HTML blocks use a shared clock only after the child is ready
    // and the initial loading cover has actually disappeared (including its fade).
    function mountBlocks(node,element,duration) {
        var frameNode=node.querySelector('iframe'),ready=false,elapsed=0,last=null,presented=0;
        // The slide duration budgets playback, not the learner's reading time.
        // Keep the wrapper visible and keep the child clock running so delayed
        // or scroll-revealed blocks can finish. Explicit author exits still win.
        var holdReading=element.endTime==null && (!element.timelineMotion.exit || element.timelineMotion.exit==='none');
        node.style.transition='none'; // Do not hide the first blocks behind a second wrapper fade.
        var reduced=typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches;
        function send(type,time,playing){
            if(frameNode&&frameNode.contentWindow)frameNode.contentWindow.postMessage({type:type,time:time,playing:playing},'*');
        }
        function probe(){ready=false;last=null;send('scormify-lesson-motion-probe',0,false);}
        function message(event){
            if(frameNode&&event.source===frameNode.contentWindow&&event.data&&event.data.type==='scormify-lesson-motion-ready')ready=true;
        }
        function covered(id){
            var n=document.getElementById(id);
            if(!n)return false;
            var css=getComputedStyle(n);
            return css.display!=='none'&&css.visibility!=='hidden'&&number(css.opacity,1)>.01;
        }
        function cleanup(){window.removeEventListener('message',message);if(frameNode)frameNode.removeEventListener('load',probe);}
        window.addEventListener('message',message);
        if(frameNode)frameNode.addEventListener('load',probe);
        probe();
        function tick(now){
            if(!node.isConnected){cleanup();return;}
            var running=ready&&!document.hidden&&!covered('scormify-loader')&&!covered('start-overlay');
            // Give the newly visible frame two paints at block time zero.
            // Do not cap every delta: background iframe throttling must not
            // stretch a one-second entrance into minutes.
            var begin=number(element.startTime,0);
            if(running&&last!==null){
                if(elapsed>=begin&&presented<2)presented++;
                else elapsed+=Math.max(0,(now-last)/1000);
                if(elapsed>=begin&&presented<2)elapsed=begin;
            }
            last=running?now:null;
            var displayTime=holdReading?Math.min(elapsed,Math.max(0,number(duration,10)-.001)):elapsed;
            var s=style(element,displayTime,duration,reduced);
            node.style.opacity=String(s.opacity);node.style.transform=s.transform;
            node.style.visibility=s.opacity===0?'hidden':'visible';
            var relative=Math.max(0,elapsed-number(element.startTime,0));
            send('scormify-lesson-motion-clock',relative,running&&elapsed>=number(element.startTime,0));
            if(holdReading||elapsed<=number(element.endTime,duration))requestAnimationFrame(tick);else cleanup();
        }
        tick(performance.now());
    }
    function mount(node,element,duration) {
        if (!enabled(element)) return;
        if(element._lessonBlockClock===true){mountBlocks(node,element,duration);return;}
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
            if(s.transformOrigin){node.style.transformOrigin=s.transformOrigin;node.style.transformBox=s.transformBox;}
            node.style.visibility=s.opacity===0?'hidden':'visible';
            if (time<=number(element.endTime,duration)) requestAnimationFrame(tick);
        }
        tick(performance.now());
    }
    return {entrances:entrances,exits:exits,emphases:emphases,intensity:intensity,timing:timing,supports:supports,videoElement:videoElement,formattedText:formattedText,annotationShape:annotationShape,annotationFill:annotationFill,enabled:enabled,frame:frame,style:style,mount:mount};
});
