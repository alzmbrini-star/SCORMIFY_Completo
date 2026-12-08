import {drawAnnotationShapes} from './annotationVideoShapes';
import motion from '../lib/timelineMotion';
const rect={id:'r',type:'rectangle',points:[{x:300,y:200},{x:100,y:80}],fillColor:'#123456',color:'#abcdef',strokeWidth:4,includeInExport:true,startTime:1,endTime:5,timelineMotion:{version:1,entrance:'zoom',emphasis:'pulse',exit:'fade',duration:1}};
const context=()=>Object.fromEntries(['save','restore','beginPath','rect','clip','translate','rotate','scale','ellipse','fill','stroke'].map(k=>[k,jest.fn()]));
test('video keeps vector fill, centered geometry, timing and shared effects without changing saved data',()=>{
 const slide={width:960,height:540,annotations:[rect]},before=JSON.stringify(slide),frame={x:160,y:0,scale:1.5},ctx=context();
 drawAnnotationShapes(ctx,slide,.5,frame,6);expect(ctx.fill).not.toHaveBeenCalled();
 drawAnnotationShapes(ctx,slide,1.5,frame,6);
 const f=motion.frame(rect,1.5,6,false);
 expect(ctx.translate).toHaveBeenLastCalledWith(460,210);expect(ctx.scale).toHaveBeenLastCalledWith(f.scale*1.5,f.scale*1.5);
 expect(ctx.globalAlpha).toBe(f.opacity);expect(ctx.fillStyle).toBe('#123456');expect(ctx.strokeStyle).toBe('#abcdef');expect(ctx.lineWidth).toBe(4);
 expect(ctx.rect).toHaveBeenLastCalledWith(-100,-60,200,120);expect(ctx.fill).toHaveBeenCalledTimes(1);
 drawAnnotationShapes(ctx,slide,5,frame,6);expect(ctx.fill).toHaveBeenCalledTimes(1);expect(JSON.stringify(slide)).toBe(before);
});
test('circle and square render as vectors, transparent stays unfilled, excluded drawings stay absent',()=>{
 const ctx=context(),circle={...rect,type:'circle',fillColor:'none',timelineMotion:null},square={...rect,points:[{x:0,y:0},{x:50,y:50}],timelineMotion:null};
 drawAnnotationShapes(ctx,{width:960,height:540,annotations:[circle,square,{...rect,includeInExport:false},{...rect,type:'arrow'}]},2,{x:0,y:0,scale:1},6);
 expect(ctx.ellipse).toHaveBeenCalledWith(0,0,100,60,0,0,Math.PI*2);expect(ctx.rect).toHaveBeenLastCalledWith(-25,-25,50,50);
 expect(ctx.stroke).toHaveBeenCalledTimes(2);expect(ctx.fill).toHaveBeenCalledTimes(1);
});
test('reduced motion keeps the fill and timing without movement; legacy shapes have no opt-in effects',()=>{
 const ctx=context();drawAnnotationShapes(ctx,{annotations:[rect]},1.1,{x:0,y:0,scale:1},6,true);
 expect(ctx.scale).toHaveBeenLastCalledWith(1,1);expect(ctx.globalAlpha).toBe(1);
 const old={...rect,timelineMotion:null};drawAnnotationShapes(ctx,{annotations:[old]},1.1,{x:0,y:0,scale:1},6);
 expect(ctx.scale).toHaveBeenLastCalledWith(1,1);
});

test('selected intensity is applied to vector shapes in video without replacing fill or geometry',()=>{
 const shape={...rect,timelineMotion:{...rect.timelineMotion,intensity:2}},slide={annotations:[shape]},before=JSON.stringify(slide),ctx=context();
 drawAnnotationShapes(ctx,slide,1.5,{x:0,y:0,scale:1},6);
 expect(ctx.scale).toHaveBeenLastCalledWith(.875,.875);expect(ctx.fillStyle).toBe('#123456');
 expect(JSON.stringify(slide)).toBe(before);
});
