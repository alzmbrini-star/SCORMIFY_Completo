import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import DidacticPptxPreview,{pptxPreviewDocument} from './DidacticPptxPreview';
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=> 'https://backend.test'}));
test('native source canvas is isolated from prose styles and never executes source scripts',()=>{
 const source='<div data-didactic-pptx="1" style="container-type:inline-size"><p style="color:#fff">Texto original</p><img src="/api/projects/test/assets/docx.png"><script>alert(1)</script></div>';
 const doc=pptxPreviewDocument(source);
 expect(doc).toContain('container-type:inline-size');expect(doc).toContain('Texto original');
 expect(doc).toContain('https://backend.test/api/projects/test/assets/docx.png');expect(doc).not.toContain('alert(1)');expect(doc).toContain('[data-pptx-text]');
 const markup=renderToStaticMarkup(<DidacticPptxPreview slide={{title:'Original',originalSlide:2,elements:[{content:source}]}}/>);
 expect(markup).toContain('sandbox="allow-scripts"');expect(markup).toContain('Slide original 2');expect(markup).toContain('Composição PPTX: Original');
});
