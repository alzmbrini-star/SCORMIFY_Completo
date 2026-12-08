import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import Timeline from './Timeline';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

jest.mock('../ui/button', () => {
  const ReactModule = require('react');
  return {
    Button: ({ children, ...props }) => ReactModule.createElement('button', props, children),
  };
});

jest.mock('../ui/input', () => {
  const ReactModule = require('react');
  return {
    Input: (props) => ReactModule.createElement('input', props),
  };
});

jest.mock('../ui/slider', () => {
  const ReactModule = require('react');
  return {
    Slider: ({ className, 'data-testid': dataTestId }) => ReactModule.createElement(
      'div',
      { className, 'data-testid': dataTestId },
    ),
  };
});

jest.mock('../ui/tooltip', () => {
  const ReactModule = require('react');
  const Wrapper = ({ children }) => ReactModule.createElement(
    ReactModule.Fragment,
    null,
    children,
  );
  return {
    Tooltip: Wrapper,
    TooltipContent: Wrapper,
    TooltipTrigger: Wrapper,
  };
});

describe('Timeline clip dragging', () => {
  let container;
  let root;
  let originalRequestAnimationFrame;
  let originalCancelAnimationFrame;
  test.each([false,true])('video is selectable in expanded=%s while quiz-video is excluded and sources are preserved',expanded=>{
    const slide={id:'s',duration:6,elements:[{id:'v',type:'video',embedUrl:'https://iframe.mediadelivery.net/embed/1/2?token=original',startTime:2,endTime:6},{id:'q',type:'video',videoQuizConfig:{checkpoints:[]}}]},before=JSON.stringify(slide),update=jest.fn();
    act(()=>root.render(<Timeline slide={slide} expanded={expanded} onUpdateElement={update}/>));
    const select=container.querySelector('[aria-label="Elemento para animar na timeline"]');
    expect(select.querySelector('option[value="element:v"]').textContent).toBe('Vídeo 1');
    expect(select.querySelector('option[value="element:q"]')).toBeNull();
    act(()=>{select.value='element:v';select.dispatchEvent(new Event('change',{bubbles:true}));});
    act(()=>container.querySelector('[aria-label="Usar efeitos da timeline"]').click());
    expect(update).toHaveBeenCalledWith('v',{timelineMotion:{version:1,entrance:'none',emphasis:'none',exit:'none',duration:.6}});expect(JSON.stringify(slide)).toBe(before);
  });
  test.each([false,true])('Chalk HTML 1 remains selectable in expanded=%s and only the chosen effect is patched',expanded=>{
    const htmlContent='<link data-scormify-editor-fonts rel="stylesheet" href="/api/editor-fonts.css?v=chalk-v1"><p style="font-family:Fredericka the Great;font-size:48px"><strong>Esta fonte é legal 🤝</strong></p>';
    const slide={id:'s',duration:5,elements:[{id:'h',type:'html',htmlContent,startTime:0,endTime:5}],annotations:[{id:'c',type:'circle',points:[{x:1,y:1},{x:30,y:30}]}]},before=JSON.stringify(slide),update=jest.fn();
    act(()=>root.render(<Timeline slide={slide} expanded={expanded} currentTime={0} onTimeChange={()=>{}} onPlayPause={()=>{}} onUpdateElement={update} onUpdateAnnotation={()=>{}}/>));
    const select=container.querySelector('[aria-label="Elemento para animar na timeline"]');
    expect(select.querySelector('option[value="element:h"]').textContent).toBe('HTML 1');
    expect(select.querySelector('option[value="annotation:c"]')).not.toBeNull();
    act(()=>{select.value='element:h';select.dispatchEvent(new Event('change',{bubbles:true}));});
    act(()=>container.querySelector('[aria-label="Usar efeitos da timeline"]').click());
    expect(update).toHaveBeenCalledWith('h',{timelineMotion:{version:1,entrance:'none',emphasis:'none',exit:'none',duration:.6}});
    expect(JSON.stringify(slide)).toBe(before);
  });
  test.each([false,true])('duration slider works in expanded=%s without changing slide contents',expanded=>{
    const slide={id:'s',duration:6,elements:[],annotations:[]},before=JSON.stringify(slide),update=jest.fn();
    act(()=>root.render(<Timeline slide={slide} expanded={expanded} onUpdateSlide={update}/>));
    const slider=container.querySelector('[aria-label="Ajustar duração do slide na timeline"]');
    act(()=>{slider.dispatchEvent(new Event('pointerdown',{bubbles:true}));slider.value='20';slider.dispatchEvent(new Event('input',{bubbles:true}));});
    expect(update).not.toHaveBeenCalled();act(()=>slider.dispatchEvent(new Event('pointerup',{bubbles:true})));
    expect(update).toHaveBeenCalledWith({duration:20});expect(update).toHaveBeenCalledTimes(1);expect(JSON.stringify(slide)).toBe(before);
  });

  test('shape selector dispatches to annotations even when IDs collide with elements',()=>{
    const onUpdateElement=jest.fn(),onUpdateAnnotation=jest.fn();
    act(()=>root.render(<Timeline slide={{id:'s',duration:6,elements:[{id:'same',type:'image',startTime:0,endTime:6}],annotations:[{id:'same',type:'rectangle',points:[{x:0,y:0},{x:90,y:90}],startTime:0,endTime:6}]}} currentTime={0} onUpdateElement={onUpdateElement} onUpdateAnnotation={onUpdateAnnotation} onTimeChange={()=>{}} onPlayPause={()=>{}}/>));
    const select=container.querySelector('[aria-label="Elemento para animar na timeline"]');
    expect(select.querySelector('option[value="annotation:same"]').textContent).toContain('Retângulo');
    act(()=>{select.value='annotation:same';select.dispatchEvent(new Event('change',{bubbles:true}));});
    act(()=>container.querySelector('[aria-label="Preencher forma"]').click());
    expect(onUpdateAnnotation).toHaveBeenCalledWith('same',{fillColor:'#7c3aed'});expect(onUpdateElement).not.toHaveBeenCalled();
  });

  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);

    originalRequestAnimationFrame = window.requestAnimationFrame;
    originalCancelAnimationFrame = window.cancelAnimationFrame;
    window.requestAnimationFrame = (callback) => {
      callback();
      return 1;
    };
    window.cancelAnimationFrame = jest.fn();
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    window.requestAnimationFrame = originalRequestAnimationFrame;
    window.cancelAnimationFrame = originalCancelAnimationFrame;
  });

  it('previews locally and persists only once when the drag ends', async () => {
    const onUpdateElement = jest.fn(() => Promise.resolve({
      id: 'element-1',
      startTime: 3,
      endTime: 5,
    }));
    const slide = {
      id: 'slide-1',
      duration: 10,
      elements: [{
        id: 'element-1',
        type: 'text',
        content: 'Elemento',
        startTime: 1,
        endTime: 3,
      }],
      annotations: [],
      audio: [],
    };

    await act(async () => {
      root.render(
        <Timeline
          slide={slide}
          onUpdateElement={onUpdateElement}
        />,
      );
    });

    const tracks = container.querySelector('[data-testid="timeline-tracks"]');
    const clip = container.querySelector('[data-testid="timeline-clip-element-1"]');
    tracks.getBoundingClientRect = () => ({
      left: 0,
      right: 1000,
      top: 0,
      bottom: 200,
      width: 1000,
      height: 200,
      x: 0,
      y: 0,
      toJSON: () => {},
    });

    act(() => {
      clip.dispatchEvent(new MouseEvent('mousedown', {
        bubbles: true,
        clientX: 100,
        button: 0,
      }));
    });

    act(() => {
      window.dispatchEvent(new MouseEvent('mousemove', {
        bubbles: true,
        clientX: 300,
        button: 0,
      }));
    });

    expect(onUpdateElement).not.toHaveBeenCalled();
    expect(clip.style.left).toBe('30%');

    await act(async () => {
      window.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      await Promise.resolve();
    });

    expect(onUpdateElement).toHaveBeenCalledTimes(1);
    expect(onUpdateElement).toHaveBeenCalledWith('element-1', {
      startTime: 3,
      endTime: 5,
    });
  });
});
