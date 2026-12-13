(()=>{
 const stage=document.querySelector('.sv-stage'),panels=[...document.querySelectorAll('.sv-panel')];
 const prev=document.querySelector('[data-prev]'),next=document.querySelector('[data-next]'),progress=document.querySelector('[data-progress]');
 const enlarge=document.querySelector('[data-enlarge]'),dialog=document.querySelector('dialog'),big=dialog.querySelector('img');let page=0;
 function fit(){if(innerWidth<=700)return;const scale=Math.min(innerWidth/1920,innerHeight/1080);stage.style.transform=`scale(${scale})`;stage.style.left=`${Math.max(0,(innerWidth-1920*scale)/2)}px`;stage.style.top=`${Math.max(0,(innerHeight-1080*scale)/2)}px`;}
 function show(){panels.forEach((p,i)=>p.hidden=i!==page);prev.disabled=page===0;next.disabled=page===panels.length-1;prev.hidden=next.hidden=panels.length===1;progress.textContent=panels.length>1?`Trecho ${page+1} de ${panels.length}`:'';enlarge.hidden=!panels[page].querySelector('img')&&!document.querySelector('.sv-cover-image img');}
 prev.addEventListener('click',()=>{if(page>0){page--;show();}});next.addEventListener('click',()=>{if(page<panels.length-1){page++;show();}});
 enlarge.addEventListener('click',()=>{const image=panels[page].querySelector('img')||document.querySelector('.sv-cover-image img');if(image){big.src=image.src;dialog.showModal();}});
 dialog.querySelector('[data-close]').addEventListener('click',()=>dialog.close());addEventListener('resize',fit);show();fit();
 if(typeof ResizeObserver!=='undefined')new ResizeObserver(fit).observe(document.documentElement);
 requestAnimationFrame(fit);addEventListener('load',fit);
 // No timers, autoplay, providers, generated assets or parent navigation.
})();
