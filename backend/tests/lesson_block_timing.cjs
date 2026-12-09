// Exercise the exact embedded export runtime without network, media or course writes.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(require('path').join(__dirname,'../services/export_assets/lesson-block-motion.js'),'utf8');
function run(config){
 const calls=[],listeners={};
 const element=()=>({style:{},getBoundingClientRect:()=>({top:0,bottom:100}),animate:(frames,options)=>{calls.push({frames,options});return {pause(){},cancel(){}};}});
 const blocks=[element(),element(),element()],picture=element();
 const main={dataset:{},querySelectorAll:()=>blocks,querySelector:s=>s==='.ax-grid>.astryx-card'?picture:null};
 const window={parent:{postMessage(){}},matchMedia:()=>({matches:false}),addEventListener:(event,fn)=>{(listeners[event]??=[]).push(fn);}};
 vm.runInNewContext(source,{window,document:{images:[],readyState:'complete',querySelector:()=>main,getElementById:()=>({textContent:JSON.stringify(config)})},setTimeout:()=>{},requestAnimationFrame:fn=>fn()});
 return calls;
}
const tuned=run({direction:'left',duration:2,titleDuration:2,imageDuration:2,stagger:.6});
assert.deepEqual(tuned.map(x=>x.options.duration),[2000,2000,2000,2000]);
assert.deepEqual(tuned.slice(0,3).map(x=>x.options.delay),[0,600,1200]);
assert.equal(tuned[0].frames[0].transform,'translate(-14px,0px)');
assert.deepEqual(run({}).map(x=>x.options.duration),[900,850,850,1000]);
assert.deepEqual(run({duration:NaN,stagger:-1}).slice(0,3).map(x=>x.options.delay),[0,220,440]);
assert.deepEqual(run({stagger:0}).slice(0,3).map(x=>x.options.delay),[0,0,0]);
console.log('Export runtime: custom durations, stagger, direction, zero interval and safe legacy defaults passed.');
