import api from './practiceHost';
global.TextEncoder=require('util').TextEncoder;
global.TextDecoder=require('util').TextDecoder;
beforeEach(()=>{localStorage.clear();document.body.replaceChildren();});
const rows=[{id:'p1',topic:'Observar',kind:'choice',options:['A','B'],correct:1},{id:'p2',topic:'Observar',kind:'true_false',options:['V','F'],correct:0},{id:'p3',topic:'Ouvir',kind:'order',options:['A','B','C'],correct:[1,0,2]},{id:'practice-summary',kind:'summary'}];
const plan={key:'course',revision:'r1',rows};
test('initial accuracy is never overwritten; coverage and current results are separate and item weighted',()=>{
 const core=api.create(plan);expect(core.report()).toMatchObject({answered:0,total:3,percent:null,latestPercent:null});
 expect(core.answer('p1',0,'one')).toBe(true);expect(core.answer('p1',1,'two')).toBe(true);
 expect(core.answer('p1',1,'two')).toBe(false);
 core.answer('p2',0,'three');core.answer('p3',[1,0,2],'four');
 expect(core.report()).toMatchObject({answered:3,total:3,percent:67,latestPercent:100});
 expect(core.report().topics).toEqual([{topic:'Observar',total:2,answered:2,first:1,last:2,percent:50,latestPercent:100,review:true},{topic:'Ouvir',total:1,answered:1,first:1,last:1,percent:100,latestPercent:100,review:false}]);
 expect(api.create(plan,core.state()).report()).toEqual(core.report());
 const state=core.state();state.p1.first=true;expect(core.report().percent).toBe(67);
});
test('invalid answers and malformed stored records never count as evidence',()=>{
 const core=api.create(plan,{p1:{first:true,last:true,count:0,token:'x'}});
 for(const [id,answer] of [['missing',0],['p1',true],['p1',4],['p3',[1,1,2]],['practice-summary',0]])expect(core.answer(id,answer,'x')).toBe(false);
 expect(core.report().answered).toBe(0);core.answer('p1',1,'x');
 expect(core.report().topics[0].review).toBe(true);expect(core.report().topics[1].percent).toBeNull();
});
test('host trusts only matching iframe source; preserves suspend data and never changes formal scores',()=>{
 const iframe=document.createElement('iframe');iframe.setAttribute('srcdoc','<script id="practice-data" type="application/json">{"id":"p1","courseKey":"course"}</script>');document.body.append(iframe);
 const posted=jest.spyOn(iframe.contentWindow,'postMessage');let suspend=JSON.stringify({guidedPath:{keep:true}});
 const lms={LMSGetValue:jest.fn(k=>k==='cmi.core.student_id'?'learner':suspend),LMSSetValue:jest.fn((k,v)=>{suspend=v;return 'true';}),LMSCommit:jest.fn(()=> 'true')};
 window.ScormAPI={isInitialized:()=>true,getAPI:()=>lms};localStorage.clear();
 const host=api.mount(plan);
 const send=(source,data)=>window.dispatchEvent(new MessageEvent('message',{source,data}));
 send(window,{type:'scormify-practice-answer',id:'p1',answer:1,token:'one'});expect(lms.LMSSetValue).not.toHaveBeenCalled();
 send(iframe.contentWindow,{type:'scormify-practice-answer',id:'p1',answer:1,token:'one'});
 expect(lms.LMSSetValue.mock.calls.map(([key])=>key)).toEqual(['cmi.suspend_data']);expect(JSON.parse(suspend).guidedPath).toEqual({keep:true});
 expect(posted.mock.calls.pop()[0].report).toMatchObject({answered:1,percent:100});host.destroy();
 const preview=api.mount(plan,{preview:true});send(iframe.contentWindow,{type:'scormify-practice-ready',id:'p1'});expect(posted.mock.calls.pop()[0].report.answered).toBe(0);preview.destroy();iframe.remove();delete window.ScormAPI;
});
test('LMS full resume storage warns without overwriting existing information',()=>{
 const iframe=document.createElement('iframe');iframe.setAttribute('srcdoc','<script id="practice-data" type="application/json">{"id":"p1","courseKey":"course"}</script>');document.body.append(iframe);const posted=jest.spyOn(iframe.contentWindow,'postMessage');
 const lms={LMSGetValue:k=>k==='cmi.core.student_id'?'full':JSON.stringify({other:'x'.repeat(3900)}),LMSSetValue:jest.fn(),LMSCommit:jest.fn()};window.ScormAPI={isInitialized:()=>true,getAPI:()=>lms};
 const host=api.mount(plan);window.dispatchEvent(new MessageEvent('message',{source:iframe.contentWindow,data:{type:'scormify-practice-answer',id:'p1',answer:1,token:'one'}}));
 expect(lms.LMSSetValue).not.toHaveBeenCalled();expect(posted.mock.calls.pop()[0].warning).toContain('LMS');host.destroy();iframe.remove();delete window.ScormAPI;
});
test('single-page data URL frames use the same authenticated handshake as srcdoc frames',()=>{
 const iframe=document.createElement('iframe');iframe.src='data:text/html;charset=utf-8;base64,'+btoa('<script id="practice-data" type="application/json">{"id":"p1","courseKey":"course"}</script>');document.body.append(iframe);const posted=jest.spyOn(iframe.contentWindow,'postMessage');
 const host=api.mount(plan,{preview:true});window.dispatchEvent(new MessageEvent('message',{source:iframe.contentWindow,data:{type:'scormify-practice-answer',id:'p1',answer:1,token:'data-url'}}));
 expect(posted.mock.calls.pop()[0].report).toMatchObject({answered:1,percent:100});host.destroy();iframe.remove();
});

