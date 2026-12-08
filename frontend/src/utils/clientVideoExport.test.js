jest.mock('html2canvas',()=>jest.fn());
import {embeddableImageUrl,drawTimelineLayer,drawTimelineVideo,syncTimelineVideo} from './clientVideoExport';
import motion from '../lib/timelineMotion';
const OriginalRequest=global.Request;

test('live video recording preserves clip timing, intensity, original media and one audio start per clip',()=>{
 const element={type:'video',src:'original.mp4',x:100,y:30,width:200,height:100,startTime:1,endTime:4,timelineMotion:{version:1,entrance:'left',exit:'fade',duration:1,intensity:2}},before=JSON.stringify(element);
 const video={readyState:2,videoWidth:200,videoHeight:100,currentTime:0,play:jest.fn(()=>Promise.resolve()),pause:jest.fn()},entry={video,element,frame:{scale:1},x:100,y:30,width:200,height:100},gain=jest.fn();
 const ctx={save:jest.fn(),restore:jest.fn(),translate:jest.fn(),rotate:jest.fn(),scale:jest.fn(),drawImage:jest.fn()};
 syncTimelineVideo(entry,.5,5,gain);expect(video.play).not.toHaveBeenCalled();drawTimelineVideo(ctx,entry,.5,5);expect(ctx.drawImage).not.toHaveBeenCalled();
 syncTimelineVideo(entry,1,5,gain);syncTimelineVideo(entry,1.5,5,gain);expect(video.play).toHaveBeenCalledTimes(1);expect(gain).toHaveBeenLastCalledWith(1);
 drawTimelineVideo(ctx,entry,1.5,5);expect(ctx.translate).toHaveBeenCalledWith(170,80);expect(ctx.globalAlpha).toBe(.75);
 syncTimelineVideo(entry,4,5,gain);expect(video.pause).toHaveBeenCalledTimes(1);expect(gain).toHaveBeenLastCalledWith(0);
 expect(JSON.stringify(element)).toBe(before);
});
test('video draws the same timeline transform, opacity and timing as preview',()=>{
 const ctx={save:jest.fn(),restore:jest.fn(),translate:jest.fn(),rotate:jest.fn(),scale:jest.fn(),drawImage:jest.fn()};
 const element={type:'image',x:100,y:30,width:200,height:100,rotation:10,startTime:1,endTime:4,style:{opacity:.8},timelineMotion:{version:1,entrance:'left',exit:'fade',duration:1}};
 const layer={element,bitmap:{},frame:{x:0,y:0,scale:1}};
 drawTimelineLayer(ctx,layer,.5,5);expect(ctx.drawImage).not.toHaveBeenCalled();
 drawTimelineLayer(ctx,layer,1.5,5);
 expect(ctx.translate).toHaveBeenCalledWith(185,80);expect(ctx.globalAlpha).toBeCloseTo(.6);
 expect(ctx.rotate).toHaveBeenCalledWith(10*Math.PI/180);
 expect(ctx.drawImage).toHaveBeenCalledWith(layer.bitmap,-100,-50,200,100);
 expect(ctx.restore).toHaveBeenCalledTimes(1);
});
test('video uses the same reserved emphasis budget for all highlights',()=>{
 for(const [emphasis] of motion.emphases){
  const ctx={save:jest.fn(),restore:jest.fn(),translate:jest.fn(),rotate:jest.fn(),scale:jest.fn(),drawImage:jest.fn()};
  const element={type:'image',x:100,y:30,width:200,height:100,startTime:1.8,endTime:5,timelineMotion:{version:1,entrance:'expand',exit:'up',emphasis,duration:2.8}};
  const t=motion.timing(element,5),time=t.start+t.emphasisStart+.25,f=motion.frame(element,time,5,false);
  drawTimelineLayer(ctx,{element,bitmap:{},frame:{x:0,y:0,scale:1}},time,5);
  expect(ctx.scale).toHaveBeenCalledWith(f.scale,f.scale);expect(ctx.rotate).toHaveBeenCalledWith(f.rotation*Math.PI/180);
  expect(ctx.translate).toHaveBeenCalledWith(200+f.x,80+f.y);expect(ctx.globalAlpha).toBe(f.opacity);
 }
});

test('video honors selected intensity without changing legacy motion, timing or saved geometry',()=>{
 for(const intensity of [undefined,.25,2,3]){
  const element={type:'html',htmlContent:'<p>Original</p>',x:100,y:30,width:200,height:100,rotation:10,startTime:0,endTime:5,timelineMotion:{version:1,entrance:'left',emphasis:'pulse',duration:1,...(intensity===undefined?{}:{intensity})}};
  const before=JSON.stringify(element);
  for(const time of [.5,1.5]){
   const ctx={save:jest.fn(),restore:jest.fn(),translate:jest.fn(),rotate:jest.fn(),scale:jest.fn(),drawImage:jest.fn()},f=motion.frame(element,time,5,false);
   drawTimelineLayer(ctx,{element,bitmap:{},frame:{x:0,y:0,scale:1}},time,5);
   expect(ctx.translate).toHaveBeenCalledWith(200+f.x,80+f.y);expect(ctx.scale).toHaveBeenCalledWith(f.scale,f.scale);
   expect(ctx.globalAlpha).toBe(f.opacity);
  }
  expect(JSON.stringify(element)).toBe(before);
 }
});
beforeEach(()=>{
  global.Request=class {constructor(url,options){this.url=url;Object.assign(this,options)}};
  global.fetch=jest.fn(async()=>({ok:true,blob:async()=>new Blob(['original image'],{type:'image/png'})}));
  localStorage.setItem('scormify_auth_token','test-only-token');
});
afterEach(()=>{global.Request=OriginalRequest;localStorage.clear();jest.restoreAllMocks()});
test('public project image omits cookies and bearer and bypasses thumbnail cache',async()=>{
  const result=await embeddableImageUrl('https://api.example','/api/projects/p/assets/a.png');
  expect(result.startsWith('data:image/png;base64,')).toBe(true);
  expect(fetch.mock.calls[0][0]).toMatchObject({url:'https://api.example/api/projects/p/assets/a.png',credentials:'omit',mode:'cors',cache:'no-store',headers:{}});
});
test('protected API images retain bearer authentication without cookies',async()=>{
  await embeddableImageUrl('https://api.example','/api/private/image.png');
  expect(fetch.mock.calls[0][0].headers).toEqual({Authorization:'Bearer test-only-token'});
});
test('external images never receive the API bearer even with /api/ in their path',async()=>{
  await embeddableImageUrl('https://api.example','https://images.example/api/image.png');
  expect(fetch.mock.calls[0][0].headers).toEqual({});
});
test('data and blob media require no network request',async()=>{
  expect(await embeddableImageUrl('https://api.example','data:image/png;base64,YQ==')).toBe('data:image/png;base64,YQ==');
  expect(fetch).not.toHaveBeenCalled();
});
test('network and HTTP failures stop instead of silently replacing missing images',async()=>{
  fetch.mockRejectedValue(new TypeError('Failed to fetch'));
  await expect(embeddableImageUrl('https://api.example','/api/a.png')).rejects.toThrow('carregar uma imagem');
  fetch.mockResolvedValue({ok:false,status:404});
  await expect(embeddableImageUrl('https://api.example','/api/missing.png')).rejects.toThrow('404');
});
test('one transient network failure retries the same image, not a substitute',async()=>{
  fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  expect(await embeddableImageUrl('https://api.example','/api/projects/p/assets/a.png')).toMatch(/^data:image\/png/);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch.mock.calls[0][0].url).toBe(fetch.mock.calls[1][0].url);
});
