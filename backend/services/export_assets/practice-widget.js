(function(){'use strict';var spec=JSON.parse(document.getElementById('practice-data').textContent),app=document.getElementById('practice-app'),choice=null,order=[],state={},report=null,warning='',local=null,pending=false,connected=false;
 function el(tag,text,parent){var n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(parent)parent.appendChild(n);return n;}
 function button(text,fn,parent){var b=el('button',text,parent);b.type='button';b.dataset.focus=text;b.onclick=fn;return b;}
 function post(type,extra){window.parent.postMessage(Object.assign({type:type,id:spec.id},extra||{}),'*');}
 function percentage(value){return value===null?'Sem respostas':value+'%';}
 function draw(){var focus=document.activeElement&&document.activeElement.dataset.focus;app.replaceChildren();el('h1',spec.kind==='summary'?'Seu percurso de prática':'Pausa para praticar',app);
  el('small','Prática sem nota formal. Não substitui quizzes, avaliações com imagens ou cenários.',app);
  if(warning)el('p',warning,app).setAttribute('role','alert');
  if(spec.kind==='summary'){
   el('p','Veja o que já funcionou e escolha os assuntos que vale revisitar.',app).className='practice-hint';
   if(!report){el('p','Abra este resumo na prévia do curso ou no HTML/SCORM para acompanhar suas respostas.',app);return;}
   var stats=el('div',undefined,app);stats.className='practice-stats';
   [['Primeira tentativa',percentage(report.percent),'Seu ponto de partida, sem apagar as dificuldades iniciais.'],['Após novas tentativas',percentage(report.latestPercent),'Resultado atual nas pausas que você respondeu.'],['Cobertura',report.answered+' de '+report.total,'Pausas respondidas; as demais continuam pendentes.']].forEach(function(item){var card=el('div',undefined,stats);card.className='practice-stat';el('span',item[0],card);el('strong',item[1],card).className='practice-number';el('small',item[2],card);});
   el('p','Indicador de assimilação nas pausas = acertos na primeira tentativa ÷ pausas respondidas. Não comprova domínio, atenção ou retenção futura. Assuntos não respondidos não contam como assimilados.',app).className='practice-footnote';
   el('h2','Por onde continuar?',app);var topics=el('div',undefined,app);topics.className='practice-topics';
   report.topics.forEach(function(g){var section=el('section',undefined,topics),pill=el('span',g.answered===0?'Ainda não praticado':g.review?'Vale revisar':'Bom resultado nas pausas',section);pill.className='practice-pill';pill.dataset.review=String(g.review);el('h3',g.topic,section);el('p',percentage(g.percent)+' na primeira tentativa',section);var meter=el('div',undefined,section);meter.className='practice-meter';meter.setAttribute('aria-hidden','true');el('span',undefined,meter).style.width=(g.percent||0)+'%';el('small',g.answered+'/'+g.total+' respondidas · resultado atual '+percentage(g.latestPercent),section);el('p',g.answered===0?'Responda às pausas deste assunto para ter uma referência.':g.review?'Revisite a explicação e os exemplos. Houve uma dificuldade inicial ou ainda existem pausas pendentes.':'Você aplicou bem estes conceitos nas pausas respondidas. Retome-os quando precisar.',section).className='practice-hint';});return;
  }
  el('p',spec.topic,app).className='practice-kicker';el('h2',spec.prompt,app);el('p',spec.kind==='order'?'Selecione os cartões na ordem que faz sentido. Você pode desfazer antes de conferir.':'Escolha uma opção e confira a explicação. Errar aqui faz parte da prática.',app).className='practice-hint';
  var options=el('div',undefined,app);options.className='practice-options';
  spec.options.forEach(function(text,i){var b=button('',function(){if(spec.kind==='order'){if(!order.includes(i))order.push(i);}else choice=i;draw();},options);b.dataset.focus='option-'+i;el('span',spec.kind==='order'?(order.includes(i)?String(order.indexOf(i)+1):'○'):String.fromCharCode(65+i),b).className='option-letter';el('span',text,b);b.setAttribute('aria-pressed',String(spec.kind==='order'?order.includes(i):choice===i));b.disabled=pending;});
  if(spec.kind==='order'){button('Desfazer último passo',function(){order.pop();draw();},app).disabled=pending||!order.length;button('Recomeçar ordem',function(){order=[];draw();},app).disabled=pending;}
  var answer=spec.kind==='order'?order:choice,ready=spec.kind==='order'?order.length===spec.options.length:choice!==null;
  var submit=button(state[spec.id]?'Conferir nova tentativa':'Conferir minha resposta',function(){
   if(!ready||pending)return;var correct=JSON.stringify(answer)===JSON.stringify(spec.correct);local=correct;pending=window.parent!==window&&!spec.preview;
   post('scormify-practice-answer',{answer:answer,token:Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)});draw();
  },app);submit.disabled=!ready||pending;submit.className='practice-primary';submit.dataset.focus='submit';
  if(local!==null||state[spec.id]){var ok=local!==null?local:state[spec.id].last;var feedback=el('section',undefined,app);feedback.className='practice-feedback';feedback.dataset.tone=ok?'success':'review';feedback.setAttribute('role','status');el('h3',ok?'Boa aplicação do conceito!':'Vamos rever o conceito?',feedback);el('p',spec.feedback,feedback);el('p','Referência: '+(spec.kind==='order'?spec.correct.map(function(i){return spec.options[i];}).join(' → '):spec.options[spec.correct]),feedback);el('small','Você pode tentar novamente. A primeira resposta é preservada no resumo por assunto. Continue quando estiver pronto.',feedback);}
  if(focus){var next=Array.from(app.querySelectorAll('button')).find(function(b){return b.dataset.focus===focus;});if(next&&!next.disabled)next.focus({preventScroll:true});}
 }
 window.addEventListener('message',function(event){var m=event.data;if(event.source!==window.parent||!m||m.type!=='scormify-practice-state'||m.id!==spec.id)return;connected=true;state=m.state||{};report=m.report;warning=m.warning||'';pending=false;draw();});draw();post('scormify-practice-ready');
 // The host may initialize after this frame; retry the read-only handshake.
 var probes=0,timer=setInterval(function(){if(connected){clearInterval(timer);return;}post('scormify-practice-ready');if(++probes>=8)clearInterval(timer);},1000);
})();
