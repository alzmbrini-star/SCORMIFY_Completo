const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
const path=require('path');
let JSDOM;
try { ({JSDOM}=require('jsdom')); }
catch (_) {
 const packages=path.resolve(__dirname,'../../frontend/node_modules/.pnpm');
 const installed=fs.readdirSync(packages).find(name=>name.startsWith('jsdom@'));
 ({JSDOM}=require(path.join(packages,installed,'node_modules/jsdom')));
}
const dom=new JSDOM('<div id="sidebar-content"></div><div id="sidebar-slides"></div>',{url:'file:///course/index.html',runScripts:'outside-only'});
const w=dom.window,ctx=dom.getInternalVMContext();
vm.runInContext(fs.readFileSync('services/export_assets/sidebar-thumbnails.js','utf8'),ctx);
const helper=w.ScormifySidebarThumbnails;
const fixtures=[
 {title:'Gamma atualizado',gammaSource:{elementId:'base'},elements:[{id:'overlay',type:'image',src:'assets/overlay.png',width:2000,height:2000},{id:'base',type:'image',src:'assets/gamma_refresh.webp',width:960,height:540}]},
 {title:'PPT',backgroundImage:'assets/ppt.png',elements:[]},
 {title:'Imagem',elements:[{type:'image',src:'assets/large.png',width:900,height:600}]},
 {title:'Avaliação',elements:[{type:'html',assessmentConfig:{questions:[{id:'q1',media:{kind:'image',url:'assets/question.webp'}}]}}]},
 {title:'<script>bad()</script>',elements:[{type:'quiz',quizConfig:{questionIds:['q1']}}]},
 {title:'HTML',elements:[{type:'html',htmlContent:'<script>window.bad=1</script><iframe src="https://not-requested.invalid"></iframe><img src="assets/html.webp">'}]}
];
const before=JSON.stringify(fixtures);
assert.equal(helper.source(fixtures[0]),'assets/gamma_refresh.webp');
assert.equal(helper.source(fixtures[1]),'assets/ppt.png');
assert.equal(helper.source(fixtures[2]),'assets/large.png');
assert.equal(helper.source(fixtures[3]),'assets/question.webp');
assert.equal(helper.source(fixtures[5]),'assets/html.webp');
assert.equal(helper.source({elements:[{type:'image',src:'javascript:alert(1)'}]}),'');
assert.equal(helper.source({elements:[{type:'image',src:'data:text/html,bad'}]}),'');
let thumb=helper.create(fixtures[0]);
assert.equal(thumb.querySelector('img').getAttribute('src'),'assets/gamma_refresh.webp');
assert.equal(thumb.querySelector('img').loading,'lazy');
thumb.querySelector('img').dispatchEvent(new w.Event('error'));
assert.equal(thumb.querySelector('img'),null);assert.ok(thumb.textContent.includes('Gamma'));
assert.equal(helper.create(fixtures[5]).querySelectorAll('iframe,script,video,audio').length,0);
assert.equal(w.bad,undefined);
w.course={slides:fixtures};w.currentSlide=0;w.visited=-1;
w.Player={goTo:i=>w.visited=i};w.goToSlide=i=>w.visited=i;
w.applySidebarStatus=(el,i)=>el.textContent=i===0?'Atual':'Pendente';
w.applyPendingSlideFilter=()=>{};
const html=fs.readFileSync(process.argv[2],'utf8');
const htmlFn=html.slice(html.indexOf('function renderSidebar()'),html.indexOf('function renderSlide(index)'));
vm.runInContext(htmlFn+';renderSidebar();',ctx);
assert.equal(w.document.querySelectorAll('#sidebar-content .export-slide-thumbnail').length,fixtures.length);
assert.equal(w.document.querySelectorAll('#sidebar-content script').length,0);
w.document.querySelectorAll('#sidebar-content .sidebar-item')[3].click();assert.equal(w.visited,3);
const script=fs.readFileSync('services/export_assets/player.js','utf8');
const scormFn=script.slice(script.indexOf('function renderSidebar()'),script.indexOf('function updateSidebar()'));
vm.runInContext(scormFn+';renderSidebar();',ctx);
assert.equal(w.document.querySelectorAll('#sidebar-slides .export-slide-thumbnail').length,fixtures.length);
w.document.querySelectorAll('#sidebar-slides .sidebar-slide-item')[4].click();assert.equal(w.visited,4);
assert.ok(w.document.querySelector('#sidebar-slides .sidebar-slide-status').textContent.includes('Atual'));
assert.equal(JSON.stringify(fixtures),before);
console.log('HTML/SCORM thumbnail sources, offline paths, click navigation, fallback, safety and preservation passed.');
