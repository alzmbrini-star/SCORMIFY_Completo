import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {renderToStaticMarkup} from 'react-dom/server';
import ComicOptions from './ComicOptions';

test('default mode is inert, selecting HQ is not a generation',()=>{
 expect(renderToStaticMarkup(<ComicOptions config={{}} setConfig={()=>{}}/>)).toBe('');
 const markup=renderToStaticMarkup(<ComicOptions config={{visualCourseMode:'comic_course'}} setConfig={()=>{}}/>);
 expect(markup).toContain('Curso em Quadrinhos');expect(markup).toContain('Selecionar o modo não gera nada');
 expect(markup).toContain('Sem mídia');expect(markup).toContain('Luc');
});

test('editing cast preserves all enabled resources and other config',async()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;
 const config={visualCourseMode:'comic_course',adaptiveAssessments:true,enabledResources:{quiz:true,scenario:true},title:'Teste'};
 const set=jest.fn(),host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 await act(async()=>root.render(<ComicOptions config={config} setConfig={set}/>));
 await act(async()=>host.querySelector('button').click());
 const updated=set.mock.calls[0][0](config);
 expect(updated.enabledResources).toEqual(config.enabledResources);expect(updated.title).toBe('Teste');
 expect(updated.comicOptions.characters).toHaveLength(3);
 expect(updated.comicOptions.characters[0].name).toBe('Lucas');
 await act(async()=>root.unmount());host.remove();
});
