// Kept identical to backend/services/export_assets/didactic-pptx-viewport.css.
export const pptxViewportCss = String.raw`html,body{width:100%!important;height:100%!important;margin:0!important;padding:0!important;overflow:hidden!important;box-sizing:border-box}
body>main{width:100%!important;max-width:none!important;height:100%!important;min-height:0!important;margin:0!important;padding:0!important}
body>main>.source-grid{box-sizing:border-box!important;display:grid!important;grid-template-columns:minmax(0,1fr)!important;grid-template-rows:minmax(0,1fr)!important;gap:clamp(6px,1vw,18px)!important;padding:clamp(4px,.65vw,12px)!important;width:100%!important;height:100%!important;min-height:0!important;align-items:stretch!important}
body>main>.source-grid:has(>.additional){grid-template-columns:minmax(0,1fr) minmax(0,.43fr)!important}
body>main>.source-grid>article{container-type:size;display:grid!important;place-items:center!important;width:100%!important;height:100%!important;min-width:0!important;min-height:0!important;overflow:hidden!important}
body>main>.source-grid>article>[data-didactic-pptx]{width:min(100%,calc(100cqh * __PPTX_RATIO__))!important;height:auto!important;max-width:100%!important;max-height:100%!important;margin:0!important;flex:none!important}
body>main>.source-grid>.additional{box-sizing:border-box!important;display:flex!important;flex-direction:column!important;justify-content:center!important;gap:8px!important;width:100%!important;height:100%!important;min-width:0!important;min-height:0!important;margin:0!important;padding:clamp(5px,.65vw,12px)!important;overflow:hidden!important}
body>main>.source-grid>.additional>img{flex:1 1 0!important;min-height:0!important;width:100%!important;height:0!important;max-width:100%!important;max-height:100%!important;object-fit:contain!important}
body>main>.source-grid>.additional>figcaption{flex:none!important;line-height:1.3!important;font-size:clamp(10px,1.05vw,20px)!important;margin:0!important;overflow-wrap:anywhere}`;

export function fitPptxDocument(document){
  const marker='scormify-pptx-viewport-v1';
  if(typeof document!=='string'||document.includes(marker)||!document.includes('class="source-grid"')||!document.includes('<article>'))return document;
  const canvas=document.match(/<div\s+data-didactic-pptx="\d+"[^>]*\baspect-ratio:([\d.]+)\/([\d.]+)/);
  if(!canvas)return document;
  const ratio=Number(canvas[1])/Number(canvas[2]);
  if(!(Number(canvas[1])>0&&Number(canvas[2])>0&&ratio>=.1&&ratio<=10))return document;
  const css=pptxViewportCss.replace('__PPTX_RATIO__',Number(ratio.toPrecision(12)).toString());
  return document.replace(/<\/html\s*>/i,match=>'<style id="'+marker+'">'+css+'</style>'+match);
}

export function fitPptxElement(element,width,height){
  const document=element?.htmlContent||'';
  if(element?.type!=='html'||!document.includes('class="source-grid"')||!document.includes('data-didactic-pptx="'))return element;
  const [x,y,w,h]=['x','y','width','height'].map(k=>Number(element[k]||0));
  if(width>0&&height>0&&x>=0&&x<=width*.05&&y>=0&&y<=height*.05&&w>=width*.95&&h>=height*.95)
    return {...element,x:0,y:0,width,height,objectFit:'cover',htmlDisplayMode:'page'};
  return element;
}
