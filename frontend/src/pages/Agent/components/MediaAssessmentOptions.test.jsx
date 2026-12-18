import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createRoot} from 'react-dom/client';
import {act} from 'react';
import MediaAssessmentOptions,{assessmentMediaSettings,assessmentMediaSummary} from './MediaAssessmentOptions';

test('new traditional Quiz uses its own renderer and is not an image assessment',()=>{
 const slide={type:'quiz',assessmentRequest:{presentation:'traditional',questionCount:3,images:false}};
 const html=renderToStaticMarkup(<MediaAssessmentOptions slide={slide} media={{}} onChange={()=>{}}/>);
 expect(html).toContain('Incluir Quiz tradicional');expect(html).toContain('24 px');
 expect(html).not.toContain('Converter este Quiz');expect(html).not.toContain('Gerar imagem IA');
 expect(assessmentMediaSummary({slides:[slide,{assessmentRequest:{questionCount:3,images:true}}]},{})).toEqual({assessments:1,questions:3,images:3});
});

test('initial adaptive choice flows to Media without converting traditional quiz and explicit override wins',()=>{
 expect(assessmentMediaSettings({type:'quiz',adaptiveMode:true},{})).toMatchObject({enabled:false,adaptiveMode:true});
 const planned={assessmentRequest:{questionCount:3,images:true,adaptiveMode:true}};
 expect(assessmentMediaSettings(planned,{})).toMatchObject({enabled:true,adaptiveMode:true});
 expect(assessmentMediaSettings(planned,{interactiveAssessment:{enabled:true,adaptiveMode:false}}).adaptiveMode).toBe(false);
 expect(assessmentMediaSettings({guidedActivity:{questions:[{},{},{}],adaptiveMode:true}},{}).adaptiveMode).toBe(true);
});

test('options preserve separate slide media and default to explicit opt-in',()=>{
 expect(assessmentMediaSettings({type:'content'},{type:'heygen'}).enabled).toBe(false);
 const media={type:'youtube',url:'https://example.test/video',interactiveAssessment:{enabled:true,questionCount:4,images:false}};
 expect(assessmentMediaSettings({type:'quiz'},media)).toEqual(media.interactiveAssessment);
 expect(media.type).toBe('youtube');
});

test('media displays additive and conversion choices with image credits and storage',()=>{
 const html=renderToStaticMarkup(<MediaAssessmentOptions slide={{type:'content'}} media={{interactiveAssessment:{enabled:true,questionCount:2,images:true}}} onChange={()=>{}}/>);
 expect(html).toContain('Acrescentar Avaliação interativa após este slide');
 expect(html).toContain('biblioteca');expect(html).toContain('créditos');
 const quiz=renderToStaticMarkup(<MediaAssessmentOptions slide={{type:'quiz'}} media={{}} onChange={()=>{}}/>);
 expect(quiz).toContain('Converter este Quiz');
});

test('guided counts and disabled images remain correct in Media',()=>{
 const storyboard={guidedPath:{assessmentImages:false},slides:[{guidedActivity:{questions:[{},{}]}},{assessmentRequest:{questionCount:3,images:true}},{type:'content'}]};
 expect(assessmentMediaSummary(storyboard,{})).toEqual({assessments:2,questions:5,images:3});
 expect(assessmentMediaSummary(storyboard,{'1':{interactiveAssessment:{enabled:false,questionCount:3,images:true}}})).toEqual({assessments:1,questions:2,images:0});
});

test('checkbox sends settings without changing other media fields',async()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;
 const host=document.createElement('div'); document.body.append(host);
 const root=createRoot(host);const changed=jest.fn();
 await act(async()=>root.render(<MediaAssessmentOptions slide={{type:'content'}} media={{type:'kling'}} onChange={changed}/>));
 await act(async()=>host.querySelector('input[type="checkbox"]').click());
 expect(changed).toHaveBeenCalledWith({enabled:true,questionCount:3,images:true});
 await act(async()=>root.unmount());host.remove();
});

test('module context is an explicit opt-in and preserves counts images and adaptive mode',async()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const changed=jest.fn();
 const settings={enabled:true,questionCount:3,images:true,adaptiveMode:true};
 await act(async()=>root.render(<MediaAssessmentOptions slide={{type:'content',moduleName:'Unidade'}} media={{interactiveAssessment:settings}} onChange={changed}/>));
 const checkbox=host.querySelector('[aria-label="Usar conteúdo completo do módulo na avaliação"]');
 expect(checkbox.checked).toBe(false);
 await act(async()=>checkbox.click());
 expect(changed).toHaveBeenCalledWith({...settings,contextScope:'module'});
 expect(settings.contextScope).toBeUndefined();
 await act(async()=>root.unmount());host.remove();
});
