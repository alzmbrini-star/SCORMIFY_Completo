import {useEffect, useRef} from 'react';

// One wall-clock driven loop per playback session, not one timer per render.
// Interactive media keep ownership of their own clocks.
export default function usePreviewPlayback({playing, externalClock, slideKey, duration, time, onTime, onComplete}) {
  const latest = useRef({time, onTime, onComplete});
  latest.current = {time, onTime, onComplete};
  useEffect(() => {
    if (!playing || externalClock) return;
    let active = true, frame;
    const origin = performance.now() - latest.current.time * 1000;
    const tick = now => {
      if (!active) return;
      const elapsed = Math.max(0, (now - origin) / 1000);
      if (elapsed >= duration) {
        active = false;
        latest.current.onComplete();
        return;
      }
      latest.current.onTime(elapsed);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { active = false; cancelAnimationFrame(frame); };
  }, [playing, externalClock, slideKey, duration]);
}
