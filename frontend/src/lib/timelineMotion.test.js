import motion from './timelineMotion';

test('ordinary video files and embedded players opt in without touching media; interactive videos remain protected',()=>{
 for(const media of [{src:'assets/original.mp4'},{embedUrl:'https://iframe.mediadelivery.net/embed/1/2?token=preserved'}]){
  const e={id:'v',type:'video',...media,muted:false,controls:true,startTime:1,endTime:5,timelineMotion:{version:1,entrance:'left',emphasis:'pulse',exit:'right',duration:1,intensity:2}},before=JSON.stringify(e);
  expect(motion.supports(e)).toBe(true);expect(motion.frame(e,1.5,6,false)).toMatchObject({x:-30,opacity:.75});
  expect(motion.frame(e,0,6,false).opacity).toBe(0);expect(motion.frame(e,5,6,false).opacity).toBe(0);
  expect(JSON.stringify(e)).toBe(before);
  for(const patch of [{videoQuizConfig:{}},{source:'slidekiln'},{assessmentConfig:{}},{htmlContent:'<script id="video-quiz-data">{}</script>'}])expect(motion.supports({...e,...patch})).toBe(false);
 }
 expect(motion.enabled({type:'video',src:'old.mp4',animation:{effect:'fadeIn'}})).toBeFalsy();
});

