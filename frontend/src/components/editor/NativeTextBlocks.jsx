import React from 'react';
import blocks from '../../lib/nativeBlockMotion';
export default function NativeTextBlocks({element,time=0,preview=true}){
 if(!preview||!blocks.enabled(element))return element.content||'';
 const reduced=!!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
 return <>{String(element.content||'').replace(/\r\n?/g,'\n').split('\n').map((line,i)=><span key={i} data-native-block-line style={{display:'block',...blocks.style(element,i,time,reduced)}}>{line||<br/>}</span>)}</>;
}
