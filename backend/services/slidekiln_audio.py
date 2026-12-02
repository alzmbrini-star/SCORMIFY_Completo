"""Gesture-based playback inside the sandbox; original media stays unchanged."""
import re
import shutil
import uuid

ID = 'sk-audio-controls-v1'
SCRIPT = '''<script id="sk-audio-controls-v1">(()=>{
'use strict';
function normalize(a){
 const src=a.getAttribute('src')||'';
 if(!src.startsWith('data:application/octet-stream;base64,'))return;
 try{
  const comma=src.indexOf(','),h=atob(src.slice(comma+1,comma+49));let mime='';
  if(h.slice(4,8)==='ftyp')mime='audio/mp4';
  else if(h.slice(0,4)==='RIFF'&&h.slice(8,12)==='WAVE')mime='audio/wav';
  else if(h.slice(0,4)==='OggS')mime='audio/ogg';
  else if(h.slice(0,3)==='ID3')mime='audio/mpeg';
  else if(h.charCodeAt(0)===255&&(h.charCodeAt(1)&224)===224)mime=(h.charCodeAt(1)&246)===240?'audio/aac':'audio/mpeg';
  if(mime)a.setAttribute('src','data:'+mime+';base64,'+src.slice(comma+1));
 }catch(_){/* Unknown formats remain unchanged; never discard media. */}
}
const scan=root=>{if(root.matches?.('audio'))normalize(root);root.querySelectorAll?.('audio').forEach(normalize);};
scan(document);
const observer=new MutationObserver(records=>records.forEach(r=>r.addedNodes.forEach(scan)));
observer.observe(document.documentElement,{childList:true,subtree:true});
function ready(){
 scan(document);observer.disconnect();
 if(!document.querySelector('audio'))return;
 const box=document.createElement('div'),button=document.createElement('button'),status=document.createElement('span');
 box.id='sk-audio-ui';box.setAttribute('role','group');box.setAttribute('aria-label','Áudio da apresentação');
 box.style.cssText='position:fixed;right:8px;bottom:62px;z-index:100000;max-width:calc(100% - 16px);padding:6px;display:flex;gap:8px;align-items:center;background:#001628;color:white;border:1px solid #86cbd1;border-radius:6px;font:13px Arial';
 button.type='button';button.style.cssText='min-height:44px;padding:6px 12px;background:#123949;color:white;border:1px solid #86cbd1;border-radius:5px;font:14px Arial;cursor:pointer';
 status.setAttribute('role','status');status.setAttribute('aria-live','polite');
 box.append(button,status);document.body.appendChild(box);
 let current=null;
 function active(){const slide=document.querySelector('.slide.active');return slide?slide.querySelector('audio'):null;}
 function update(){const a=active(),previous=current;current=a;if(previous&&previous!==a)previous.pause();box.hidden=!a;box.style.display=a?'flex':'none';if(!a)return;
  button.textContent=a.paused?'Reproduzir áudio do slide':'Pausar áudio do slide';button.setAttribute('aria-pressed',String(!a.paused));
  if(!a.error)status.textContent=a.paused?'Clique para ouvir':'Reproduzindo';
 }
 box.addEventListener('click',e=>e.stopPropagation());
 box.addEventListener('keydown',e=>e.stopPropagation());
 box.addEventListener('keyup',e=>e.stopPropagation());
 button.onclick=()=>{const a=active();if(!a)return;
  if(!a.paused){a.pause();update();return;}
  normalize(a);
  // Synchronous play from THIS frame's user gesture; never silent autoplay.
  try{const p=a.play();if(p&&p.catch)p.catch(error=>{status.textContent=error.name==='NotAllowedError'?'Clique novamente para liberar o áudio':'Não foi possível reproduzir este áudio';});}catch(_){status.textContent='Não foi possível reproduzir este áudio';}
 };
 document.querySelectorAll('audio').forEach(a=>['play','pause','ended'].forEach(name=>a.addEventListener(name,update)));
 function connect(){if(window.SlideKiln){window.SlideKiln.on('slidechange',update);update();}else setTimeout(connect,100);}
 update();connect();
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
})();</script>'''


def install(document):
    if ID in document or not re.search(r'<audio\b',document,re.I):
        return document
    return re.sub(r'(<head\b[^>]*>)',lambda m:m[0]+SCRIPT,document,count=1,flags=re.I)


def compatible_file(path):
    """Stream a cached derivative, never rewrite or read a large original whole."""
    with path.open('rb') as source:
        head=source.read(8192)
        if ID.encode() in head:return path
        found=bool(re.search(rb'<audio\b',head,re.I))
        tail=head[-16:]
        while not found and (block:=source.read(256*1024)):
            found=bool(re.search(rb'<audio\b',tail+block,re.I));tail=block[-16:]
        if not found:return path
    stat=path.stat()
    folder=path.parent/'_sk-runtime';folder.mkdir(exist_ok=True)
    target=folder/(ID+'-'+str(stat.st_mtime_ns)+'-'+str(stat.st_size)+'-'+path.name)
    if target.is_file():return target
    partial=target.with_name(target.name+'.'+uuid.uuid4().hex+'.partial')
    try:
        with path.open('rb') as source,partial.open('wb') as output:
            head=source.read(8192)
            head,count=re.subn(rb'(<head\b[^>]*>)',lambda m:m[0]+SCRIPT.encode(),head,count=1,flags=re.I)
            if not count:raise ValueError('Cabeçalho do pacote interativo não reconhecido.')
            output.write(head);shutil.copyfileobj(source,output,256*1024)
        partial.replace(target)
    finally:partial.unlink(missing_ok=True)
    return target
