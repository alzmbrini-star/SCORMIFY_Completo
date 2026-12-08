"""Opt-in timeline runtime and existing licensed handwriting fonts; no providers."""
import base64
import re
import json
from html import unescape
from functools import lru_cache
from pathlib import Path

ROOT=Path(__file__).resolve().parent
FONTS={'Architects Daughter':'ArchitectsDaughter.ttf','Indie Flower':'IndieFlower.ttf','Shadows Into Light':'ShadowsIntoLight.ttf','Cabin Sketch':'CabinSketch.ttf','Fredericka the Great':'FrederickaTheGreat.ttf'}

def html_font_families(markup):
    if not isinstance(markup,str):return ()
    if markup.startswith('__B64__:'):
        try:markup=base64.b64decode(markup[8:]).decode('utf-8')
        except (ValueError,UnicodeError):return ()
    markup=unescape(markup)
    declarations=' '.join(re.findall(r'font-family\s*:\s*([^;}<>]+)',markup,re.I)+re.findall(r'<font\b[^>]*\bface=["\']([^"\']+)',markup,re.I)).casefold()
    return tuple(f for f in FONTS if f.casefold() in declarations)

def inline_font_document(markup):
    used=html_font_families(markup)
    if not used or 'id="scormify-frame-fonts"' in markup:return markup
    tag='<style id="scormify-frame-fonts">'+font_css(used)+'</style>'
    return re.sub(r'</head\s*>',lambda _:tag+'</head>',markup,count=1,flags=re.I) if re.search(r'</head\s*>',markup,re.I) else tag+markup

@lru_cache(maxsize=8)
def font_css(families=tuple(FONTS)):
    rules=[]
    for family in families:
        if family not in FONTS:continue
        data=(ROOT.parent/'assets/whiteboard/fonts'/FONTS[family]).read_bytes()
        rules.append('@font-face{font-family:"'+family+'";src:url(data:font/ttf;base64,'+base64.b64encode(data).decode()+') format("truetype");font-weight:400;font-style:normal;font-display:swap;}')
    license_text=(ROOT.parent/'assets/whiteboard/fonts/OFL-timeline.txt').read_text(encoding='utf-8')
    for family,license_file in [('Cabin Sketch','OFL-CabinSketch.txt'),('Fredericka the Great','OFL-FrederickaTheGreat.txt')]:
        if family in families:license_text+='\n'+(ROOT.parent/'assets/whiteboard/fonts'/license_file).read_text(encoding='utf-8')
    return '/* '+license_text+' */\n'+'\n'.join(rules)

def install_motion(html):
    if 'id="scormify-timeline-motion"' in html:return html
    script=(ROOT/'export_assets/timeline-motion.js').read_text(encoding='utf-8')
    return html.replace('</head>','<script id="scormify-timeline-motion">'+script+'</script></head>',1)

def used_font_families(course):
    """Collect only the bounded set of supported fonts before slides are spooled."""
    selected=set()
    for slide in course.get('slides',[]):
        for element in slide.get('elements',[]):
            family=str((element.get('style') or {}).get('fontFamily') or '').casefold()
            selected.update(f for f in FONTS if f.casefold() in family)
            selected.update(html_font_families(element.get('htmlContent') or ''))
    return tuple(f for f in FONTS if f in selected)

def install_fonts(html,course,*,families=None):
    if 'id="scormify-special-fonts"' in html:return html
    used=used_font_families(course) if families is None else tuple(f for f in FONTS if f in families)
    if not used:return html
    helper='''<script>(function(){var names=__FAMILIES__;window.ScormifyBundledFonts={wrap:function(doc){if(!/font-family|<font\\b[^>]*face=/i.test(doc)||!names.some(function(n){return doc.toLowerCase().indexOf(n.toLowerCase())>=0;})||doc.indexOf('id="scormify-frame-fonts"')>=0)return doc;var css=document.getElementById('scormify-special-fonts');if(!css)return doc;var tag='<style id="scormify-frame-fonts">'+css.textContent+'</style>';return /<\\/head\\s*>/i.test(doc)?doc.replace(/<\\/head\\s*>/i,tag+String.fromCharCode(60,47)+'head>'):tag+doc;}};})();</script>'''.replace('__FAMILIES__',json.dumps(used))
    return html.replace('</head>','<style id="scormify-special-fonts">'+font_css(used)+'</style>'+helper+'</head>',1)
