const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(require('path').join(__dirname,'../services/export_assets/lesson-block-single-page.js'),'utf8');
const events={},sent=[],jobs=new Map();let id=0,observer;
const frame={dataset:{lessonClockLoaded:'1'},contentWindow:{postMessage:m=>sent.push(m)},addEventListener:(e,f)=>events[e]=f};
const document={readyState:'complete',hidden:false,querySelectorAll:()=>[frame],addEventListener:(e,f)=>events[e]=f};
vm.runInNewContext(source,{document,IntersectionObserver:class{constructor(fn){observer=fn;}observe(){}},requestAnimationFrame:fn=>{jobs.set(++id,fn);return id;},cancelAnimationFrame:i=>jobs.delete(i)});
assert.equal(jobs.size,0);observer([{isIntersecting:true}]);
function tick(t){const f=[...jobs.values()][0];jobs.clear();f(t);}
tick(1000);tick(1600);assert.equal(sent.at(-1).time,.6);
observer([{isIntersecting:false}]);assert.equal(jobs.size,0);assert.equal(sent.at(-1).playing,false);
observer([{isIntersecting:true}]);tick(5000);tick(5400);assert.equal(sent.at(-1).time,1);
document.hidden=true;events.visibilitychange();assert.equal(jobs.size,0);
events.load();assert.equal(sent.at(-1).time,0);
console.log('Single-page clock: waits for visibility, pauses, resumes, honors hidden tab and resets on frame load.');
