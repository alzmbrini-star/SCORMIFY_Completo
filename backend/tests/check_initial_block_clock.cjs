const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const source=fs.readFileSync(path.join(__dirname,'../services/export_assets/timeline-motion.js'),'utf8');
let jobs=[],listeners={},covered=true,hidden=false,posts=[];
const child={postMessage:m=>posts.push(m)},frame={contentWindow:child,addEventListener(){},removeEventListener(){}};
const node={isConnected:true,style:{},querySelector:()=>frame};
const document={get hidden(){return hidden;},getElementById:id=>id==='scormify-loader'?{loader:true}:null};
const window={addEventListener:(n,fn)=>listeners[n]=fn,removeEventListener:n=>delete listeners[n]};
const context={window,document,module:{exports:{}},performance:{now:()=>0},requestAnimationFrame:fn=>jobs.push(fn),getComputedStyle:()=>({display:'block',visibility:'visible',opacity:covered?'1':'0'}),matchMedia:()=>({matches:false})};
vm.runInNewContext(source,context);
const motion=context.module.exports;
const element={type:'html',didacticRichText:true,htmlContent:'<p>Texto original</p>',_lessonBlockClock:true,startTime:.55,endTime:5,timelineMotion:{version:1,entrance:'none',emphasis:'none',exit:'none',duration:.5}};
const before=JSON.stringify(element);
function tick(t){const fn=jobs.shift();assert(fn);fn(t);}
function clock(){return posts.filter(m=>m.type==='scormify-lesson-motion-clock').at(-1);}
motion.mount(node,element,5);
listeners.message({source:{},data:{type:'scormify-lesson-motion-ready'}});
covered=false;tick(1000);assert.equal(clock().time,0); // wrong source ignored
covered=true;listeners.message({source:child,data:{type:'scormify-lesson-motion-ready'}});
tick(2000);tick(8000);assert.equal(clock().time,0);assert.equal(clock().playing,false);
covered=false;tick(8100);tick(8500);assert.equal(clock().time,0);assert.equal(node.style.visibility,'hidden');
tick(9000);assert(Math.abs(clock().time-.35)<.001);assert.equal(node.style.visibility,'visible');
hidden=true;tick(9100);tick(19000);assert(Math.abs(clock().time-.35)<.001);
hidden=false;tick(19100);tick(19600);assert(Math.abs(clock().time-.85)<.001);
node.isConnected=false;tick(19700);assert.equal(jobs.length,0);assert(!listeners.message);
assert.equal(JSON.stringify(element),before);
console.log('Initial loader, ready handshake, authored start, tab pause and cleanup passed.');