test('intensity defaults preserve legacy frames exactly and change only gesture amplitudes',()=>{
 const e={type:'text',rotation:17,style:{opacity:.7},startTime:0,endTime:6,timelineMotion:{version:1,entrance:'diagonal',emphasis:'pulse',exit:'down',duration:1}},before=JSON.stringify(e);
 for(const time of [0,.25,1,1.5,3,5.5,6]){
  const original=motion.frame(e,time,6,false);
  expect(motion.frame({...e,timelineMotion:{...e.timelineMotion,intensity:1}},time,6,false)).toEqual(original);
  for(const strength of [.25,2,3]){
   const changed=motion.frame({...e,timelineMotion:{...e.timelineMotion,intensity:strength}},time,6,false);
   expect(changed.opacity).toBe(original.opacity);
   expect(changed.x).toBeCloseTo(original.x*strength);expect(changed.y).toBeCloseTo(original.y*strength);
   expect(changed.scale).toBeCloseTo(1+(original.scale-1)*strength);
   expect(changed.rotation).toBeCloseTo(17+(original.rotation-17)*strength);
  }
 }
 expect(JSON.stringify(e)).toBe(before);
 expect(motion.frame({...e,timelineMotion:{...e.timelineMotion,intensity:3}},.5,6,true)).toEqual(motion.frame(e,.5,6,true));
 expect(motion.intensity({intensity:'bad'})).toBe(1);expect(motion.intensity({intensity:Infinity})).toBe(1);
 expect(motion.intensity({intensity:999})).toBe(3);expect(motion.intensity({intensity:-1})).toBe(.25);
});
test('drawing shapes share effects around their center without changing points or stroke',()=>{
 for(const type of ['circle','rectangle']){
  const e={id:'draw',type,points:[{x:300,y:200},{x:100,y:80}],color:'#abcdef',strokeWidth:4,fillColor:'#123456',timelineMotion:{version:1,entrance:'zoom',emphasis:'pulse',duration:.5}};
  const before=JSON.stringify(e);
  expect(motion.supports(e)).toBe(true);expect(motion.annotationFill(e)).toBe('#123456');
  expect(motion.style(e,.25,6,false)).toMatchObject({transformOrigin:'200px 140px',transformBox:'view-box'});
  expect(motion.style(e,.25,6,true).transform).toContain('scale(1)');
  expect(JSON.stringify(e)).toBe(before);
 }
 for(const type of ['arrow','freehand','quiz'])expect(motion.supports({type,points:[{},{}]})).toBe(false);
 expect(motion.supports({type:'rectangle',points:[]})).toBe(false);
 for(const fillColor of [undefined,'none','red','#123456\" onclick=\"x'])expect(motion.annotationFill({fillColor})).toBe('none');
});
const rich='<p style="font-size:20px;color:#123456"><strong>Texto grande</strong> <a href="https://example.com">link</a></p>';
test('Chalk text with an older saved font helper remains animatable without rewriting HTML',()=>{
 const helper='<link data-scormify-editor-fonts rel="stylesheet" href="https://scormify-app.onrender.com/api/editor-fonts.css?v=chalk-v1">';
 const markup=helper+'<p style="font-family:&quot;Fredericka the Great&quot;,serif">Ação 🤝</p>';
 for(const htmlContent of [markup,'__B64__:'+btoa(unescape(encodeURIComponent(markup)))]){
  const e={type:'html',htmlContent,timelineMotion:{version:1,entrance:'left',duration:1}},before=JSON.stringify(e);
  expect(motion.supports(e)).toBe(true);expect(motion.frame(e,.5,5,false).x).toBe(-15);expect(JSON.stringify(e)).toBe(before);
 }
 for(const suffix of ['<button>Quiz</button>','<script>run()</script>','<div data-case-study="1">Case</div>','<iframe src="x"></iframe>'])expect(motion.supports({type:'html',htmlContent:markup+suffix})).toBe(false);
 expect(motion.supports({type:'html',htmlContent:helper.replace('rel="stylesheet"','onclick="run()" rel="stylesheet"')+rich})).toBe(false);
 expect(motion.supports({type:'html',htmlContent:markup,assessmentConfig:{}})).toBe(false);
});
test('formatted HTML fragments and legacy encoded exports opt in without rewriting markup',()=>{
 for(const htmlContent of [rich,'__B64__:'+btoa(rich)]){
  const e={type:'html',htmlContent,timelineMotion:{version:1,entrance:'left',duration:1}};
  const before=JSON.stringify(e);
  expect(motion.supports(e)).toBe(true);
  expect(motion.frame(e,.5,5,false).x).toBe(-15);
  expect(JSON.stringify(e)).toBe(before);
 }
 expect(motion.enabled({type:'html',htmlContent:rich})).toBeFalsy();
 expect(motion.supports({type:'html',htmlContent:'<strong>Texto formatado</strong>'})).toBe(true);
});
test('interactive HTML and unknown documents remain protected; cache follows edits',()=>{
 for(const htmlContent of ['<button>Quiz</button>','<p onclick="quiz()">Quiz</p>','<script>quiz()</script>','<!doctype html><html><body><p>App</p></body></html>','<div data-case-study="1">Case</div>']){
  expect(motion.supports({type:'html',htmlContent})).toBe(false);
 }
 for(const patch of [{source:'slidekiln'},{assessmentConfig:{}},{quizConfig:{}},{scenarioData:{}}]){
  expect(motion.supports({type:'html',htmlContent:rich,...patch})).toBe(false);
 }
 const e={type:'html',htmlContent:rich};expect(motion.supports(e)).toBe(true);
 e.htmlContent='<button>Quiz</button>';expect(motion.supports(e)).toBe(false);
 e.htmlContent='<html><body>Known</body></html>';e.didacticRichText=true;expect(motion.supports(e)).toBe(true);
 e.didacticRichText=false;expect(motion.supports(e)).toBe(false);
});
const element={type:'text',rotation:12,style:{opacity:.8},startTime:2,endTime:6,timelineMotion:{version:1,entrance:'left',exit:'fade',emphasis:'pulse',duration:.5}};
test('deterministic entrance, emphasis, exit and lifetime with scrub and replay',()=>{
  const before=JSON.stringify(element);
  expect(motion.frame(element,1,8,false).opacity).toBe(0);
  expect(motion.frame(element,2,8,false)).toMatchObject({opacity:0,x:-60,rotation:12});
  expect(motion.frame(element,2.25,8,false).x).toBe(-15);
  expect(motion.frame(element,3,8,false).scale).toBeCloseTo(1.06);
  expect(motion.frame(element,5.75,8,false).opacity).toBeCloseTo(.6);
  expect(motion.frame(element,6,8,false).opacity).toBe(0);
  expect(motion.frame(element,2.25,8,false)).toEqual(motion.frame(element,2.25,8,false));
  expect(JSON.stringify(element)).toBe(before);
});
test('reduced motion keeps rotation/opacity and timing, old courses opt out',()=>{
  expect(motion.frame(element,2.25,8,true)).toEqual({opacity:.8,x:0,y:0,scale:1,rotation:12});
  expect(motion.frame(element,1,8,true).opacity).toBe(0);
  expect(motion.enabled({type:'quiz',timelineMotion:{version:1}})).toBe(false);
  expect(motion.enabled({type:'image'})).toBeFalsy();
});
test('all presets produce finite deterministic frames and short clips clamp effects',()=>{
  for (const [entrance] of motion.entrances) for (const [exit] of motion.exits) {
    const e={...element,endTime:2.1,timelineMotion:{version:1,entrance,exit,duration:3}};
    for (const time of [0,2,2.025,2.05,2.075,2.1,9]) expect(Object.values(motion.frame(e,time,8,false)).every(Number.isFinite)).toBe(true);
  }
});
test('reserves the full pulse between long entrance/exit without changing authored settings',()=>{
 const e={type:'image',startTime:1.8,endTime:5,timelineMotion:{version:1,entrance:'zoom',emphasis:'pulse',exit:'right',duration:2.8}};
 const before=JSON.stringify(e),t=motion.timing(e,5);
 expect(t.entranceDuration).toBeCloseTo(1.1);expect(t.exitDuration).toBeCloseTo(1.1);expect(t.emphasisDuration).toBe(1);
 expect(t.adjusted).toBe(true);expect(t.short).toBe(false);
 expect(motion.frame(e,3.4,5,false)).toMatchObject({opacity:1,scale:1.06});
 expect(JSON.stringify(e)).toBe(before);
});
test('only real transitions consume time; short clips warn and omit too-fast emphasis',()=>{
 const m={version:1,entrance:'none',emphasis:'pulse',exit:'none',duration:2.8};
 const e={type:'text',endTime:3,timelineMotion:m};
 expect(motion.timing(e,3)).toMatchObject({entranceDuration:0,exitDuration:0,emphasisStart:0,emphasisDuration:1});
 expect(motion.frame(e,.5,3,false).scale).toBe(1.06);
 const short={...e,endTime:.8,timelineMotion:{...m,entrance:'fade',exit:'fade'}};
 expect(motion.timing(short,3)).toMatchObject({short:true,skipped:false});
 expect(motion.timing(short,3).emphasisDuration).toBeCloseTo(.6);
 const tiny={...short,endTime:.5};expect(motion.timing(tiny,3)).toMatchObject({short:true,skipped:true,emphasisDuration:0});
 expect(motion.frame(tiny,.25,3,false).scale).toBe(1);
});
test('all new emphasis presets settle once, honor reduced motion and have finite short-clip budgets',()=>{
 for(const [emphasis] of motion.emphases){
  const e={type:'image',rotation:12,style:{opacity:.8},endTime:5,timelineMotion:{version:1,entrance:'diagonal',exit:'up',emphasis,duration:2.8}};
  const t=motion.timing(e,5);
  for(const age of [0,.25,.5,.75,1]){
   const f=motion.frame(e,t.emphasisStart+age,5,false);expect(Object.values(f).every(Number.isFinite)).toBe(true);
   expect(motion.frame(e,t.emphasisStart+age,5,true)).toEqual({opacity:.8,x:0,y:0,scale:1,rotation:12});
  }
  expect(motion.frame(e,t.emphasisStart,5,false)).toEqual({opacity:.8,x:0,y:0,scale:1,rotation:12});
  const settled=motion.frame(e,t.emphasisStart+1,5,false);expect(settled.scale).toBe(1);expect(settled.y).toBe(0);expect(settled.rotation).toBe(12);
  for(const endTime of [0,.01,.1,.4,.6,.8,1,2,5]){
   const clip={...e,endTime},budget=motion.timing(clip,5);
   expect(budget.entranceDuration+budget.emphasisDuration+budget.exitDuration).toBeLessThanOrEqual(endTime+1e-9);
   expect(Object.values(motion.frame(clip,endTime/2,5,false)).every(Number.isFinite)).toBe(true);
  }
 }
 const e={type:'image',endTime:4,timelineMotion:{version:1,entrance:'expand',exit:'down',duration:1}};
 expect(motion.frame(e,.5,4,false).scale).toBeCloseTo(1.03);expect(motion.frame(e,3.5,4,false).y).toBe(10);
});

