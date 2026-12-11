(function(root,factory){var api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.ScormifyPractice=api;
 if(typeof document!=='undefined'){function boot(){var data=document.getElementById('practice-plan');if(data&&!root.__practiceHost)try{root.__practiceHost=api.mount(JSON.parse(data.textContent));}catch(_){}}if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot,{once:true});else boot();}
})(typeof window==='undefined'?globalThis:window,function(){'use strict';
 function create(plan,saved){
  var rows=plan.rows.filter(function(r){return r.kind!=='summary';}),state=Object.create(null);
  rows.forEach(function(r){var s=saved&&saved[r.id];if(s&&typeof s.first==='boolean'&&typeof s.last==='boolean'&&Number.isInteger(s.count)&&s.count>=1&&s.count<=1000&&typeof s.token==='string'&&s.token.length<100)state[r.id]={first:s.first,last:s.last,count:s.count,token:s.token};});
  function answer(id,value,token){var row=rows.find(function(r){return r.id===id;});if(!row||typeof token!=='string'||token.length>99||!token)return false;
   if(state[id]&&state[id].token===token)return false;
   var valid=row.kind==='order'?Array.isArray(value)&&value.length===row.options.length&&value.every(Number.isInteger)&&new Set(value).size===value.length&&value.every(function(v){return v>=0&&v<row.options.length;}):Number.isInteger(value)&&value>=0&&value<row.options.length;
   if(!valid)return false;var correct=JSON.stringify(value)===JSON.stringify(row.correct),old=state[id];
   state[id]={first:old?old.first:correct,last:correct,count:Math.min(1000,(old?old.count:0)+1),token:token};return true;
  }
  function report(){var groups=Object.create(null);rows.forEach(function(r){var g=groups[r.topic]||(groups[r.topic]={topic:r.topic,total:0,answered:0,first:0,last:0});g.total++;var s=state[r.id];if(s){g.answered++;g.first+=Number(s.first);g.last+=Number(s.last);}});
   var topics=Object.values(groups),answered=topics.reduce(function(n,g){return n+g.answered;},0),first=topics.reduce(function(n,g){return n+g.first;},0),last=topics.reduce(function(n,g){return n+g.last;},0);
   function pct(n,d){return d?Math.round(100*n/d):null;}topics.forEach(function(g){g.percent=pct(g.first,g.answered);g.latestPercent=pct(g.last,g.answered);g.review=g.answered<g.total||g.first<g.answered;});
   return {total:rows.length,answered:answered,percent:pct(first,answered),latestPercent:pct(last,answered),topics:topics};
  }
  return {answer:answer,report:report,state:function(){return JSON.parse(JSON.stringify(state));}};
 }
 function mount(plan,options){options=options||{};var lms=null,storageOK=true,lmsOK=true,key='',engine=null,active=true;
  function initialize(){var api=null,learner='local';try{if(!options.preview&&window.ScormAPI&&window.ScormAPI.isInitialized())api=window.ScormAPI.getAPI();if(api)learner=String(api.LMSGetValue('cmi.core.student_id')||'anonymous');}catch(_){}
   var nextKey=(options.preview?'practice-preview:':'practice-course:')+plan.key+':'+plan.revision+':'+learner;
   if(engine&&key===nextKey&&lms===api)return;lms=api;key=nextKey;var saved=null;
   try{saved=JSON.parse(localStorage.getItem(key)||'null');}catch(_){storageOK=false;}
   if(lms)try{var data=JSON.parse(lms.LMSGetValue('cmi.suspend_data')||'{}');if(data.practicePauses&&data.practicePauses.revision===plan.revision)saved=data.practicePauses.state;}catch(_){lmsOK=false;}
   engine=create(plan,saved);
  }
  function persist(){try{localStorage.setItem(key,JSON.stringify(engine.state()));storageOK=true;}catch(_){storageOK=false;}
   if(lms)try{var all=JSON.parse(lms.LMSGetValue('cmi.suspend_data')||'{}');if(!all||typeof all!=='object'||Array.isArray(all))throw Error();all.practicePauses={revision:plan.revision,state:engine.state()};var text=JSON.stringify(all);if(new TextEncoder().encode(text).length>3800)throw Error();lmsOK=String(lms.LMSSetValue('cmi.suspend_data',text))==='true'&&String(lms.LMSCommit(''))==='true';}catch(_){lmsOK=false;}
  }
  // Stored outcomes belong to the topic report, not to a new visit's feedback.
  // Mask the current item until this document submits, including legacy widgets
  // already saved in courses. Never erase or change the persisted engine state.
  var revealed=new WeakSet();
  function send(frame,id){var visible=engine.state();if(!revealed.has(frame))delete visible[id];frame.contentWindow.postMessage({type:'scormify-practice-state',id:id,state:visible,report:engine.report(),warning:!storageOK?'O navegador não confirmou a gravação das respostas.':!lmsOK?'O LMS não confirmou a retomada das pausas. Mantenha esta janela aberta.':''},'*');}
  var frames=new WeakMap();
  function frameSpec(f){var raw=f.getAttribute('srcdoc')||'',src=f.getAttribute('src')||'',prior=frames.get(f);if(prior&&prior.raw===raw&&prior.src===src)return prior.spec;
   try{if(!raw&&/^data:text\/html[^,]*;base64,/i.test(src)&&src.length<350000){var encoded=atob(src.slice(src.indexOf(',')+1));raw=new TextDecoder().decode(Uint8Array.from(encoded,function(c){return c.charCodeAt(0);}));}
    if(raw.length>250000)return null;var data=new DOMParser().parseFromString(raw,'text/html').getElementById('practice-data'),spec=data&&JSON.parse(data.textContent);frames.set(f,{raw:f.getAttribute('srcdoc')||'',src:src,spec:spec});return spec;
   }catch(_){return null;}}
  function trusted(event,id){return Array.from(document.querySelectorAll('iframe')).find(function(f){var spec=f.contentWindow===event.source&&frameSpec(f);return spec&&spec.id===id&&spec.courseKey===plan.key;});}
  function message(event){if(!active)return;var m=event.data;if(!m||!['scormify-practice-ready','scormify-practice-answer'].includes(m.type)||typeof m.id!=='string')return;var row=plan.rows.find(function(r){return r.id===m.id;}),frame=row&&trusted(event,m.id);if(!frame)return;
   initialize();
   if(m.type==='scormify-practice-ready')revealed.delete(frame);
   if(m.type==='scormify-practice-answer'&&engine.answer(m.id,m.answer,m.token)){revealed.add(frame);persist();}
   send(frame,m.id);
   document.querySelectorAll('iframe').forEach(function(f){if(f===frame)return;var spec=frameSpec(f);if(spec&&spec.courseKey===plan.key&&plan.rows.some(function(r){return r.id===spec.id;}))try{send(f,spec.id);}catch(_){}});
  }
  window.addEventListener('message',message);
  return {destroy:function(){active=false;window.removeEventListener('message',message);}};
 }
 return {create:create,mount:mount};
});
