// Same isolated runtime as backend/services/export_assets/didactic-pptx-fit.js.
export const didacticPptxFit = String.raw`(function(){'use strict';
function fit(){
 document.querySelectorAll('[data-pptx-text]').forEach(function(box){
  var nodes=Array.from(box.querySelectorAll('p,span')).filter(function(n){return n.style.fontSize;});
  if(!nodes.length||!box.textContent.trim()||box.clientWidth<1||box.clientHeight<1)return;
  nodes.forEach(function(n){if(!n.dataset.pptxOriginalSize)n.dataset.pptxOriginalSize=n.style.fontSize;});
  function size(scale){nodes.forEach(function(n){n.style.fontSize='calc('+n.dataset.pptxOriginalSize+' * '+scale+')';});}
  function fits(){return box.scrollWidth<=box.clientWidth+1&&box.scrollHeight<=box.clientHeight+1;}
  size(1);
  if(fits()){box.dataset.pptxFit='1';return;}
  var lo=.1,hi=1;
  for(var i=0;i<14;i++){var mid=(lo+hi)/2;size(mid);if(fits())lo=mid;else hi=mid;}
  size(lo);box.dataset.pptxFit=String(lo);
 });
}
var pending=false;
function schedule(){if(pending)return;pending=true;requestAnimationFrame(function(){pending=false;fit();});}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',schedule,{once:true});else schedule();
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(schedule);
window.addEventListener('resize',schedule);
if(window.ResizeObserver)new ResizeObserver(schedule).observe(document.documentElement);
})();`;
