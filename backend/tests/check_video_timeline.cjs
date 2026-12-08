const fs=require('fs'),vm=require('vm'),assert=require('assert');
for(const file of process.argv.slice(2)){
 const html=fs.readFileSync(file,'utf8'),match=html.match(/<script id="scormify-timeline-motion">([\s\S]*?)<\/script>/);
 assert(match,'Missing runtime: '+file);
 const context={window:{}};vm.runInNewContext(match[1],context);const api=context.window.ScormifyTimelineMotion;
 for(const media of [{src:'data:video/mp4;base64,AAAA'},{embedUrl:'https://iframe.mediadelivery.net/embed/1/2?token=fixture-only&expires=123'}]){
  const e={type:'video',...media,muted:false,controls:true,startTime:1,endTime:5,timelineMotion:{version:1,entrance:'left',emphasis:'pulse',exit:'right',duration:1,intensity:2}},before=JSON.stringify(e);
  assert(api.enabled(e));assert.equal(api.frame(e,1.5,6,false).x,-30);assert.equal(api.frame(e,5,6,false).opacity,0);
  assert(!api.enabled({...e,videoQuizConfig:{}}));assert(!api.enabled({...e,source:'slidekiln'}));assert.equal(JSON.stringify(e),before);
 }
 assert(html.includes('ScormifyTimelineMotion.mount') || html.includes('scripts/player.js'));
 console.log('Video container motion verified: '+file);
}
