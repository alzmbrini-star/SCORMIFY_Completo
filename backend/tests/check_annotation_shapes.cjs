// Execute real local export players offline, never call providers or production.
const fs=require('fs'),path=require('path'),assert=require('assert');
let lib;try{lib=require('../../frontend/node_modules/jsdom');}catch(e){const store=path.resolve(__dirname,'../../frontend/node_modules/.pnpm');lib=require(path.join(store,fs.readdirSync(store).find(x=>x.startsWith('jsdom@')),'node_modules/jsdom'));}
async function check(file){
 const packaged=file.endsWith('index.html'),errors=[];let html=fs.readFileSync(file,'utf8');
 if(packaged)html=html.replace(/<script\b[^>]*\bsrc="([^"]+)"[^>]*>\s*<\/script>/gi,(all,src)=>{
  const target=path.resolve(path.dirname(file),src.split(/[?#]/)[0]);if(!target.startsWith(path.dirname(file)+path.sep)||!fs.existsSync(target))return '';
  return '<script>'+fs.readFileSync(target,'utf8').replace(/<\/script/gi,'<\\/script')+'</script>';
 });
 const vc=new lib.VirtualConsole();vc.on('jsdomError',e=>{if(!/CSS|not implemented/i.test(e.message))errors.push(e.message);});
 const dom=new lib.JSDOM(html,{url:'https://offline.invalid/course/',runScripts:'dangerously',virtualConsole:vc,beforeParse(w){
  w.TextEncoder=TextEncoder;w.HTMLElement.prototype.scrollIntoView=()=>{};w.scrollTo=()=>{};
  w.requestAnimationFrame=fn=>w.setTimeout(()=>fn(Date.now()),16);w.cancelAnimationFrame=id=>w.clearTimeout(id);
  w.fetch=src=>packaged&&/^course\.json(?:\?|$)/.test(String(src))?Promise.resolve({ok:true,json:()=>Promise.resolve(JSON.parse(fs.readFileSync(path.join(path.dirname(file),'course.json'),'utf8')))}):Promise.reject(Error('Network disabled'));
 }});
 try{
  await new Promise(r=>dom.window.addEventListener('load',r,{once:true}));await new Promise(r=>setTimeout(r,80));
  const d=dom.window.document,rect=d.querySelector('rect[fill="#123456"]'),circle=d.querySelector('ellipse[fill="#abcdef"]');
  assert(rect&&circle,'filled shapes missing '+file+' '+errors.join(';'));
  assert.equal(rect.getAttribute('stroke'),'#abcdef');assert.equal(rect.getAttribute('width'),'200');
  const target=packaged?rect.parentElement:rect;
  assert.equal(target.style.transformOrigin,'200px 140px');assert(target.style.transform.includes('scale('));
  assert(!d.querySelector('rect[x="500"]'),'export exclusion ignored');assert.equal(errors.length,0,errors.join(';'));
 }finally{dom.window.close();}
}
(async()=>{for(const f of process.argv.slice(2))await check(f);console.log('HTML/SCORM shape fill, stroke, geometry, effect center and exclusion verified offline.');})().catch(e=>{console.error(e);process.exitCode=1;});
