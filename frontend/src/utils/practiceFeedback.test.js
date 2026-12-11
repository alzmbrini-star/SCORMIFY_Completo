const fs=require('fs'),path=require('path');
const runtime=fs.readFileSync(path.resolve(__dirname,'../../../backend/services/export_assets/practice-widget.js'),'utf8');
const common={id:'p',topic:'Empatia',prompt:'Aplique o conceito',options:['A','B','C'],correct:1,feedback:'Explicação que não deve aparecer antes de conferir.'};
beforeEach(()=>document.body.replaceChildren());

test.each(['choice','true_false','order'])('%s requires selection and Conferir even after a saved-state message',kind=>{
 const spec={...common,kind,...(kind==='order'?{correct:[2,0,1]}:{}),...(kind==='true_false'?{options:['Verdadeiro','Falso']}: {})};
 document.body.innerHTML='<main id="practice-app"></main><script id="practice-data" type="application/json"></script>';
 document.getElementById('practice-data').textContent=JSON.stringify(spec);
 const listeners={},parent={postMessage:jest.fn()},win={parent,addEventListener:(type,fn)=>{listeners[type]=fn;}};
 new Function('document','window','setInterval','clearInterval',runtime)(document,win,jest.fn(),jest.fn());
 const feedback=()=>document.querySelector('.practice-feedback');
 const receive=()=>listeners.message({source:parent,data:{type:'scormify-practice-state',id:'p',state:{p:{first:true,last:true,count:1,token:'old'}},report:{},warning:''}});
 expect(feedback()).toBeNull();receive();expect(feedback()).toBeNull();
 expect(document.querySelector('.practice-primary').disabled).toBe(true);
 const select=i=>document.querySelectorAll('.practice-options button')[i].click();
 if(kind==='order'){select(2);expect(document.querySelector('.practice-primary').disabled).toBe(true);select(0);select(1);}else select(1);
 expect(feedback()).toBeNull();document.querySelector('.practice-primary').click();
 expect(feedback().textContent).toContain(spec.feedback);expect(feedback().dataset.tone).toBe('success');
 receive();expect(feedback()).not.toBeNull();
 if(kind==='order')Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='Desfazer último passo').click();else select(0);
 expect(feedback()).toBeNull();receive();expect(feedback()).toBeNull();
});
