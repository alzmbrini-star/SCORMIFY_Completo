import motion from './timelineMotion';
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
