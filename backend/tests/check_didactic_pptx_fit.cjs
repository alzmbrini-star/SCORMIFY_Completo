const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(require('path').join(__dirname,'../services/export_assets/didactic-pptx-fit.js'),'utf8');
let width=100,height=32,queue=[],handlers={};
const node={style:{fontSize:'20px'},dataset:{}};
const scale=()=>Number((node.style.fontSize.match(/\* ([\d.]+)/)||[0,1])[1]);
const box={textContent:'Texto original',dataset:{},querySelectorAll:()=>[node],get clientWidth(){return width;},get clientHeight(){return height;},get scrollWidth(){return Math.max(width,120*scale());},get scrollHeight(){return Math.max(height,40*scale());}};
const document={readyState:'complete',documentElement:{},querySelectorAll:()=>[box]};
const context={document,window:{addEventListener:(name,cb)=>handlers[name]=cb},requestAnimationFrame:cb=>queue.push(cb)};
function flush(){while(queue.length)queue.shift()();}
vm.runInNewContext(source,context);flush();
assert(Number(box.dataset.pptxFit)>.79&&Number(box.dataset.pptxFit)<.83,'fit on first opening, not only on navigation');
assert.equal(node.dataset.pptxOriginalSize,'20px');
width=400;height=100;handlers.resize();flush();assert.equal(box.dataset.pptxFit,'1','restore authored size when it fits, never enlarge');
width=20;height=10;handlers.resize();flush();assert(Number(box.dataset.pptxFit)<.18,'resize still fits without modifying content');
assert.equal(box.textContent,'Texto original');assert.equal(node.dataset.pptxOriginalSize,'20px');
console.log('PPTX first-open fitting, resize and original typography preserved');
