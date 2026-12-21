import {cleanEditorFragment, editorTextError, hasRichText, needsHtmlEditor, validRichTextUrl} from './richTextSafety';

test('keeps ordinary rich formatting and rejects interactive controls from a paste', () => {
  const clean = cleanEditorFragment('<p style="font-size:24px"><b>Conceito</b></p><button type="button">Controle</button><style>p{color:red}</style>');
  expect(clean).toContain('font-size:24px');
  expect(clean).toContain('<b>Conceito</b>');
  expect(clean).not.toContain('<button');
  expect(clean).not.toContain('<style');
  expect(hasRichText('<p><br> </p>')).toBe(false);
  expect(hasRichText('<img src="/api/assets/image.png" alt="Ilustração">')).toBe(true);
});

test('generated text keeps headings, emphasis and tables, without external resources', () => {
  const clean = cleanEditorFragment('<h2>Título</h2><p><em>Texto</em></p><img src="/api/assets/img.png"><table><tr><th colspan="2">Item</th></tr></table>', {generated:true});
  expect(clean).toContain('<h2>Título</h2>');
  expect(clean).toContain('<em>Texto</em>');
  expect(clean).toContain('<th colspan="2">Item</th>');
  expect(clean).not.toContain('<img');
});

test('identifies whole pages and interactions without rejecting regular formatted text', () => {
  expect(needsHtmlEditor({htmlContent:'<!doctype html><html><body>Documento</body></html>'})).toBe(true);
  expect(needsHtmlEditor({htmlContent:'<div data-comic-reader="v4">HQ</div>'})).toBe(true);
  expect(needsHtmlEditor({htmlContent:'<p>Texto</p>',assessmentConfig:{}})).toBe(true);
  expect(needsHtmlEditor({htmlContent:'<style>.card{padding:20px}</style><div class="card">Cartão</div>'})).toBe(true);
  expect(needsHtmlEditor({htmlContent:'<link data-scormify-editor-fonts rel="stylesheet" href="/api/editor-fonts.css?v=chalk-v1"><p>Texto</p>'})).toBe(false);
});

test('links and images only accept compatible destinations', () => {
  expect(validRichTextUrl(' https://example.test/page ')).toBe('https://example.test/page');
  expect(validRichTextUrl('mailto:tutor@example.test')).toBe('mailto:tutor@example.test');
  expect(validRichTextUrl('mailto:tutor@example.test',{image:true})).toBe('');
  expect(validRichTextUrl('/api/assets/image.png',{image:true})).toBe('/api/assets/image.png');
  expect(validRichTextUrl('ftp://example.test/file')).toBe('');
  expect(validRichTextUrl('data:text/plain,Texto',{image:true})).toBe('');
});

test('distinguishes common generation failures without displaying the network error payload', () => {
  expect(editorTextError({response:{status:401}})).toMatch(/sessão expirou/);
  expect(editorTextError({response:{status:422,data:{detail:[{msg:'invalid'}]}}})).toMatch(/3 e 4.000/);
  expect(editorTextError({response:{status:503,data:{detail:'O limite do provedor foi atingido.'}}})).toMatch(/limite do provedor/);
  expect(editorTextError({code:'ECONNABORTED'})).toMatch(/demorou/);
  expect(editorTextError({message:'private failure data'})).toMatch(/Confira a conexão/);
});
