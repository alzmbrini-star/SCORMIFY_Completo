// Data-only capture and playback of approved Astryx lesson blocks. Never executes HTML scripts.
import html2canvas from 'html2canvas';
import DOMPurify from 'dompurify';
import {astryxViewportCss} from './astryxViewportRuntime';
import {withEditorFontLink} from '../lib/timelineFonts';
import nativeBlocks from '../lib/nativeBlockMotion';
export const blockSelector='.ax-grid>section>h1,.ax-grid>section>h2,.ax-copy>h1,.ax-copy>h2,.ax-copy>h3,.ax-copy>h4,.ax-copy>p:not(.scormify-split-paragraph),.scormify-lesson-chunk,.ax-copy>ul>li,.ax-copy>ol>li';
const bounded=(v,f,min,max)=>typeof v==='number'&&Number.isFinite(v)&&v>=min&&v<=max?v:f;
export function lessonBlockSettings(el){
 const native=nativeBlocks.enabled(el),generic=el?.lessonBlockMotion?.mode==='editable-html';
 if(!native&&(el?.type!=='html'||(!el.astryxDesign&&!generic)||el.lessonBlockMotion?.version!==1||!el.htmlContent?.includes('scormify-lesson-block-motion-v1')))return null;
 if(['assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig'].some(k=>el[k])||/<(?:iframe|button|input|form|canvas|video|audio|select|textarea)\b|assessment-data|scenario-data|data-(?:case-study|sim-engine|human-simulator|game)/i.test(el.htmlContent))return null;
 const m=el.lessonBlockMotion;
 return {direction:['up','down','left','right','fade'].includes(m.direction)?m.direction:'up',duration:bounded(m.duration,.85,.2,3),titleDuration:bounded(m.titleDuration,.9,.2,3),imageDuration:bounded(m.imageDuration,1,.2,3),stagger:bounded(m.stagger,.22,0,1.5)};
}
export function captureLessonBlock(root,index,mode){
 const editable=mode==='editable-html'||mode==='native-lines';
 const main=editable?root:root.querySelector('.ax-agent main[data-astryx-lesson]');
 if(!main)throw Error('A lição não tem estrutura compatível para capturar os pequenos blocos.');
 const reading=main.querySelector('.ax-reading'),area=reading?.getBoundingClientRect();
 // Match the visible viewport; video has no scrolling interaction.
 const selector=mode==='native-lines'?'[data-native-block-line]':mode==='editable-html'?'[data-scormify-editable-block="1"]':blockSelector;
 const nodes=[...main.querySelectorAll(selector)].filter(el=>{const r=el.getBoundingClientRect();if(editable){const css=el.ownerDocument.defaultView.getComputedStyle(el);return r.height>0&&r.width>0&&r.top<el.ownerDocument.defaultView.innerHeight&&r.bottom>0&&(!css.transform||css.transform==='none')&&(!css.animationName||css.animationName==='none');}return !area||!reading.contains(el)||(r.top<area.bottom&&r.bottom>area.top);});
 const picture=editable?null:main.querySelector('.ax-grid>.astryx-card');
 const records=nodes.map((node,i)=>({node,delayIndex:i,first:!editable&&i===0}));
 if(picture)records.push({node:picture,picture:true});
 if(records.length>60)throw Error('A lição tem mais de 60 blocos visíveis; reduza a quantidade antes de exportar vídeo.');
 if(index==='base'){records.forEach(r=>r.node.style.setProperty('visibility','hidden','important'));return {count:records.length};}
 const record=records[index];if(!record)throw Error('Bloco de animação não encontrado.');
 const rect=record.node.getBoundingClientRect(),origin=root.getBoundingClientRect();
 // html2canvas skips a hidden ancestor entirely, even if its child is visible.
 // Keep the ancestor chain paintable and remove only its backdrop/siblings.
 [root,...root.querySelectorAll('*')].forEach(n=>{
   if(n===record.node||record.node.contains(n))return;
   if(n.contains(record.node)){n.style.setProperty('background','transparent','important');n.style.setProperty('border-color','transparent','important');n.style.setProperty('box-shadow','none','important');}
   else n.style.setProperty('visibility','hidden','important');
 });
 record.node.style.setProperty('visibility','visible','important');
 record.node.querySelectorAll('*').forEach(n=>n.style.setProperty('visibility','visible','important'));
 const pad=record.picture?0:12;
 return {count:records.length,rect:{x:rect.left-origin.left-pad,y:rect.top-origin.top-pad,width:rect.width+pad*2,height:rect.height+pad*2},picture:!!record.picture,first:!!record.first,delayIndex:record.delayIndex||0};
}
// Same cubic-bezier(.22,.7,.22,1) as the lesson's Web Animations runtime.
export function blockProgress(age,duration){
 const x=Math.max(0,Math.min(1,age/duration));let lo=0,hi=1,t=x;
 const cubic=(t,a,b)=>3*(1-t)*(1-t)*t*a+3*(1-t)*t*t*b+t*t*t;
 for(let i=0;i<22;i++){t=(lo+hi)/2;if(cubic(t,.22,.22)<x)lo=t;else hi=t;}
 return x===0?0:x===1?1:cubic(t,.7,1);
}
export function blockFrame(settings,record,time,reduced=false){
 const duration=record.picture?settings.imageDuration:record.first?settings.titleDuration:settings.duration;
 const delay=record.picture?.4:record.delayIndex*settings.stagger;
 const p=reduced?1:blockProgress(time-delay,duration),distance=record.picture||record.first?14:20;
 const vector=({up:[0,1],down:[0,-1],left:[-1,0],right:[1,0],fade:[0,0]})[settings.direction];
 return {opacity:p,x:vector[0]*distance*(1-p),y:vector[1]*distance*(1-p)};
}

