import {getApiUrl} from '../utils/apiUrl';
const fontCssUrl=()=>getApiUrl()+'/api/editor-fonts.css?v=chalk-v1';
export const CHALK_FONTS=['Cabin Sketch','Fredericka the Great'];
export const SPECIAL_FONTS=['Architects Daughter','Indie Flower','Shadows Into Light',...CHALK_FONTS];
// Runtime-only stylesheet injected by SCORMIFY, never authored course content.
export function stripEditorFontLink(markup){
 if(typeof markup!=='string')return markup;
 return markup.replace(/<link data-scormify-editor-fonts rel="stylesheet" href="[^"<>]*\/api\/editor-fonts\.css\?v=chalk-v1"\s*>/gi,'');
}
export function bundledFontsInHtml(markup){
 if(typeof markup!=='string')return [];
 if(markup.startsWith('__B64__:')){try{markup=atob(markup.slice(8));}catch(_){return [];}}
 markup=markup.replace(/&quot;|&#34;|&#x22;/gi,'"').replace(/&#39;|&apos;|&#x27;/gi,"'");
 const declarations=[...markup.matchAll(/font-family\s*:\s*([^;}<>]+)/gi),...markup.matchAll(/<font\b[^>]*\bface=["']([^"']+)/gi)].map(m=>m[1]).join(' ').toLowerCase();
 return SPECIAL_FONTS.filter(f=>declarations.includes(f.toLowerCase()));
}
export function withEditorFontLink(markup){
 if(!bundledFontsInHtml(markup).length||markup.includes('data-scormify-editor-fonts'))return markup;
 const url=fontCssUrl().replace(/&/g,'&amp;').replace(/"/g,'&quot;');
 const tag='<link data-scormify-editor-fonts rel="stylesheet" href="'+url+'">';
 return /<\/head\s*>/i.test(markup)?markup.replace(/<\/head\s*>/i,tag+'</head>'):tag+markup;
}
let pending;
export function ensureTimelineFonts() {
  if (!pending) pending=new Promise((resolve,reject)=>{
    const link=document.createElement('link');link.rel='stylesheet';link.href=fontCssUrl();
    const fail=()=>{clearTimeout(timer);pending=null;link.remove();reject(new Error('Não foi possível carregar as fontes especiais. Confira a conexão e tente novamente.'));};
    const timer=setTimeout(fail,15000);
    link.onload=()=>{clearTimeout(timer);resolve();};link.onerror=fail;
    document.head.appendChild(link);
  });
  return pending;
}
export async function readyTimelineFonts(slides) {
  const used=new Set(slides.flatMap(s=>(s?.elements||[]).flatMap(e=>[...SPECIAL_FONTS.filter(f=>(e.style?.fontFamily||'').toLowerCase().includes(f.toLowerCase())),...bundledFontsInHtml(e.htmlContent)])));
  if (!used.size) return;
  await ensureTimelineFonts();
  await Promise.all([...used].map(f=>document.fonts.load('20px "'+f+'"')));
}
