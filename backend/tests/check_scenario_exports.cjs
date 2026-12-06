// Run actual exported scripts in an isolated DOM, without network or a real LMS.
const fs=require('fs'),path=require('path'),assert=require('assert');
let domLibrary;
try{domLibrary=require('../../frontend/node_modules/jsdom');}catch(e){
 const store=path.resolve(__dirname,'../../frontend/node_modules/.pnpm');
 const version=fs.readdirSync(store).find(name=>name.startsWith('jsdom@'));
 if(!version)throw e;
 domLibrary=require(path.join(store,version,'node_modules/jsdom'));
}
const {JSDOM,VirtualConsole}=domLibrary;
async function verify(file,packaged){
 let html=fs.readFileSync(file,'utf8');
 if(packaged)html=html.replace(/<script\b[^>]*\bsrc="([^"]+)"[^>]*>\s*<\/script>/gi,(all,src)=>{
  const target=path.resolve(path.dirname(file),src.split(/[?#]/)[0]);
  if(!target.startsWith(path.dirname(file)+path.sep))return '';
  // Disabled optional Tutor is not emitted in this fixture's package.
  if(path.basename(target)==='tutor.js'&&!fs.existsSync(target))return '';
  return '<script>'+fs.readFileSync(target,'utf8').replace(/<\/script/gi,'<\\/script')+'</script>';
 });
 const errors=[],sets=[];
 const vc=new VirtualConsole();vc.on('jsdomError',e=>{if(!/CSS|not implemented/i.test(e.message))errors.push(e.message);});
 const dom=new JSDOM(html,{url:'https://offline.invalid/course/',runScripts:'dangerously',virtualConsole:vc,
  beforeParse(win){win.requestAnimationFrame=fn=>win.setTimeout(()=>fn(Date.now()),16);win.cancelAnimationFrame=id=>win.clearTimeout(id);
   win.TextEncoder=TextEncoder;
   win.HTMLElement.prototype.scrollIntoView=()=>{};
   win.scrollTo=()=>{};win.fetch=src=>packaged&&/^course\.json(?:\?|$)/.test(String(src))
    ?Promise.resolve({ok:true,json:()=>Promise.resolve(JSON.parse(fs.readFileSync(path.join(path.dirname(file),'course.json'),'utf8')))})
    :Promise.reject(new Error('Network disabled'));
   win.API={LMSInitialize:()=> 'true',LMSFinish:()=> 'true',LMSCommit:()=> 'true',LMSGetLastError:()=> '0',LMSGetErrorString:()=>'',LMSGetDiagnostic:()=>'',LMSGetValue:()=>'',LMSSetValue:(key,value)=>{sets.push([key,value]);return 'true';}};
  }});
 try{
  await new Promise(resolve=>dom.window.addEventListener('load',resolve,{once:true}));
  await new Promise(resolve=>setTimeout(resolve,30));
  const doc=dom.window.document,host=doc.querySelector('.sc-story');
  assert(host,'first scene did not autostart: '+file+' '+errors.join(';'));
  assert(host.classList.contains('sc-dark'),'default contrast must be dark');
  assert(!doc.querySelector('.scenario-start-btn'),'launch cover remains');
  assert(host.textContent.includes('Escolha segura'),'decision text missing');
  assert(!sets.some(([k,v])=>k==='cmi.core.lesson_status'&&v==='completed'),'opening completed the course');
  host.querySelector('[data-testid="scenario-choice-0"]').click();
  host.querySelector('[data-testid="scenario-confirm-btn"]').click();
  assert(host.textContent.includes('Feedback preservado'),'feedback lost');
  assert(!sets.some(([k,v])=>k==='cmi.core.lesson_status'&&v==='completed'),'confirming before ending completed course');
  Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Continuar').click();
  assert(host.textContent.includes('SUA TRAJETÓRIA'),'ending not reachable');
  if(packaged){
   if(doc.querySelector('.sp-scenario')){
    assert(sets.some(([k,v])=>k==='cmi.suspend_data'&&Object.values(JSON.parse(v).quizScores||{}).some(score=>score.pct===100)),'scenario result not saved');
    dom.window.SP.advance();
   }else{
    assert(sets.some(([k,v])=>k==='cmi.core.score.raw'&&Number(v)===100),'scenario score not reported');
    const finish=Array.from(doc.querySelectorAll('button')).find(b=>b.textContent.includes('Concluir curso')&&!b.disabled);
    assert(finish,'explicit completion action missing');finish.click();
   }
   assert(sets.some(([k,v])=>k==='cmi.core.lesson_status'&&['completed','passed'].includes(v)),'SCORM completion not reported');
  }
  assert.equal(errors.length,0,errors.join(';'));
 }finally{dom.window.close();}
}
(async()=>{for(const file of process.argv.slice(2))await verify(file,file.endsWith('index.html'));console.log('HTML/SCORM: autostart, dark contrast, decisions, feedback and completion passed.');})().catch(e=>{console.error(e);process.exitCode=1;});