export async function captureLessonBitmap(element,index,canvasW,canvasH,imageSource){
 const w=Number(element.width)||1920,h=Number(element.height)||820;
 const mode=element.lessonBlockMotion?.mode;
 const native=mode==='native-lines',generic=mode==='editable-html';
 const parsed=new DOMParser().parseFromString(DOMPurify.sanitize(native?'<html><head></head><body></body></html>':element.htmlContent,{WHOLE_DOCUMENT:true}),'text/html');
 if(native){
   parsed.body.style.margin='0';const div=parsed.createElement('div'),s=element.style||{};
   Object.assign(div.style,{width:'100%',height:'100%',boxSizing:'border-box',whiteSpace:'pre-wrap',padding:s.padding==null?'8px':typeof s.padding==='number'?s.padding+'px':s.padding,fontSize:typeof s.fontSize==='string'?s.fontSize:(s.fontSize||16)+'px',fontFamily:s.fontFamily||'sans-serif',fontWeight:s.fontWeight||'normal',color:s.fontColor||'#000000',textAlign:s.textAlign||'left',backgroundColor:s.transparentBackground?'transparent':s.textBackgroundColor||s.backgroundColor||'rgba(255,255,255,.8)',textShadow:s.textShadow||'none'});
   div.innerHTML=nativeBlocks.markup(element);parsed.body.appendChild(div);parsed.body.style.width=w+'px';parsed.body.style.height=h+'px';
 }
 if(generic&&!/<!doctype\s+html|<html[\s>]/i.test(element.htmlContent||''))Object.assign(parsed.body.style,{margin:'0',padding:'8px',fontFamily:'Arial,sans-serif',fontSize:'14px',color:'#f1f5f9',lineHeight:'1.5'});
 parsed.querySelectorAll('script,iframe,link[rel="stylesheet"]').forEach(n=>n.remove());
 for(const image of parsed.querySelectorAll('img[src]')){image.removeAttribute('srcset');image.src=await imageSource(image.getAttribute('src'));}
 if(!generic&&!native){
 const viewport=parsed.createElement('style');viewport.textContent=astryxViewportCss;parsed.head.appendChild(viewport);
 // Apply the existing viewport's DOM structure without evaluating authored scripts.
 parsed.documentElement.classList.add('ax-viewport-document');parsed.body.classList.add('ax-viewport-document');
 const main=parsed.querySelector('.ax-agent main[data-astryx-lesson]');
 if(!main)throw Error('Estrutura de lição não reconhecida.');main.classList.add('ax-viewport');
 const grid=[...main.children].find(n=>n.classList.contains('ax-grid'));
 let text=grid?.querySelector(':scope>section');
 if(!text){text=parsed.createElement('section');main.appendChild(text);[...main.childNodes].forEach(n=>{if(n!==text&&!(n.nodeType===1&&n.classList.contains('ax-kicker')))text.appendChild(n);});}
 text.classList.add('ax-viewport-text');
 if(!text.querySelector('.ax-reading')){const reading=parsed.createElement('div');reading.className='ax-reading';[...text.children].forEach(n=>{if(n.classList.contains('ax-copy'))reading.appendChild(n);});if(reading.childNodes.length)text.appendChild(reading);}
 }
 const frame=document.createElement('iframe');frame.setAttribute('sandbox','allow-same-origin');frame.style.cssText=`position:fixed;left:-20000px;top:0;width:${w}px;height:${h}px;border:0;pointer-events:none`;
 let timer;
 try{
   const loaded=new Promise((resolve,reject)=>{timer=setTimeout(()=>reject(Error('Tempo esgotado na preparação da lição para vídeo.')),20000);frame.onload=resolve;frame.onerror=()=>reject(Error('Falha ao preparar lição para vídeo.'));});
   frame.srcdoc=withEditorFontLink('<!doctype html>'+parsed.documentElement.outerHTML);document.body.appendChild(frame);await loaded;clearTimeout(timer);
   const doc=frame.contentDocument;
   await Promise.all([...doc.images].map(img=>img.decode()));
   if(doc.fonts)await doc.fonts.ready;
   // html2canvas treats display:contents as invisible and drops its subtree.
   // Astryx's theme wrapper is layout-only; normalize this capture copy only.
   doc.querySelectorAll('[data-astryx-theme]').forEach(n=>{if(doc.defaultView.getComputedStyle(n).display==='contents')n.style.setProperty('display','block','important');});
   // Prevent html2canvas's glyph baseline rounding from clipping heading ink.
   if(!generic)doc.querySelectorAll('h1,h2,h3,h4,p,li').forEach(n=>n.style.setProperty('overflow','visible','important'));
   if(index!=='base')doc.documentElement.style.setProperty('background','transparent','important');
   const record=captureLessonBlock(doc.body,index,mode);
   const canvas=await html2canvas(doc.body,{x:0,y:0,width:w,height:h,scale:canvasW/w,windowWidth:w,windowHeight:h,backgroundColor:null,useCORS:true,allowTaint:false,logging:false});
   if(record.rect){
     const r=record.rect,scale=canvasW/w,crop=document.createElement('canvas');
     crop.width=Math.max(1,Math.ceil(r.width*scale));crop.height=Math.max(1,Math.ceil(r.height*scale));
     crop.getContext('2d').drawImage(canvas,r.x*scale,r.y*scale,crop.width,crop.height,0,0,crop.width,crop.height);
     crop.lessonBlockRecord=record;canvas.width=0;canvas.height=0;return crop;
   }
   canvas.lessonBlockRecord=record;return canvas;
 }finally{clearTimeout(timer);frame.remove();}
}
