const fs=require('fs'),vm=require('vm'),assert=require('assert');
let frames=[],events={},active=[];
function node(){return {style:{},attrs:{},children:[],setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this.attrs[k]},hasAttribute(k){return k in this.attrs},appendChild(n){if(n.parent){const i=n.parent.children.indexOf(n);n.parent.children.splice(i,1);}this.children.push(n);n.parent=this;},get firstChild(){return this.children[0]}};}
function textFrame(width,height,boxes){
 const e=Object.assign(node(),{clientWidth:width,clientHeight:height});
 const runs=boxes.map(([offsetLeft,offsetTop,offsetWidth,offsetHeight])=>Object.assign(node(),{offsetLeft,offsetTop,offsetWidth,offsetHeight,closest:()=>e,style:{fontFamily:'Original'},href:'#original'}));
 runs.forEach(r=>e.appendChild(r));e.querySelectorAll=()=>runs;e.runs=runs;e.style.scale='-1 1';return e;
}
const title=textFrame(558,95,[[10,2,430,51],[10,48,400,51],[10,94,200,51]]),body=textFrame(436,235,[[34,4,350,26],[34,205,350,26]]);
const before=title.runs.map(r=>({...r.style,href:r.href}));active=[title,body];
const context={window:{SlideKiln:{on:(name,cb)=>events[name]=cb}},document:{readyState:'complete',querySelectorAll:()=>active,createElement:node},addEventListener:(name,cb)=>events[name]=cb,setTimeout:()=>{},requestAnimationFrame:cb=>frames.push(cb)};
vm.runInNewContext(fs.readFileSync(process.argv[2],'utf8'),context);
frames.splice(0).forEach(cb=>cb());assert.equal(title.children.length,1);assert.equal(body.children.length,2);
assert.equal(title.children[0].style.transform,'scale(0.655172)');assert(!body.attrs['data-sk-text-fit']);
assert.equal(title.style.scale,'-1 1');assert.deepEqual(title.runs.map(r=>({...r.style,href:r.href})),before);
events.slidechange();frames.splice(0).forEach(cb=>cb());assert.equal(title.children.length,1);assert.equal(title.children[0].children.length,3);
const hidden=textFrame(0,0,[[0,0,500,500]]);active=[hidden];events.slidechange();frames.splice(0).forEach(cb=>cb());assert(!hidden.attrs['data-sk-text-fit']);
console.log('Fit, idempotence, links, font styles and flip preservation passed');
