"""Optional Astryx backgrounds: CSS only and no external assets."""
import re
from typing import Literal

Gradient=Literal['oceano','safira','iris']
GradientIntensity=Literal['soft','visible']
INTENSITIES=[{'id':'soft','name':'Suave'},{'id':'visible','name':'Mais visível'}]
PALETTES={
    'oceano': ('Verde-petróleo','#087e70','#86d4cb','145deg'),
    'safira': ('Azul-safira','#315ad1','#a6c3ff','135deg'),
    'iris': ('Violeta-íris','#6741c1','#c8b2ff','155deg'),
}
CATALOG=[{'id':key,'name':value[0]} for key,value in PALETTES.items()]


def suggested(layout):
    if layout in ('astryx-journey','astryx-diagram','astryx-example'):
        return 'oceano'
    if layout in ('astryx-comparison','astryx-editorial'):
        return 'iris'
    return 'safira'


def decorate(document,gradient,intensity='soft'):
    _,light,dark,angle=PALETTES[gradient]
    selector='.ax-agent .ax-page[data-astryx-lesson]'
    tint=f'light-dark({light},{dark})'
    surface='var(--ax-appearance-bg,light-dark(#f4f7fc,#171e2d))'
    def mix(percent):
        return f'color-mix(in srgb,var(--ax-grad-tint) {percent}%,{surface})'

    if intensity=='visible':
        # Same stops as the approved comparison, in both light and dark themes.
        stops=f'{mix(16)},{mix(30)} 52%,{mix(48)}'
    else:
        # Keep the historical rendering for existing choices and unversioned drafts.
        stops=f'{mix(5)},{surface} 50%,{mix(12)}'
    rule=(f'{selector}{{--ax-grad-tint:{tint};background:linear-gradient({angle},'
          f'{stops})!important}}')
    snippet='<style id="scormify-astryx-gradient-v1">'+rule+'</style>'
    document=re.sub(r'<style id="scormify-astryx-gradient-v1">[\s\S]*?</style>','',document,flags=re.I)
    return document.replace('</head>',snippet+'</head>',1) if '</head>' in document else snippet+document
