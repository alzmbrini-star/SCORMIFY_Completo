import {sanitizeHtmlContent,sanitizeHtmlForDisplay} from './htmlUtils';
import motion from '../lib/timelineMotion';
test('saving Chalk text does not persist display helpers, and preview still loads its font',()=>{
 const text='<p style="font-family:&quot;Fredericka the Great&quot;,serif;font-size:48px"><strong>Ação 🤝</strong> <a href="https://example.com">link</a></p>';
 const display=sanitizeHtmlForDisplay(text);
 expect(display).toContain('data-scormify-editor-fonts');expect(sanitizeHtmlContent(text)).toBe(text);expect(sanitizeHtmlContent(display)).toBe(text);
 expect(motion.supports({type:'html',htmlContent:display})).toBe(true);
 expect(motion.supports({type:'html',htmlContent:sanitizeHtmlContent(text)})).toBe(true);
 expect(sanitizeHtmlForDisplay(sanitizeHtmlContent(display))).toBe(display);
});
