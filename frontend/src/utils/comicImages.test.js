import { prepareComicImages } from './comicImages';
import { sanitizeHtmlContent, wrapInteractiveFullbleed } from './htmlUtils';

const url='/api/projects/pilot-1/assets/ai_img_abcdef123456.png';
const body=`<style id="comic-presentation-v3">.art img{height:100%;object-fit:contain}</style><body data-comic-course="v3"><img alt="Cena original" src="${url}"><p>Fala original</p><script>const answer=1;const example='<img src="${url}">';</script><button id="check">Conferir</button></body>`;

test('display switches only real generated artwork to existing derivatives',()=>{
 const result=prepareComicImages(body);
 expect(result).toBe(body.replace(`alt="Cena original" src="${url}"`,`alt="Cena original" src="${url}?astryx_image=v1"`));
 expect(prepareComicImages(result)).toBe(result);
 expect(body).not.toContain('?astryx_image');
 expect(wrapInteractiveFullbleed(body)).toContain(`src="${url}?astryx_image=v1"`);
 expect(sanitizeHtmlContent(body)).not.toContain('?astryx_image');
});

test.each(['logo.png','screenshot.png','ai_img_abcdef123456.gif','assessment_abcdef123456.png'])('does not touch unrelated artwork %s',name=>{
 const original=body.replaceAll(url,`/api/projects/pilot-1/assets/${name}`);
 expect(prepareComicImages(original)).toBe(original);
});

test('keeps queries, data URLs and non-HQ courses opaque',()=>{
 for(const other of [url+'?custom=1','data:image/png;base64,abc','https://outside.test/image.png']) {
  const original=body.replaceAll(url,other);expect(prepareComicImages(original)).toBe(original);
 }
 expect(prepareComicImages(body.replaceAll('v3','v2'))).toBe(body.replaceAll('v3','v2'));
});

test('new overlay reader reuses display derivatives without changing stored source',()=>{
 const source=body.replace('comic-presentation-v3','comic-reader-v4');
 const display=prepareComicImages(source);
 expect(display).toContain(`src="${url}?astryx_image=v1"`);
 expect(source).not.toContain('?astryx_image');
 expect(display).toContain("const example='<img src=\""+url+"\">'");
});
