// Verify the exact runtime embedded in each generated export, offline.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
for(const file of process.argv.slice(2)){
 const html=fs.readFileSync(file,'utf8'),match=html.match(/<script id="scormify-timeline-motion">([\s\S]*?)<\/script>/);
 assert(match,'timeline runtime missing: '+file);
 const context={window:{},atob:s=>Buffer.from(s,'base64').toString('binary')};vm.runInNewContext(match[1],context);
 const api=context.window.ScormifyTimelineMotion;
 assert(api.entrances.some(([id])=>id==='expand'));assert(api.exits.some(([id])=>id==='down'));
 for(const [emphasis] of api.emphases){
  const e={type:'html',htmlContent:'<p><strong>Original</strong></p>',startTime:1.8,endTime:5,timelineMotion:{version:1,entrance:'zoom',exit:'right',emphasis,duration:2.8}};
  const before=JSON.stringify(e),t=api.timing(e,5);
  assert(Math.abs(t.entranceDuration-1.1)<1e-9);assert.equal(t.emphasisDuration,1);
  const f=api.frame(e,3.15,5,false);assert.equal(f.opacity,1);
  if(emphasis==='pulse')assert(f.scale>1);if(emphasis==='float')assert(f.y<0);if(emphasis==='sway')assert(f.rotation!==0);
  assert.equal(api.frame(e,5,5,false).opacity,0);assert.equal(JSON.stringify(e),before);
  assert.equal(api.frame(e,3.15,5,true).scale,1);
 }
 console.log('Embedded timeline budget verified: '+file);
}
