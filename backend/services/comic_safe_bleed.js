(()=>{
 'use strict';
 if(document.body.dataset.comicFraming!=='agent-bleed')return;
 let pending=0;
 const arts=[...document.querySelectorAll('.scene>.art')];
 function paint(art){
  const scene=art.parentElement,image=art.querySelector('img'),dialogues=scene.querySelector('.dialogues');
  if(!image)return;
  const w=art.clientWidth,h=art.clientHeight,iw=image.naturalWidth,ih=image.naturalHeight;
  if(!w||!h||!iw||!ih)return;
  const grid=scene.parentElement,first=grid.children[0]===scene;
  const pair=innerWidth>850&&grid.children.length>=2&&grid.children.length<=3;
  const lean=pair&&(first||grid.children[1]===scene)?(first?'right':'left'):'none';
  const slope=lean==='none'?0:Math.round(Math.min(62,w*.11,h*.18));
  const left=lean==='left'?slope:0,right=lean==='right'?slope:0;
  let canvas=art.querySelector('canvas.comic-safe-bleed');
  if(!canvas){
   canvas=document.createElement('canvas');
   canvas.className='comic-safe-bleed';
   canvas.setAttribute('aria-hidden','true');
  }
  const pad=Math.round(Math.min(20,Math.max(9,w*.025)));
  // Use at least 38% of the panel width for readable speech in tall art.
  // Reserve space INSIDE the frame below the actual image for every balloon.
  const speech=dialogues?dialogues.scrollHeight+2*pad+8:0;
  const scale=Math.min((w-left-right)/iw,(h-speech)/ih);
  if(scale<=0){
   canvas.remove();
   delete art.dataset.bleedReady;
   delete scene.dataset.safeSpeech;
   return;
  }
  const dw=iw*scale,dh=ih*scale;
  const fw=Math.min(w,Math.max(w*.38,dw+left+right+Math.min(dw*.12,78)));
  const fh=Math.min(h,dh+speech+Math.min(dh*.08,38));
  const x=(fw-dw-left-right)/2+left,y=(fh-dh-speech)/2;
  const originX=first&&pair?w-fw:pair&&lean==='left'?0:(w-fw)/2,originY=(h-fh)/2;
  const factor=Math.min(devicePixelRatio||1,1.5,1440/Math.max(fw,fh));
  const pixelsW=Math.max(1,Math.round(fw*factor)),pixelsH=Math.max(1,Math.round(fh*factor));
  const key=[w,h,iw,ih,speech,lean,pixelsW,pixelsH,image.currentSrc].join('|');
  if(canvas.dataset.paintKey===key)return;
  canvas.width=pixelsW;canvas.height=pixelsH;
  const ctx=canvas.getContext('2d',{alpha:false});
  if(!ctx)return;
  ctx.setTransform(pixelsW/fw,0,0,pixelsH/fh,0,0);
  ctx.imageSmoothingQuality='high';
  // Extend only the existing edge pixels into the perimeter. The center
  // always draws the *complete source rectangle* at its original ratio.
  const columns=[[0,1,0,x],[0,iw,x,dw],[iw-1,1,x+dw,fw-x-dw]];
  const rows=[[0,1,0,y],[0,ih,y,dh],[ih-1,1,y+dh,fh-y-dh]];
  try{
   for(const [sx,sw,dx,width] of columns)for(const [sy,sh,dy,height] of rows){
    if(width>0&&height>0)ctx.drawImage(image,sx,sy,sw,sh,dx,dy,width,height);
   }
  }catch(_error){
   canvas.remove();
   delete art.dataset.bleedReady;
   delete scene.dataset.safeSpeech;
   return;
  }
  canvas.dataset.lean=lean;
  canvas.dataset.paintKey=key;
  Object.assign(canvas.style,{left:originX+'px',top:originY+'px',width:fw+'px',height:fh+'px'});
  canvas.style.setProperty('--bleed-slope',slope+'px');
  if(!canvas.isConnected)art.append(canvas);
  art.dataset.bleedReady='';
  if(dialogues){
   scene.dataset.safeSpeech='';
   dialogues.style.setProperty('--bleed-left',(originX+left+pad)+'px');
   dialogues.style.setProperty('--bleed-right',(w-originX-fw+right+pad)+'px');
   dialogues.style.setProperty('--bleed-bottom',(originY+pad)+'px');
  }
 }
 function schedule(){
  if(pending)return;
  pending=requestAnimationFrame(()=>{
   pending=0;
   if(document.body.dataset.comicFraming==='agent-bleed')arts.forEach(paint);
  });
 }
 addEventListener('resize',schedule);
 const observer=typeof ResizeObserver==='function'?new ResizeObserver(schedule):null;
 arts.forEach(art=>{
  const image=art.querySelector('img');
  if(!image)return;
  image.addEventListener('load',schedule);
  observer?.observe(art);
  if(art.nextElementSibling?.classList.contains('dialogues'))observer?.observe(art.nextElementSibling);
 });
 schedule();
})();
