import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import Text from './NativeTextBlocks';
import native from '../../lib/nativeBlockMotion';
const element={type:'text',content:'Primeira linha\nSegunda linha\nTerceira linha',startTime:1,lessonBlockMotion:{version:1,mode:'native-lines',direction:'right',duration:1.5,stagger:.4}};
test('native lines keep source text and timing; designer remains editable and fully visible',()=>{
 const before=JSON.stringify(element),first=renderToStaticMarkup(<Text element={element} time={1.2}/>),last=renderToStaticMarkup(<Text element={element} time={8}/>);
 expect(first.match(/data-native-block-line/g)).toHaveLength(3);expect(first).toContain('opacity:0');expect(last).not.toContain('opacity:0');
 expect(renderToStaticMarkup(<Text element={element} preview={false}/>)).toBe(element.content);
 expect(JSON.stringify(element)).toBe(before);
 expect(native.style(element,2,1.5,false).opacity).toBe(0);expect(native.style(element,2,9,false).opacity).toBe(1);
 expect(native.markup({...element,content:'<script>doNotExecute()</script>\nText'})).not.toContain('<script>');
});

test('Windows line breaks keep the same block count without changing source',()=>{
 const e={...element,content:'Primeira\r\nSegunda\r\nTerceira'},before=JSON.stringify(e);
 const react=renderToStaticMarkup(<Text element={e} time={8}/>),html=native.markup(e);
 expect(react.match(/data-native-block-line/g)).toHaveLength(3);
 expect(html.match(/data-native-block-line/g)).toHaveLength(3);
 expect(html).not.toContain('\r');expect(JSON.stringify(e)).toBe(before);
});
