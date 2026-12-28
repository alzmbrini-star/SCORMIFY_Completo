(()=>{'use strict';
let screens=Array.from(document.querySelectorAll('.screen'));
const artDialog=document.getElementById('art-dialog');
document.querySelectorAll('.art img').forEach(image=>{
 const open=()=>{const full=document.createElement('img');full.src=image.src;full.alt=image.alt;artDialog.querySelector('.full-art').replaceChildren(full);artDialog.showModal();};
 image.addEventListener('click',open);image.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();open();}});
});
document.getElementById('close-art').addEventListener('click',()=>artDialog.close());
function fitBalloons(){
 const editorial=document.body.hasAttribute('data-comic-framing')&&innerWidth>850;
 document.querySelectorAll('.scene').forEach(scene=>{
  const group=scene.querySelector('.dialogues');if(!group)return;
  // Editorial rows have dedicated space above/below the dialogue. Still let
  // genuinely long copy split into a new reading page instead of clipping.
  scene.style.minHeight=Math.max(160,group.scrollHeight*(editorial?1.55:2.8))+'px';
 });
}
const previous=document.getElementById('previous'),next=document.getElementById('next'),reading=document.getElementById('reading');
let current=0;
function fitStory(screen){
 if(innerWidth<=850||!screen.classList.contains('story'))return;
 const comic=screen.querySelector('.comic');
 while(comic.children.length>1&&comic.scrollHeight>comic.clientHeight+3){
  const panels=Array.from(comic.children),half=Math.ceil(panels.length/2),section=document.createElement('section'),continuation=document.createElement('div');
  section.className='screen story';section.dataset.stage='História';section.hidden=true;
  const moved=panels.slice(half);moved.forEach(panel=>continuation.append(panel));
  comic.className='comic classic count-'+half;continuation.className='comic classic count-'+moved.length;
  section.append(continuation);screen.after(section);screens=Array.from(document.querySelectorAll('.screen'));fitBalloons();
 }
}
function show(index){current=index;screens.forEach((screen,i)=>{screen.hidden=i!==index;});fitBalloons();fitStory(screens[index]);reading.scrollTop=0;previous.disabled=index===0;next.disabled=index===screens.length-1;document.getElementById('stage').textContent=screens[index].dataset.stage;document.getElementById('position').textContent=(index+1)+' / '+screens.length+' · '+screens[index].dataset.stage;next.textContent=index===screens.length-1?'Leitura concluída ✓':screens[index+1].dataset.stage==='Pratique'?'Conferir entendimento →':'Continuar leitura →';}
addEventListener('resize',()=>show(current));if(document.fonts)document.fonts.ready.then(()=>show(current));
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
