// Execute real export scripts offline; no provider, production course or LMS.
const fs=require('fs'),path=require('path'),assert=require('assert');
let lib;try{lib=require('../../frontend/node_modules/jsdom');}catch(e){const store=path.resolve(__dirname,'../../frontend/node_modules/.pnpm');lib=require(path.join(store,fs.readdirSync(store).find(x=>x.startsWith('jsdom@')),'node_modules/jsdom'));}
async function verify(file){
 const packaged=file.endsWith('index.html'),errors=[];let html=fs.readFileSync(file,'utf8');
 if(packaged)html=html.replace(/<script\b[^>]*\bsrc="([^"]+)"[^>]*>\s*<\/script>/gi,(all,src)=>{
  const target=path.resolve(path.dirname(file),src.split(/[?#]/)[0]);
  if(!target.startsWith(path.dirname(file)+path.sep)||!fs.existsSync(target))return '';
  return '<script>'+fs.readFileSync(target,'utf8').replace(/<\/script/gi,'<\\/script')+'</script>';
 });
 const vc=new lib.VirtualConsole();vc.on('jsdomError',e=>{if(!/CSS|not implemented/i.test(e.message))errors.push(e.message);});
 const dom=new lib.JSDOM(html,{url:'https://offline.invalid/course/',runScripts:'dangerously',virtualConsole:vc,beforeParse(w){
  w.TextEncoder=TextEncoder;w.HTMLElement.prototype.scrollIntoView=()=>{};w.scrollTo=()=>{};
  w.requestAnimationFrame=fn=>w.setTimeout(()=>fn(Date.now()),16);w.cancelAnimationFrame=id=>w.clearTimeout(id);
  w.fetch=src=>packaged&&/^course\.json(?:\?|$)/.test(String(src))?Promise.resolve({ok:true,json:()=>Promise.resolve(JSON.parse(fs.readFileSync(path.join(path.dirname(file),'course.json'),'utf8')))}):Promise.reject(Error('Network disabled'));
 }});
 try{
  await new Promise(r=>dom.window.addEventListener('load',r,{once:true}));await new Promise(r=>setTimeout(r,40));
  const w=dom.window,doc=w.document,player=packaged?w.CoursePlayer:w.Player,quiz=w.QuizController;
  const host=()=>doc.querySelector('.quiz-player-container');
  const text=()=>host().textContent;
  assert(host(),'quiz did not mount: '+errors.join(';'));
  assert(!doc.querySelector('.quiz-start-btn'),'launch cover remains');
  assert(text().includes('Pergunta um preservada'),'first question must open on initial slide: '+file+' '+text()+' '+errors.join(';'));
  assert(host().dataset.adaptiveActive==='false');
  quiz.selectAnswer('quiz','yes1');quiz.confirmAnswer('quiz');
  assert(text().includes('Correto'),'feedback missing');
  player.goTo(1);player.goTo(0);
  assert(text().includes('Explicação original'),'feedback lost after navigation');
  assert(host().querySelector('[onclick*="confirmAnswer"]')===null,'answer became confirmable twice');
  quiz.nextQuestion('quiz');assert(text().includes('Pergunta dois preservada'));
  quiz.selectAnswer('quiz','yes2');
  player.goTo(1);player.goTo(0);
  assert(text().includes('Pergunta dois preservada'),'question index reset');
  const confirm=host().querySelector('[onclick*="confirmAnswer"]');assert(!confirm.disabled,'selection lost');
  let reports=0,rewards=0;
  if(packaged)w.CoursePlayer.onQuizComplete=()=>reports++;
  w.Gamification={onQuizComplete:()=>rewards++};
  quiz.confirmAnswer('quiz');quiz.showResults('quiz');
  await new Promise(r=>setTimeout(r,550));
  assert(text().includes('10.0'),'score/result missing');
  const previousReports=reports,previousRewards=rewards;
  player.goTo(1);player.goTo(0);await new Promise(r=>setTimeout(r,550));
  assert(text().includes('10.0'),'results replaced by another attempt');
  assert.equal(reports,previousReports,'revisit reported score twice');assert.equal(rewards,previousRewards,'revisit awarded twice');
  quiz.restartQuiz('quiz');assert(text().includes('Pergunta um preservada'),'explicit retry must still work');
  player.goTo(1);player.goTo(0);assert(!text().includes('10.0'),'retry restored stale results');
  player.goTo(2);assert(text().includes('Pergunta um preservada'),'later quiz did not autostart');
  assert.equal(host().dataset.adaptiveActive,'true','adaptive mode lost');
  assert.equal(errors.length,0,errors.join(';'));
 }finally{dom.window.close();}
}
(async()=>{for(const file of process.argv.slice(2))await verify(file);console.log('Quiz exports: direct opening, navigation, feedback, results, retry and no duplicate scoring passed.');})().catch(e=>{console.error(e);process.exitCode=1;});
