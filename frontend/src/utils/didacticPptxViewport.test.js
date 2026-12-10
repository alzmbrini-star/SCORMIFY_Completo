import {fitPptxDocument,fitPptxElement} from './didacticPptxViewport';
import {resolveHtmlAssetUrls} from './htmlAssetUrls';
import {wrapInteractiveFullbleed,sanitizeHtmlForDisplay,fitGameElementToSlide} from './htmlUtils';
const raw='<html><body><main><section class="source-grid"><article><div data-didactic-pptx="3" style="aspect-ratio:1920/1080"><p>Original</p><img src="/api/projects/p/assets/source.png"></div></article><figure class="additional"><img src="/api/projects/p/assets/ready.png"><figcaption>Imagem adicional</figcaption></figure></section></main><script>keepOriginal()</script></body></html>';
test('fits saved source and keeps extra image side by side without changing source document',()=>{
 const fixed=fitPptxDocument(raw);
 expect(fixed.replace(/<style id="scormify-pptx-viewport-v1">[\s\S]*?<\/style>/,'')).toBe(raw);
 expect(fitPptxDocument(fixed)).toBe(fixed);
 expect(fixed).toContain('100cqh * 1.77777777778');
 expect(fixed).toContain('minmax(0,.43fr)');
 expect(fixed).toContain('.additional>figcaption{display:none!important}');
});
test.each(['page','fit'])('Editor and preview wrappers do not reinstate scrolling or fixed stage: %s',mode=>{
 const fixed=sanitizeHtmlForDisplay(resolveHtmlAssetUrls(raw,'https://backend.test'));
 expect(fixed).toContain('id="scormify-pptx-viewport-v1"');
 expect(fixed).toContain('https://backend.test/api/projects/p/assets/ready.png');
 const wrapped=wrapInteractiveFullbleed(fixed,mode);
 expect(wrapped).toBe(fixed);expect(wrapped).not.toContain('__scormify_page_mode');expect(wrapped).not.toContain('__scormify_fit_v3');
});
test('unrelated HTML, quiz and SlideKiln are untouched',()=>{
 for(const source of ['<p>Texto</p>','<script id="assessment-data">{}</script>','<iframe data-slidekiln-module="true"></iframe>'])expect(fitPptxDocument(source)).toBe(source);
});
test('legacy 1080px source fits an 820px slide in Editor and previews without altering saved or authored small geometry',()=>{
 const element={id:'original',type:'html',htmlContent:raw,x:0,y:0,width:1920,height:1080};
 const before=JSON.stringify(element);
 expect(fitPptxElement(element,1920,820)).toMatchObject({x:0,y:0,width:1920,height:820});
 expect(fitGameElementToSlide(element,1920,820)).toMatchObject({height:820});
 expect(JSON.stringify(element)).toBe(before);
 const small={...element,width:600};expect(fitPptxElement(small,1920,820)).toBe(small);
});
