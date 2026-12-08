import {bundledFontsInHtml,withEditorFontLink,CHALK_FONTS} from './timelineFonts';
test('detects only declared bundled font names, including encoded formatted text',()=>{
 const html='<p style="font-family: &quot;Cabin Sketch&quot;, cursive">ação 😀</p>';
 expect(CHALK_FONTS).toHaveLength(2);expect(bundledFontsInHtml(html)).toEqual(['Cabin Sketch']);expect(bundledFontsInHtml('<p>Cabin Sketch</p>')).toEqual([]);
 expect(bundledFontsInHtml('__B64__:'+btoa('<p style="font-family:Cabin Sketch">x</p>'))).toEqual(['Cabin Sketch']);
});
test('preview font link is versioned, idempotent and does not touch text or existing styles',()=>{
 const html='<html><head><style>p{color:red}</style></head><body><p style="font-family:Fredericka the Great">Olá 👩🏽‍🏫</p></body></html>';
 const result=withEditorFontLink(html);expect(result).toContain('editor-fonts.css?v=chalk-v1');expect(result).toContain('p{color:red}');expect(result).toContain('Olá 👩🏽‍🏫');expect(withEditorFontLink(result)).toBe(result);expect(withEditorFontLink('<p>Normal</p>')).toBe('<p>Normal</p>');
});
