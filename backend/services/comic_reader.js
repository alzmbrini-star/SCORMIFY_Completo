(()=>{'use strict';
const screens=Array.from(document.querySelectorAll('.screen'));
const artDialog=document.getElementById('art-dialog');
document.querySelectorAll('.art img').forEach(image=>{
 const open=()=>{const full=document.createElement('img');full.src=image.src;full.alt=image.alt;artDialog.querySelector('.full-art').replaceChildren(full);artDialog.showModal();};
 image.addEventListener('click',open);image.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();open();}});
});
document.getElementById('close-art').addEventListener('click',()=>artDialog.close());
const previous=document.getElementById('previous'),next=document.getElementById('next'),reading=document.getElementById('reading');
let current=0;
function show(index){current=index;screens.forEach((screen,i)=>{screen.hidden=i!==index;});reading.scrollTop=0;previous.disabled=index===0;next.disabled=index===screens.length-1;document.getElementById('stage').textContent=screens[index].dataset.stage;document.getElementById('position').textContent=(index+1)+' / '+screens.length+' · '+screens[index].dataset.stage;next.textContent=index===screens.length-1?'Leitura concluída ✓':screens[index+1].dataset.stage==='Pratique'?'Conferir entendimento →':'Continuar leitura →';}
previous.addEventListener('click',()=>show(Math.max(0,current-1)));
next.addEventListener('click',()=>show(Math.min(screens.length-1,current+1)));
document.querySelectorAll('.practice').forEach(screen=>{
 const spec=questions[Number(screen.dataset.question)],check=screen.querySelector('.check'),feedback=screen.querySelector('.feedback');
 screen.addEventListener('change',()=>{check.disabled=!screen.querySelector('input:checked');feedback.hidden=true;});
 check.addEventListener('click',()=>{const selected=screen.querySelector('input:checked');if(!selected)return;const i=Number(selected.value);feedback.textContent=spec.choices[i].feedback;feedback.classList.toggle('wrong',i!==spec.correct);feedback.hidden=false;});
 screen.querySelector('.reset').addEventListener('click',()=>{screen.querySelectorAll('input').forEach(input=>{input.checked=false;});check.disabled=true;feedback.hidden=true;feedback.textContent='';});
});
show(0);
})();
