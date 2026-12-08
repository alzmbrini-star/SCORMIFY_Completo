import React,{act,useState} from 'react';
import {createRoot} from 'react-dom/client';
import usePreviewPlayback from './usePreviewPlayback';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,now,frames,nextId,complete,times,requests;
beforeEach(()=>{
  host=document.createElement('div');document.body.append(host);root=createRoot(host);
  now=0;frames=new Map();nextId=0;complete=jest.fn();times=[];requests=0;
  jest.spyOn(performance,'now').mockImplementation(()=>now);
  jest.spyOn(window,'requestAnimationFrame').mockImplementation(cb=>{requests++;frames.set(++nextId,cb);return nextId;});
  jest.spyOn(window,'cancelAnimationFrame').mockImplementation(id=>frames.delete(id));
});
afterEach(()=>{act(()=>root.unmount());expect(frames.size).toBe(0);host.remove();jest.restoreAllMocks();});
function Harness({playing=true,externalClock=false,slideKey=0,duration=5,start=0,onComplete=complete}){
  const [time,setTime]=useState(start);
  usePreviewPlayback({playing,externalClock,slideKey,duration,time,onTime:n=>{times.push(n);setTime(n);},onComplete});
  return <output>{time}</output>;
}
const render=props=>act(()=>root.render(<Harness {...props}/>));
const frame=ms=>act(()=>{now=ms;const pending=[...frames.values()];frames.clear();pending.forEach(cb=>cb(ms));});
test('uses elapsed frame time at 60Hz, not rounded 100ms steps; rerenders do not reset the loop',()=>{
  render({});frame(16);frame(32);render({});frame(48);
  expect(times).toEqual([.016,.032,.048]);expect(frames.size).toBe(1);expect(requests).toBe(4);
  frame(230);expect(times.at(-1)).toBe(.23);
});
test('pause cancels the loop; resume keeps elapsed time without counting paused wall time',()=>{
  render({});frame(500);render({playing:false});expect(frames.size).toBe(0);
  now=3000;render({playing:true});frame(3250);expect(times.at(-1)).toBe(.75);
});
test.each([true,false])('completes once without scheduling another frame (external clock %s)',externalClock=>{
  render({externalClock,duration:1});
  if(externalClock){expect(frames.size).toBe(0);expect(complete).not.toHaveBeenCalled();return;}
  frame(1200);frame(1300);expect(complete).toHaveBeenCalledTimes(1);expect(frames.size).toBe(0);
});
test('uses latest callbacks and cancels ownership immediately for interactive media',()=>{
  render({});frame(16);const latest=jest.fn();render({onComplete:latest});frame(6000);
  expect(latest).toHaveBeenCalledTimes(1);expect(complete).not.toHaveBeenCalled();
  render({slideKey:1});expect(frames.size).toBe(1);render({slideKey:1,externalClock:true});expect(frames.size).toBe(0);
});
