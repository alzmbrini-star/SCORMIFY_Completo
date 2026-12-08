import motion from '../lib/timelineMotion';

// Draw vectors directly at recording time; no per-frame DOM captures or assets.
export function drawAnnotationShapes(ctx,slide,time,frame,duration,reduced=false){
  const shapes=(slide.annotations||[]).filter(a=>a.includeInExport===true&&a.visible!==false&&motion.annotationShape(a));
  if(!shapes.length)return;
  ctx.save();ctx.beginPath();ctx.rect(frame.x,frame.y,(slide.width||1920)*frame.scale,(slide.height||1080)*frame.scale);ctx.clip();
  shapes.forEach(a=>{
    const budget=motion.timing(a,duration);
    if(time<budget.start||time>=budget.end)return;
    const p=a.points[0],q=a.points[1],coords=[p.x,p.y,q.x,q.y].map(Number);
    if(!coords.every(Number.isFinite))return;
    const [x,y,bx,by]=coords,f=motion.frame(a,time,duration,reduced);
    if(f.opacity<=0)return;
    ctx.save();ctx.globalAlpha=f.opacity;
    ctx.translate(frame.x+((x+bx)/2+f.x)*frame.scale,frame.y+((y+by)/2+f.y)*frame.scale);
    ctx.rotate(f.rotation*Math.PI/180);ctx.scale(f.scale*frame.scale,f.scale*frame.scale);
    const w=Math.abs(bx-x),h=Math.abs(by-y);ctx.beginPath();
    if(a.type==='circle')ctx.ellipse(0,0,w/2,h/2,0,0,Math.PI*2);else ctx.rect(-w/2,-h/2,w,h);
    const fill=motion.annotationFill(a);
    if(fill!=='none'){ctx.fillStyle=fill;ctx.fill();}
    ctx.strokeStyle=a.color||'#EF4444';ctx.lineWidth=Math.max(0,Number(a.strokeWidth??3)||0);
    if(ctx.lineWidth>0)ctx.stroke();ctx.restore();
  });
  ctx.restore();
}
