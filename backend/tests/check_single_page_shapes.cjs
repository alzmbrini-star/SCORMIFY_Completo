// Real generated Single Page documents, deterministic frames, all offline.
const fs=require('fs'),path=require('path'),assert=require('assert');
let lib;try{lib=require('../../frontend/node_modules/jsdom');}catch(e){const store=path.resolve(__dirname,'../../frontend/node_modules/.pnpm');lib=require(path.join(store,fs.readdirSync(store).find(x=>x.startsWith('jsdom@')),'node_modules/jsdom'));}
async function check(file){
 const errors=[],vc=new lib.VirtualConsole();vc.on('jsdomError',e=>{if(!/CSS|not implemented|Could not load/i.test(e.message))errors.push(e.message);});
 let now=0,frames=new Map(),seq=0;
 const dom=new lib.JSDOM(fs.readFileSync(file,'utf8'),{url:'https://offline.invalid/',runScripts:'dangerously',virtualConsole:vc,beforeParse(w){
  w.TextEncoder=TextEncoder;w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=()=>{};w.matchMedia=()=>({matches:false});
  w.performance.now=()=>now;w.requestAnimationFrame=fn=>{frames.set(++seq,fn);return seq};w.cancelAnimationFrame=id=>frames.delete(id);
  w.fetch=()=>Promise.reject(Error('Network disabled'));
 }});
 try{
  await new Promise(r=>dom.window.addEventListener('load',r,{once:true}));
  const w=dom.window,d=w.document,section=d.querySelector('.sp-section'),svg=section.querySelector('[data-sp-shapes]');
  assert(svg);assert.equal(svg.querySelectorAll('[data-sp-annotation]').length,3);
  assert(svg.querySelector('rect[fill="#2563eb"]'));assert(svg.querySelector('ellipse[fill="#0891b2"]'));
  const shape=svg.querySelector('[data-sp-annotation]');
  w.ScormifySinglePageShapes.start(section);
  assert.equal(shape.style.opacity,'0');
  now=1500;const callbacks=[...frames.values()];frames.clear();callbacks.forEach(fn=>fn(now));
  assert.equal(shape.style.transformOrigin,'250px 230px');assert.equal(Number(shape.style.opacity),.75);
  assert(shape.style.transform.includes('scale(0.9375)'));
  const interactive=d.querySelector('#preserved')||Array.from(d.querySelectorAll('iframe')).map(f=>f.contentDocument?.querySelector('#preserved')).find(Boolean);
  // Some HTML activities are sandboxed iframes; their original authored markup must remain unchanged.
  if(interactive){interactive.click();assert.equal(interactive.textContent,'Interação preservada');}
  else assert(Array.from(d.querySelectorAll('iframe')).some(f=>(f.getAttribute('srcdoc')||'').includes('Testar interação')));
  const before=section.getAttribute('data-locked'),progress=d.querySelector('.sp-timeline-progress-bar')?.style.width;
  section.querySelector('.sp-replay-shapes').click();assert.equal(shape.style.opacity,'0');
  assert.equal(section.getAttribute('data-locked'),before);assert.equal(d.querySelector('.sp-timeline-progress-bar')?.style.width,progress);
  w.matchMedia=()=>({matches:true});now=3000;const reduced=[...frames.values()];frames.clear();reduced.forEach(fn=>fn(now));
  assert(shape.style.transform.includes('scale(1)'));assert.equal(shape.style.opacity,'1');
  assert.equal(errors.length,0,errors.join(';'));
 }finally{dom.window.close();}
}
(async()=>{for(const file of process.argv.slice(2))await check(file);console.log('Single Page HTML/SCORM fill, timing, motion, replay, reduced motion and preserved interaction passed.');})().catch(e=>{console.error(e);process.exitCode=1;});
