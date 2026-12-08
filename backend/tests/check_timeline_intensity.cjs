const fs=require('fs'),vm=require('vm'),assert=require('assert');
for(const file of process.argv.slice(2)){
 const html=fs.readFileSync(file,'utf8'),match=html.match(/<script id="scormify-timeline-motion">([\s\S]*?)<\/script>/);
 assert(match,'Missing runtime: '+file);
 const context={window:{},atob:s=>Buffer.from(s,'base64').toString('binary')};vm.runInNewContext(match[1],context);
 const api=context.window.ScormifyTimelineMotion;
 for(const type of ['text','image','shape','html','circle','rectangle']){
  const e={type,htmlContent:'<p>Texto com link</p>',points:[{x:10,y:20},{x:90,y:100}],rotation:12,startTime:0,endTime:5,timelineMotion:{version:1,entrance:'left',exit:'down',emphasis:'pulse',duration:1}};
  const before=JSON.stringify(e);
  for(const time of [.5,1.5,4.5]){
   const base=api.frame(e,time,5,false),loud=api.frame({...e,timelineMotion:{...e.timelineMotion,intensity:2}},time,5,false);
   assert.equal(loud.opacity,base.opacity);assert.equal(loud.x,base.x*2);assert.equal(loud.y,base.y*2);
   assert(Math.abs(loud.scale-(1+(base.scale-1)*2))<1e-10);assert.equal(loud.rotation,12+(base.rotation-12)*2);
  }
  assert.equal(JSON.stringify(e),before);
  assert.equal(api.frame({...e,timelineMotion:{...e.timelineMotion,intensity:3}},.5,5,true).x,0);
 }
 console.log('Offline intensity verified: '+file);
}
