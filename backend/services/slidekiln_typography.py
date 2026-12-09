"""Fit vendor's positioned text runs to their own authored frame, offline.

Only response/export copies are patched. Fonts, runs, links and shape/animation
transforms remain original; the inner wrapper composes with text flip fixes.
"""
import re
import shutil
import uuid

ID = 'sk-text-frame-fit-v1'
SCRIPT = '''<script id="sk-text-frame-fit-v1">(()=>{
'use strict';
function fit(frame){
 const width=frame.clientWidth,height=frame.clientHeight;
 if(!(width>0&&height>0))return;
 const runs=Array.from(frame.querySelectorAll('.run')).filter(r=>r.closest('.txt-l')===frame);
 if(!runs.length)return;
 let right=0,bottom=0;
 for(const run of runs){
  const x=run.offsetLeft,y=run.offsetTop,w=run.offsetWidth,h=run.offsetHeight;
  if(![x,y,w,h].every(Number.isFinite))return;
  right=Math.max(right,x+w);bottom=Math.max(bottom,y+h);
 }
 const factor=Math.min(1,width/Math.max(width,right),height/Math.max(height,bottom));
 // Ignore small font rounding/leading differences; fix substantive overflow.
 let wrapper=Array.from(frame.children).find(n=>n.hasAttribute('data-sk-fit-inner'));
 if(factor>=.92){if(wrapper)wrapper.style.transform='none';frame.removeAttribute('data-sk-text-fit');return;}
 if(!(factor>0))return;
 if(!wrapper){
  wrapper=document.createElement('div');wrapper.setAttribute('data-sk-fit-inner','');
  wrapper.style.cssText='position:absolute;inset:0;width:100%;height:100%;transform-origin:0 0';
  while(frame.firstChild)wrapper.appendChild(frame.firstChild);
  frame.appendChild(wrapper);
 }
 wrapper.style.transform='scale('+factor.toFixed(6)+')';
 frame.setAttribute('data-sk-text-fit',factor.toFixed(6));
}
let pending=false;
function schedule(){
 // Fit synchronously on navigation too: background/embedded frames can have
 // animation callbacks throttled. Recheck on the next painted frame.
 document.querySelectorAll('.slide.active .txt-l').forEach(fit);
 if(pending)return;pending=true;requestAnimationFrame(()=>{
 pending=false;document.querySelectorAll('.slide.active .txt-l').forEach(fit);
});}
function ready(){
 const fonts=document.fonts;
 if(fonts){fonts.ready.then(schedule);fonts.addEventListener?.('loadingdone',schedule);}
 function connect(){if(window.SlideKiln){window.SlideKiln.on('slidechange',schedule);schedule();}else setTimeout(connect,100);}
 addEventListener('resize',schedule);connect();
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
})();</script>'''


def install(document):
    if ID in document:
        return document
    return re.sub(r'(<head\b[^>]*>)', lambda m: m[0]+SCRIPT, document, count=1, flags=re.I)


def compatible_file(path, project_id=None):
    """Cache a streamed display derivative; never rewrite the persisted asset."""
    from services.ancora_logo import compatible_file as approved_logo
    path = approved_logo(path, project_id=project_id)
    from services.slidekiln_audio import compatible_file as audio_file
    path = audio_file(path)
    with path.open('rb') as source:
        head = source.read(8192)
    if ID.encode() in head:
        return path
    stat = path.stat()
    folder = path.parent / '_sk-runtime'; folder.mkdir(exist_ok=True)
    target = folder / (ID+'-'+str(stat.st_mtime_ns)+'-'+str(stat.st_size)+'-'+path.name)
    if target.is_file():
        return target
    partial = target.with_name(target.name+'.'+uuid.uuid4().hex+'.partial')
    try:
        with path.open('rb') as source, partial.open('wb') as output:
            head = source.read(8192)
            head, count = re.subn(rb'(<head\b[^>]*>)', lambda m: m[0]+SCRIPT.encode(), head, count=1, flags=re.I)
            if not count:
                raise ValueError('Cabeçalho do pacote interativo não reconhecido.')
            output.write(head); shutil.copyfileobj(source, output, 256*1024)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target
