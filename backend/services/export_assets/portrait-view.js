(function(){
 'use strict';
 var viewer,pan,picture,lastFocus,zoomButton,nav,navPrev,navNext,navCount,courseNavigation=false,shownPosition='';
 function text(node,value){if(node.textContent!==value)node.textContent=value;}
 function disabled(node,value){if(node.disabled!==value)node.disabled=value;}
 function navigationState(){
  var prev=document.getElementById('prev-btn'),next=document.getElementById('next-btn');
  var count=document.querySelector('#progress-dots .navigation-slide-count')||document.getElementById('mobile-slide-counter');
  var current=document.getElementById('current-slide'),total=document.getElementById('total-slides');
  var match=count&&count.textContent.match(/(\d+)\s*\/\s*(\d+)/);
  var index=current?Number(current.textContent):match?Number(match[1]):0;
  var length=total?Number(total.textContent):match?Number(match[2]):0;
  if(!prev||!next||!Number.isInteger(index)||!Number.isInteger(length)||index<1||index>length)return null;
  return {prev:prev,next:next,index:index,total:length,key:index+'/'+length};
 }
 function blocked(button){return button.disabled||button.getAttribute('aria-disabled')==='true';}
 function hasInteractiveContent(){
  return !!document.querySelector('#slide-container .quiz-element,#slide-container .quiz-player-container,#slide-container .scenario-player-container,#slide-container .html-element,#slide-container iframe,#slide-elements iframe');
 }
 function setPicture(src,label){
  picture.src=src;picture.alt=label||'Slide do curso';picture.dataset.zoom='false';picture.style.width='100%';picture.style.height='100%';
  text(zoomButton,'Ampliar 2×');zoomButton.setAttribute('aria-pressed','false');pan.scrollTop=pan.scrollLeft=0;
 }
 function syncNavigation(){
  if(!viewer||!viewer.open)return;
  var state=courseNavigation&&navigationState();
  var hide=!state;if(nav.hidden!==hide)nav.hidden=hide;
  if(!state)return;
  text(navCount,state.index+' / '+state.total);
  disabled(navPrev,state.index<=1||blocked(state.prev));
  // Never invoke the last-slide completion action from the image reader.
  disabled(navNext,state.index>=state.total||blocked(state.next));
  if(state.key!==shownPosition){
   if(hasInteractiveContent()){lastFocus=state.next;viewer.close();return;}
   var image=currentSlideImage();
   if(!image){lastFocus=state.next;viewer.close();return;}
   var src=image.currentSrc||image.src;if(!src){lastFocus=state.next;viewer.close();return;}
   shownPosition=state.key;setPicture(src,image.alt||'Slide '+state.index);
  }
 }
 function navigate(direction){
  var state=courseNavigation&&navigationState();if(!state)return;
  var target=direction<0?state.prev:state.next;
  if((direction<0&&state.index<=1)||(direction>0&&state.index>=state.total)||blocked(target))return;
  if(hasInteractiveContent()){lastFocus=target;viewer.close();return;}
  // Delegate to the existing controls: retain their locks, progress and hooks.
  target.click();syncNavigation();schedule();
 }
 function openImage(src,label,navigateCourse){
  if(!src)return;
  if(!viewer){
   viewer=document.createElement('dialog');viewer.className='course-image-dialog';viewer.setAttribute('aria-label','Imagem ampliada');
   var tools=document.createElement('div');tools.className='course-image-tools';
   var title=document.createElement('strong');title.textContent='Imagem inteira — amplie para ler os detalhes';tools.appendChild(title);
   var zoom=document.createElement('button');zoomButton=zoom;zoom.type='button';zoom.className='course-image-enlarge';zoom.textContent='Ampliar 2×';zoom.setAttribute('aria-pressed','false');zoom.onclick=function(){var big=picture.dataset.zoom!=='true';picture.dataset.zoom=String(big);picture.style.width=big?(pan.clientWidth*2)+'px':'100%';picture.style.height=big?'auto':'100%';zoom.textContent=big?'Ver imagem inteira':'Ampliar 2×';zoom.setAttribute('aria-pressed',String(big));};tools.appendChild(zoom);
   var close=document.createElement('button');close.type='button';close.className='course-image-enlarge';close.textContent='Fechar imagem';close.onclick=function(){viewer.close();};tools.appendChild(close);
   pan=document.createElement('div');pan.className='course-image-pan';pan.tabIndex=0;pan.setAttribute('aria-label','Área da imagem; role para explorar quando ampliada');picture=document.createElement('img');pan.appendChild(picture);viewer.appendChild(tools);viewer.appendChild(pan);
   nav=document.createElement('nav');nav.className='course-image-nav';nav.setAttribute('aria-label','Navegação com imagem ampliada');
   navPrev=document.createElement('button');navPrev.type='button';navPrev.className='course-image-enlarge';navPrev.textContent='← Anterior';navPrev.setAttribute('aria-label','Slide anterior na imagem ampliada');navPrev.onclick=function(){navigate(-1);};
   navCount=document.createElement('span');navCount.className='course-image-count';navCount.setAttribute('role','status');navCount.setAttribute('aria-live','polite');
   navNext=document.createElement('button');navNext.type='button';navNext.className='course-image-enlarge';navNext.textContent='Próximo →';navNext.setAttribute('aria-label','Próximo slide na imagem ampliada');navNext.onclick=function(){navigate(1);};
   nav.appendChild(navPrev);nav.appendChild(navCount);nav.appendChild(navNext);tools.insertBefore(nav,zoom);document.body.appendChild(viewer);
   viewer.addEventListener('keydown',function(event){
    event.stopPropagation();
    if(!nav.hidden&&picture.dataset.zoom!=='true'&&(event.key==='ArrowLeft'||event.key==='ArrowRight')){event.preventDefault();navigate(event.key==='ArrowLeft'?-1:1);}
   });
   viewer.addEventListener('close',function(){if(lastFocus&&lastFocus.isConnected)lastFocus.focus();});
  }
  lastFocus=document.activeElement;courseNavigation=!!navigateCourse;var state=courseNavigation&&navigationState();shownPosition=state?state.key:'';setPicture(src,label);viewer.showModal();syncNavigation();
 }
 function attach(parent,source,label,navigateCourse){
  if(!parent||parent.querySelector(':scope > .course-image-enlarge'))return;
  var button=document.createElement('button');button.type='button';button.className='course-image-enlarge';button.textContent='Ampliar imagem';button.setAttribute('aria-label','Ampliar imagem: '+(label||'slide'));
  button.onclick=function(e){e.preventDefault();e.stopPropagation();openImage(source(),label,navigateCourse);};parent.appendChild(button);
 }
 function currentSlideImage(){
  var background=document.querySelector('#slide-container .slide-background,#slide-container .course-slide-image');
  // Gamma also stores its full-slide visual as a normal image element. Keep
  // its authored click handlers intact and expose a separate reading control.
  var images=Array.from(document.querySelectorAll('#slide-container .image-element img,#slide-elements .image-element img'));
  var visible=images.filter(function(img){var box=img.getBoundingClientRect(),parent=getComputedStyle(img.parentElement);return box.width>80&&box.height>50&&parent.visibility!=='hidden'&&Number(parent.opacity)>.01;});
  if(background){
   // A corrected full-slide image can cover the original imported background.
   // Read that visible replacement, never resurrect the obsolete background.
   // Small illustrations and logos must not replace the slide in this reader.
   var frame=background.getBoundingClientRect();
   var replacements=visible.filter(function(img){var box=img.getBoundingClientRect();return frame.width>80&&frame.height>50&&Math.abs(box.left-frame.left)<=frame.width*.03&&Math.abs(box.top-frame.top)<=frame.height*.03&&Math.abs(box.width-frame.width)<=frame.width*.03&&Math.abs(box.height-frame.height)<=frame.height*.03&&Number(getComputedStyle(img.parentElement).opacity)>=.98;});
   replacements.sort(function(a,b){return (parseFloat(getComputedStyle(a.parentElement).zIndex)||0)-(parseFloat(getComputedStyle(b.parentElement).zIndex)||0);});
   return replacements.length?replacements[replacements.length-1]:background;
  }
  return visible.sort(function(a,b){return b.clientWidth*b.clientHeight-a.clientWidth*a.clientHeight;})[0];
 }
 function scan(){
  document.querySelectorAll('.sp-visual-canvas[data-course-visual]').forEach(function(stage){if(!stage.closest('[data-locked="true"]'))attach(stage.parentElement,function(){var bg=getComputedStyle(stage).backgroundImage;return /^url\(["']?(.*?)["']?\)$/.exec(bg)?.[1];},stage.dataset.imageLabel);});
  document.querySelectorAll('.sp-image:not(.sp-clickable):not(.sp-interactive),.sp-pdf-pages,.sp-evidence').forEach(function(frame){var img=frame.querySelector('img');if(img&&!frame.closest('[data-locked="true"]')){frame.style.flexWrap='wrap';attach(frame,function(){return img.currentSrc||img.src;},img.alt);}});
  var bg=currentSlideImage();
  var wrapper=document.getElementById('slide-wrapper');
  if(bg){attach(wrapper||bg.parentElement,function(){var current=currentSlideImage();return current&&(current.currentSrc||current.src);},'Slide atual',true);}
  var control=wrapper&&wrapper.querySelector(':scope > .course-image-enlarge');
  if(control){control.classList.add('course-slide-enlarge');control.hidden=!bg;}
  syncNavigation();
 }
 var pending=false;function schedule(){if(pending)return;pending=true;requestAnimationFrame(function(){pending=false;scan();});}
 function start(){scan();new MutationObserver(schedule).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['data-locked','disabled','aria-disabled']});}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
