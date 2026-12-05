import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {renderToStaticMarkup} from 'react-dom/server';
import StorytellingOptions from './StorytellingOptions';

test('existing configurations retain direct approach by default',()=>{
 const markup=renderToStaticMarkup(<StorytellingOptions config={{}} setConfig={()=>{}}/>);
 expect(markup).toContain('Abordagem atual');expect(markup).not.toContain('<textarea');
 const parsed=new DOMParser().parseFromString(markup,'text/html');
 expect(parsed.querySelector('input[value="standard"]').checked).toBe(true);
 expect(parsed.querySelector('input[value="storytelling"]').checked).toBe(false);
});

test('story selection does not change visual style, resources or adaptation',async()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;
 const config={visualCourseMode:'standard',adaptiveAssessments:true,enabledResources:{quiz:true,interactive_assessment:true,scenario:true}};
 const set=jest.fn();const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 await act(async()=>root.render(<StorytellingOptions config={config} setConfig={set}/>));
 await act(async()=>host.querySelector('input[value="storytelling"]').click());
 expect(set.mock.calls[0][0](config)).toEqual({...config,narrativeMode:'storytelling'});
 await act(async()=>root.render(<StorytellingOptions config={{...config,narrativeMode:'storytelling'}} setConfig={set}/>));
 expect(host.querySelector('textarea').maxLength).toBe(1500);
 expect(host.textContent).toContain('Quiz tradicional');expect(host.textContent).toContain('não altera cursos salvos');
 await act(async()=>host.querySelector('input[value="standard"]').click());
 expect(set.mock.calls.at(-1)[0](config)).toEqual({...config,narrativeMode:'standard'});
 await act(async()=>root.unmount());host.remove();
});