test.each(['HTML','SCORM'])('%s resume hides legacy feedback but keeps topic history and first attempt',format=>{
 const iframe=document.createElement('iframe');iframe.setAttribute('srcdoc','<script id="practice-data" type="application/json">{"id":"p1","courseKey":"course"}</script>');document.body.append(iframe);
 const posted=jest.spyOn(iframe.contentWindow,'postMessage');
 const saved={p1:{first:false,last:true,count:2,token:'old'}};
 const key='practice-course:course:r1:'+(format==='SCORM'?'learner':'local');
 let suspend=JSON.stringify({other:{keep:true},practicePauses:{revision:'r1',state:saved}});
 localStorage.setItem(key,JSON.stringify(saved));
 const lms={LMSGetValue:k=>k==='cmi.core.student_id'?'learner':suspend,LMSSetValue:jest.fn((k,v)=>{suspend=v;return 'true';}),LMSCommit:jest.fn(()=> 'true')};
 if(format==='SCORM')window.ScormAPI={isInitialized:()=>true,getAPI:()=>lms};
 const host=api.mount(plan);
 const send=data=>window.dispatchEvent(new MessageEvent('message',{source:iframe.contentWindow,data:{id:'p1',...data}}));
 send({type:'scormify-practice-ready'});
 let result=posted.mock.calls.pop()[0];expect(result.state.p1).toBeUndefined();
 expect(result.report).toMatchObject({answered:1,percent:0,latestPercent:100});
 expect(JSON.parse(localStorage.getItem(key))).toEqual(saved);expect(lms.LMSSetValue).not.toHaveBeenCalled();
 send({type:'scormify-practice-answer',answer:9,token:'invalid'});
 expect(posted.mock.calls.pop()[0].state.p1).toBeUndefined();
 send({type:'scormify-practice-answer',answer:1,token:'current'});
 result=posted.mock.calls.pop()[0];expect(result.state.p1).toEqual({first:false,last:true,count:3,token:'current'});
 expect(result.report).toMatchObject({answered:1,percent:0,latestPercent:100});
 send({type:'scormify-practice-ready'});
 result=posted.mock.calls.pop()[0];expect(result.state.p1).toBeUndefined();expect(result.report.answered).toBe(1);
 expect(JSON.parse(localStorage.getItem(key)).p1.count).toBe(3);
 if(format==='SCORM')expect(JSON.parse(suspend).other).toEqual({keep:true});
 host.destroy();iframe.remove();delete window.ScormAPI;
});
