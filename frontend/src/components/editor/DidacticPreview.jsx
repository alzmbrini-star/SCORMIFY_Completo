import React,{useEffect,useState} from 'react';
import motion from '../../lib/timelineMotion';
import {resolveHtmlAssetUrls} from '../../utils/htmlAssetUrls';
export default function DidacticPreview({row}) {
  const [time,setTime]=useState(1),[replay,setReplay]=useState(0);
  useEffect(()=>{
    if(!row.motion)return;
    let frame,start;
    const tick=now=>{if(start===undefined)start=now;const t=(now-start)/1000;setTime(t);if(t<1)frame=requestAnimationFrame(tick);};
    frame=requestAnimationFrame(tick);return()=>cancelAnimationFrame(frame);
  },[replay,row.motion]);
  if(!row.previewHtml&&!row.sampleText)return null;
  const s=row.sampleStyle||{};
  const animation=motion.style({type:'text',timelineMotion:row.motion},time,60,window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
  return <div><div style={animation}>{row.previewHtml?<iframe key={row.blockMotion?replay:undefined} title={'Prévia didática · '+row.field} sandbox="allow-scripts" className="w-full h-64 border rounded bg-slate-900" srcDoc={resolveHtmlAssetUrls(row.previewHtml)}/>:<div className="rounded p-3 max-h-56 overflow-auto" style={{background:s.transparentBackground?row.previewBackground||'#ffffff':s.backgroundColor||row.previewBackground||'#ffffff',color:s.fontColor||'#172554',fontSize:Math.min(36,Number(s.fontSize)||21),fontFamily:s.fontFamily||'Arial',fontWeight:s.fontWeight||400,lineHeight:1.6}}>{row.sampleText}</div>}</div>{(row.motion||row.blockMotion)&&<button className="underline text-xs" onClick={()=>setReplay(v=>v+1)}>{row.blockMotion?'Reproduzir sequência de blocos':'Reproduzir exemplo de entrada'}</button>}</div>;
}
