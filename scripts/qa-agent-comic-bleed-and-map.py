"""Exercise the real HTML and SCORM players locally using synthetic test assets."""
import asyncio
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import threading
import zipfile

from PIL import Image, ImageDraw
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from models import Project
from services.comic_course import render
from services.html_exporter import generate_standalone_html
from services.scorm_exporter import export_scorm_package
from tests.test_comic_editorial import source
from tests.test_course_display_layout import problem_map


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


async def prepare(folder, kind):
    assets = folder/'qa-bleed'/'assets'
    assets.mkdir(parents=True)
    for i, (w, h) in enumerate(((840, 560), (720, 640), (960, 370))):
        art = Image.new('RGB', (w,h), '#b8d3c9')
        draw = ImageDraw.Draw(art)
        for corner, color in zip(((0,0),(w-35,0),(0,h-35),(w-35,h-35)),
                                 ('#581845','#cc3232','#1338be','#228c58')):
            x,y=corner
            draw.rectangle((x,y,x+34,y+34),color)
        art.save(assets/f'frame-{i}.png')
    count = 2 if kind == 'dupla' else 3
    spec, _ = source(count)
    urls = [f'/api/projects/qa-bleed/assets/frame-{i}.png' for i in range(count)]
    document = problem_map() if kind == 'mapa' else render(spec, 'QA', urls, explanation_html='<p>Conceito de teste.</p>')
    slide = {'id':'s','title':'QA','order':0,'width':1920,'height':1080,'duration':5,
             'elements':[{'id':'e','type':'html','x':0,'y':0,'width':1920,'height':1080,
                          'htmlDisplayMode':'page','htmlContent':document}]}
    project = {'id':'qa-bleed','name':'QA sem provedores','course':{'slides':[slide]},'enableVlibras':False}
    await generate_standalone_html(project, str(assets), output_path=str(folder/'course.html'))
    package = export_scorm_package(Project(**project),str(folder),str(folder/'archives'))
    with zipfile.ZipFile(package) as archive:
        archive.extractall(folder/'scorm')


async def active_frame(page, selector):
    for _ in range(80):
        for frame in page.frames:
            try:
                if await frame.locator(selector).first.is_visible():
                    return frame
            except Exception:
                continue
        await page.wait_for_timeout(125)
    raise AssertionError('Visible player iframe not found: ' + selector)


async def check_map(frame):
    labels = ('Problema','Causa','Impacto','Contexto')
    for i, label in enumerate(labels):
        node = frame.get_by_role('button', name=label, exact=True)
        if i == 0:
            # Activate by clicking the visible label, not a point on the edge.
            await node.locator('text').click(force=True)
        else:
            await node.press('Enter' if i%2 else 'Space')
        title = frame.locator('aside strong')
        assert await title.inner_text() == label
        assert await frame.locator('aside p').inner_text() == await node.get_attribute('data-detail')
        assert await frame.locator('g[aria-pressed=true]').count() == 1


async def check_comic(frame, count):
    await frame.wait_for_function(f'document.querySelectorAll(".art[data-bleed-ready]").length === {count}')
    metrics = await frame.locator('canvas.comic-safe-bleed').evaluate_all("""canvases=>canvases.map(c=>{
      const box=c.getBoundingClientRect(), calls=c._qaDraws??[], source=c.parentElement.querySelector('img');
      const group=c.closest('.scene').querySelector('.dialogues').getBoundingClientRect();
      const core=calls.findLast(([sx,sy,sw,sh])=>!sx&&!sy&&sw===source.naturalWidth&&sh===source.naturalHeight);
      const slope=parseFloat(c.style.getPropertyValue('--bleed-slope'));
      const width=parseFloat(c.style.width), scale=box.height/parseFloat(c.style.height);
      return {lean:c.dataset.lean,clip:getComputedStyle(c).clipPath,core:!!core,
       ratio:core?Math.abs(core[6]/core[7]-source.naturalWidth/source.naturalHeight)<.001:false,
       safe:core&&core[4] >= (c.dataset.lean==='left'?slope:0)-.01
         && core[4]+core[6]<=width-(c.dataset.lean==='right'?slope:0)+.01,
       speech:core&&group.top >= box.top+(core[5]+core[7])*scale-1&&group.bottom<=box.bottom+1
         && group.left>=box.left-.5&&group.right<=box.right+.5};
    })""")
    assert [m['lean'] for m in metrics] == ['right','left']+(['none'] if count==3 else []), metrics
    assert all(m['clip']!='none' for m in metrics[:2]), metrics
    assert all(m['core'] and m['ratio'] and m['safe'] and m['speech'] for m in metrics), metrics
    await frame.locator('.art img').first.press('Enter')
    assert await frame.locator('#art-dialog').is_visible()
    await frame.locator('#close-art').click()
    assert not await frame.locator('#art-dialog').is_visible()
    for _ in range(5):
        if await frame.locator('.practice:not([hidden])').count():
            break
        await frame.locator('#next').click()
    practice = frame.locator('.practice:not([hidden])')
    await practice.locator('input').first.check()
    await practice.locator('.check').click()
    assert await practice.locator('.feedback').is_visible()
    await practice.locator('.reset').click()
    assert await practice.locator('.feedback').is_hidden()


async def main():
    with TemporaryDirectory(prefix='qa-agent-hq-') as directory:
        root=Path(directory)
        for kind in ('mapa','dupla','trio'):
            await prepare(root/kind,kind)
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(QuietHandler,directory=str(root)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            async with async_playwright() as p:
                browser=await p.chromium.launch(channel='chrome', headless=True)
                for kind in ('mapa','dupla','trio'):
                    for fmt in ('course.html','scorm/index.html'):
                        page=await browser.new_page(viewport={'width':1600,'height':1000})
                        async def local_only(route):
                            if route.request.url.startswith((f'http://127.0.0.1:{server.server_port}/','data:','about:','blob:')):
                                await route.continue_()
                            else:
                                await route.abort()
                        await page.route('**/*',local_only)
                        await page.add_init_script("""
                            const ctx=CanvasRenderingContext2D.prototype, draw=ctx.drawImage;
                            ctx.drawImage=function(...args){
                             if(this.canvas.classList.contains('comic-safe-bleed')){
                              (this.canvas._qaDraws??=[]).push(args.slice(1));
                             }
                             return draw.apply(this,args);
                            };
                        """)
                        await page.goto(f'http://127.0.0.1:{server.server_port}/{kind}/{fmt}',wait_until='domcontentloaded')
                        start=page.get_by_role('button',name='Iniciar curso')
                        if await start.count() and await start.first.is_visible():
                            await start.first.click()
                        selector='.scormify-problem-map-v1' if kind=='mapa' else '.scene>.art'
                        frame=await active_frame(page,selector)
                        await page.locator('#scormify-loader').wait_for(state='hidden',timeout=30000)
                        if kind=='mapa':
                            await check_map(frame)
                        else:
                            await check_comic(frame,2 if kind=='dupla' else 3)
                        print(kind,fmt,'OK',flush=True)
                        await page.close()
                await browser.close()
        finally:
            server.shutdown()


if __name__=='__main__':
    asyncio.run(main())
