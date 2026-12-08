"""Opt-in timeline runtime and existing licensed handwriting fonts; no providers."""
import base64
from functools import lru_cache
from pathlib import Path

ROOT=Path(__file__).resolve().parent
FONTS={'Architects Daughter':'ArchitectsDaughter.ttf','Indie Flower':'IndieFlower.ttf','Shadows Into Light':'ShadowsIntoLight.ttf'}

@lru_cache(maxsize=8)
def font_css(families=tuple(FONTS)):
    rules=[]
    for family in families:
        if family not in FONTS:continue
        data=(ROOT.parent/'assets/whiteboard/fonts'/FONTS[family]).read_bytes()
        rules.append('@font-face{font-family:"'+family+'";src:url(data:font/ttf;base64,'+base64.b64encode(data).decode()+') format("truetype");font-weight:400;font-style:normal;font-display:swap;}')
    license_text=(ROOT.parent/'assets/whiteboard/fonts/OFL-timeline.txt').read_text(encoding='utf-8')
    return '/* '+license_text+' */\n'+'\n'.join(rules)

def install_motion(html):
    if 'id="scormify-timeline-motion"' in html:return html
    script=(ROOT/'export_assets/timeline-motion.js').read_text(encoding='utf-8')
    return html.replace('</head>','<script id="scormify-timeline-motion">'+script+'</script></head>',1)

def used_font_families(course):
    """Collect only the bounded set of supported fonts before slides are spooled."""
    selected={(element.get('style') or {}).get('fontFamily') for slide in course.get('slides',[]) for element in slide.get('elements',[])}
    return tuple(f for f in FONTS if f in selected)

def install_fonts(html,course,*,families=None):
    if 'id="scormify-special-fonts"' in html:return html
    used=used_font_families(course) if families is None else tuple(f for f in FONTS if f in families)
    if not used:return html
    return html.replace('</head>','<style id="scormify-special-fonts">'+font_css(used)+'</style></head>',1)