test('exported reading HTML holds after entrance but honors explicit exits and end times',()=>{
  const old=global.requestAnimationFrame;
  let scheduled;
  global.requestAnimationFrame=jest.fn(fn=>{scheduled=fn;});
  const now=performance.now();jest.spyOn(performance,'now').mockReturnValue(now);
  try {
    for(const config of [{},{endTime:5},{timelineMotion:{version:1,entrance:'fade',exit:'left',duration:.45}}]){
      const node=document.createElement('div');document.body.append(node);
      const e={type:'html',didacticRichText:true,timelineMotion:{version:1,entrance:'fade',exit:'none',duration:.45},...config};
      const before=JSON.stringify(e);motion.mount(node,e,5);
      expect(node.style.opacity).toBe('0');
      scheduled(now+225);expect(Number(node.style.opacity)).toBeCloseTo(.75);
      scheduled(now+6000);
      expect(node.style.visibility).toBe(Object.keys(config).length?'hidden':'visible');
      expect(JSON.stringify(e)).toBe(before);node.remove();
    }
  } finally {global.requestAnimationFrame=old;jest.restoreAllMocks();}
});

test('exported lesson blocks stay readable past slide duration and finish delayed entrances',()=>{
 const old=global.requestAnimationFrame;let scheduled;
 global.requestAnimationFrame=jest.fn(fn=>{scheduled=fn;});
 jest.spyOn(performance,'now').mockReturnValue(0);
 try{
  for(const patch of [{},{endTime:5},{timelineMotion:{version:1,entrance:'none',exit:'fade',duration:.45}}]){
   const node=document.createElement('div'),iframe=document.createElement('iframe');node.append(iframe);document.body.append(node);
   const sent=jest.spyOn(iframe.contentWindow,'postMessage');
   const e={type:'html',didacticRichText:true,_lessonBlockClock:true,lessonBlockMotion:{version:1},timelineMotion:{version:1,entrance:'none',exit:'none',duration:.45},...patch},before=JSON.stringify(e);
   motion.mount(node,e,5);
   window.dispatchEvent(new MessageEvent('message',{source:iframe.contentWindow,data:{type:'scormify-lesson-motion-ready'}}));
   for(const time of [0,16,32,6000,10000])scheduled(time);
   expect(node.style.visibility).toBe(Object.keys(patch).length?'hidden':'visible');
   if(!Object.keys(patch).length){
    expect(Number(node.style.opacity)).toBe(1);
    expect(sent.mock.calls.filter(([msg])=>msg.type==='scormify-lesson-motion-clock').pop()[0].time).toBeGreaterThan(5);
   }
   expect(JSON.stringify(e)).toBe(before);node.remove();scheduled(11000);sent.mockRestore();
  }
 }finally{global.requestAnimationFrame=old;jest.restoreAllMocks();}
});
