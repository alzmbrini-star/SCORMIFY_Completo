import {useCallback,useEffect,useRef,useState} from 'react';
import motion from '../../lib/timelineMotion';

export function moveShapePoints(points,dx,dy,width,height){
  if(!points?.length||![dx,dy,width,height].every(Number.isFinite)||width<=0||height<=0||!points.every(p=>Number.isFinite(p.x)&&Number.isFinite(p.y)))return points;
  const xs=points.map(p=>p.x),ys=points.map(p=>p.y);
  const clamp=(delta,min,max,limit)=>Math.max(Math.min(-min,limit-max),Math.min(Math.max(-min,limit-max),delta));
  const x=clamp(dx,Math.min(...xs),Math.max(...xs),width),y=clamp(dy,Math.min(...ys),Math.max(...ys),height);
  return points.map(p=>({...p,x:p.x+x,y:p.y+y}));
}

// Persist only {points}, once on pointer release. Queues prevent older saves
// overtaking a newer position; failed saves are never retried automatically.
export default function useAnnotationMovement({slide,annotationMode,timelineIsPlaying,getCanvasCoords,onSelectElement,onSelectAnnotation,save}){
  const [positions,setPositions]=useState({}),[error,setError]=useState('');
  const local=useRef({}),drag=useRef(null),queues=useRef(new Map()),versions=useRef({}),serial=useRef(0),mounted=useRef(true),scope=useRef(slide?.id);
  const current=useRef();current.current={slide,annotationMode,timelineIsPlaying,getCanvasCoords,onSelectElement,onSelectAnnotation,save};
  const publish=useCallback((id,points)=>{local.current={...local.current,[id]:points};if(mounted.current)setPositions(local.current);},[]);
  const clear=useCallback(id=>{const next={...local.current};delete next[id];local.current=next;if(mounted.current)setPositions(next);},[]);
  const release=useCallback(session=>{try{if(session.target.hasPointerCapture?.(session.pointerId))session.target.releasePointerCapture(session.pointerId);}catch(_){/* already released */}},[]);
  const cancel=useCallback(()=>{const session=drag.current;if(!session)return;drag.current=null;release(session);publish(session.id,session.points);if(!queues.current.has(session.slideId+':'+session.id))clear(session.id);},[clear,publish,release]);
  const commit=useCallback((session,points)=>{
    const version=++serial.current,key=session.slideId+':'+session.id;
    versions.current[key]=version;publish(session.id,points);
    const previous=queues.current.get(key)||Promise.resolve();
    const pending=previous.catch(()=>{}).then(()=>session.save(session.slideId,session.id,{points}));
    queues.current.set(key,pending);
    pending.catch(()=>{
      if(mounted.current&&scope.current===session.slideId&&versions.current[key]===version)setError('Não foi possível salvar a posição da forma. A posição anterior foi mantida; tente novamente.');
    }).finally(()=>{
      if(queues.current.get(key)===pending)queues.current.delete(key);
      if(mounted.current&&scope.current===session.slideId&&versions.current[key]===version&&drag.current?.id!==session.id)clear(session.id);
    });
  },[clear,publish]);
  const canMove=a=>motion.annotationShape(a)&&!a.locked&&!annotationMode&&!timelineIsPlaying&&typeof save==='function';
  const start=(e,a)=>{
    if(!canMove(a)||(typeof e.button==='number'&&e.button!==0)||drag.current)return;
    e.stopPropagation();e.preventDefault();setError('');
    onSelectElement?.(null);onSelectAnnotation(a.id);e.currentTarget.focus?.({preventScroll:true});
    const points=local.current[a.id]||a.points;
    drag.current={id:a.id,points:points.map(p=>({...p})),at:getCanvasCoords(e),screen:{x:e.clientX,y:e.clientY},pointerId:e.pointerId,target:e.currentTarget,slideId:slide.id,save,moved:false,width:slide.width||960,height:slide.height||540};
    try{e.currentTarget.setPointerCapture?.(e.pointerId);}catch(_){/* window listeners are the fallback */}
  };
  const nudge=(e,a)=>{
    if(!canMove(a)||drag.current||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;
    e.preventDefault();e.stopPropagation();setError('');onSelectElement?.(null);onSelectAnnotation(a.id);
    const step=e.shiftKey?10:1,points=local.current[a.id]||a.points;
    const next=moveShapePoints(points,e.key==='ArrowRight'?step:e.key==='ArrowLeft'?-step:0,e.key==='ArrowDown'?step:e.key==='ArrowUp'?-step:0,slide.width||960,slide.height||540);
    if(JSON.stringify(next)!==JSON.stringify(points))commit({id:a.id,slideId:slide.id,save},next);
  };
  useEffect(()=>{
    function move(e){
      const session=drag.current;if(!session||(e.pointerId!==undefined&&e.pointerId!==session.pointerId))return;
      if(Math.hypot(e.clientX-session.screen.x,e.clientY-session.screen.y)<3&&!session.moved)return;
      session.moved=true;const at=current.current.getCanvasCoords(e);
      session.next=moveShapePoints(session.points,at.x-session.at.x,at.y-session.at.y,session.width,session.height);
      publish(session.id,session.next);
    }
    function end(e){
      const session=drag.current;if(!session||(e.pointerId!==undefined&&e.pointerId!==session.pointerId))return;
      drag.current=null;release(session);
      if(session.moved&&JSON.stringify(session.next)!==JSON.stringify(session.points))commit(session,session.next);
      else if(!queues.current.has(session.slideId+':'+session.id))clear(session.id);
    }
    function abort(e){if(!drag.current||(e?.pointerId!==undefined&&e.pointerId!==drag.current.pointerId))return;cancel();}
    function key(e){if(e.key==='Escape')cancel();}
    window.addEventListener('pointermove',move);window.addEventListener('pointerup',end);window.addEventListener('pointercancel',abort);window.addEventListener('blur',abort);window.addEventListener('keydown',key);window.addEventListener('lostpointercapture',abort);
    return()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',end);window.removeEventListener('pointercancel',abort);window.removeEventListener('blur',abort);window.removeEventListener('keydown',key);window.removeEventListener('lostpointercapture',abort);};
  },[cancel,clear,commit,publish,release]);
  useEffect(()=>{
    if(scope.current!==slide?.id){cancel();scope.current=slide?.id;local.current={};setPositions({});setError('');}
    if(annotationMode||timelineIsPlaying)cancel();
  },[slide?.id,annotationMode,timelineIsPlaying,cancel]);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;const session=drag.current;drag.current=null;if(session)release(session);};},[release]);
  return {positions,error,canMove,start,nudge};
}
