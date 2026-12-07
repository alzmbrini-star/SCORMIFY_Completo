import {getApiUrl} from '../utils/apiUrl';
export const SPECIAL_FONTS=['Architects Daughter','Indie Flower','Shadows Into Light'];
let pending;
export function ensureTimelineFonts() {
  if (!pending) pending=new Promise((resolve,reject)=>{
    const link=document.createElement('link');link.rel='stylesheet';link.href=getApiUrl()+'/api/editor-fonts.css';
    const fail=()=>{clearTimeout(timer);pending=null;link.remove();reject(new Error('Não foi possível carregar as fontes especiais. Confira a conexão e tente novamente.'));};
    const timer=setTimeout(fail,15000);
    link.onload=()=>{clearTimeout(timer);resolve();};link.onerror=fail;
    document.head.appendChild(link);
  });
  return pending;
}
export async function readyTimelineFonts(slides) {
  const used=new Set(slides.flatMap(s=>(s.elements||[]).map(e=>e.style?.fontFamily)).filter(f=>SPECIAL_FONTS.includes(f)));
  if (!used.size) return;
  await ensureTimelineFonts();
  await Promise.all([...used].map(f=>document.fonts.load('20px "'+f+'"')));
}
