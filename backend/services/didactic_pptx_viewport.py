"""Display-only containment for native didactic PPTX documents, including saved courses."""
import re
from pathlib import Path

CSS = Path(__file__).with_name('export_assets').joinpath('didactic-pptx-viewport.css').read_text(encoding='utf-8')
MARKER = 'scormify-pptx-viewport-v1'

def pptx_geometry(element, width, height):
    document=element.get('htmlContent') or ''
    if element.get('type')!='html' or 'class="source-grid"' not in document or 'data-didactic-pptx="' not in document:
        return {}
    try:
        width,height=float(width),float(height)
        x,y,w,h=(float(element.get(k) or 0) for k in ('x','y','width','height'))
    except (ValueError,TypeError):return {}
    if width>0 and height>0 and 0<=x<=width*.05 and 0<=y<=height*.05 and w>=width*.95 and h>=height*.95:
        return {'x':0,'y':0,'width':width,'height':height,'objectFit':'cover','htmlDisplayMode':'page'}
    return {}

def fit_pptx_document(document):
    if not isinstance(document, str):
        return document
    if 'class="source-grid"' not in document or '<article>' not in document:
        return document
    canvas = re.search(r'<div\s+data-didactic-pptx="\d+"[^>]*\baspect-ratio:([\d.]+)/([\d.]+)', document)
    if not canvas:
        return document
    width, height = map(float, canvas.groups())
    if not (width > 0 and height > 0 and .1 <= width / height <= 10):
        return document
    document=re.sub(r'<style id="'+MARKER+r'">[\s\S]*?</style>','',document,count=1)
    style = '<style id="' + MARKER + '">' + CSS.replace('__PPTX_RATIO__', format(width / height, '.12g')) + '</style>'
    return re.sub(r'</html\s*>', lambda m: style + m.group(0), document, count=1, flags=re.I)
