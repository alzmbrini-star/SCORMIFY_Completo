"""Optional dark Astryx themes: solid reading cards and CSS-only backgrounds."""
import re
from typing import Literal

Gradient=Literal['oceano','safira','iris']
GradientIntensity=Literal['soft','visible']
INTENSITIES=[{'id':'soft','name':'Suave'},{'id':'visible','name':'Mais visível'}]
PALETTES={
    'oceano': ('Verde-petróleo','#c0ece5','145deg',
               '#131923 15%,#172128 74%,#192b30','#253840 3%,#345256 64%,#456a6b'),
    'safira': ('Azul-safira','#d1e2ff','135deg',
               '#131923 15%,#182234 74%,#1f3048','#23334f 3%,#334d72 64%,#48638a'),
    'iris': ('Violeta-íris','#eadbff','155deg',
             '#131923 15%,#222032 74%,#2e2942','#332a49 3%,#463757 64%,#624d78'),
}
CATALOG=[{'id':key,'name':value[0]} for key,value in PALETTES.items()]
DARK_MODEL='dark-v1'
STYLE_ID='scormify-astryx-gradient-v1'
_STYLE=re.compile(r'<style id="'+STYLE_ID+r'">[\s\S]*?</style>',re.I)
_LEGACY_TINTS={'oceano':('#087e70','#86d4cb'),'safira':('#315ad1','#a6c3ff'),'iris':('#6741c1','#c8b2ff')}

_PAGE='.ax-agent .ax-page[data-astryx-lesson]'
_LIST=f'{_PAGE} .ax-reading>.ax-copy>:is(ol,ul):has(>li:nth-child(2)):not(:has(>:not(li),>li:nth-child(25)))'
_CARDS=f'{_LIST}>li'
_SIMPLE=(f'{_PAGE} .ax-reading:has(>.ax-copy:only-child>:is(ol,ul):only-child>li:nth-child(2))'
          ':not(:has(>.ax-copy>:is(ol,ul)>li:nth-child(4)))')
_DARK_CARDS='''
html.ax-viewport-document:has(.ax-agent .ax-page[data-astryx-lesson]){scrollbar-gutter:auto!important;background:#131923!important}
html body:has(.ax-page[data-astryx-lesson]){background:#131923!important;color-scheme:dark}
.ax-agent .ax-page[data-astryx-lesson].ax-viewport{max-width:none!important;color-scheme:dark!important}
.ax-agent .ax-page[data-astryx-lesson]>.ax-kicker{
  color:var(--ax-muted)!important;background:transparent!important;padding:0!important;
  border:0!important;box-shadow:none!important;text-align:left;
}
.ax-agent .ax-page[data-astryx-lesson] .ax-reading{scrollbar-gutter:auto}
.ax-agent .ax-page[data-astryx-lesson] .ax-copy blockquote{
  background:var(--ax-surface)!important;color:var(--ax-ink)!important;border-color:var(--ax-border)!important
}
.ax-agent .ax-page[data-astryx-lesson] .ax-copy :is(mark,mark *){
  background:#394656!important;color:var(--ax-ink)!important
}
'''


def _journey():
    # Do not remove or move any author or motion node. Only restyle list items,
    # replacing the decorative pseudo-elements with a compact number.
    return f'''
{_PAGE}.ax-viewport{{padding:clamp(16px,4vw,80px) clamp(18px,5.4vw,108px)!important}}
{_PAGE}>.ax-kicker{{font-size:clamp(11px,1.38vw,25px)!important;font-weight:750;letter-spacing:.13em}}
{_PAGE} .ax-viewport-text>:is(h1,h2){{
  font-size:clamp(26px,5.8vw,104px)!important;letter-spacing:-.035em;line-height:1.12!important;
  font-weight:760!important;color:var(--ax-ink)!important;background:transparent!important;
  border:0!important;padding:0!important;margin:0!important;max-width:none;max-height:none;overflow-wrap:anywhere
}}
{_PAGE} .ax-viewport-text>.ax-rule{{display:none}}
{_PAGE} .ax-reading{{padding-inline-end:0}}
{_LIST}{{background:none!important;gap:clamp(9px,2.2vw,40px)!important;counter-reset:ax-dark-module}}
{_CARDS}{{
  counter-increment:ax-dark-module;list-style-position:inside;
  background:var(--ax-surface)!important;border:1px solid var(--ax-border);
  border-radius:clamp(8px,1.85vw,34px);margin:0!important;padding:clamp(10px,2vw,38px)!important;
  min-height:0;min-width:0;text-align:left;color:var(--ax-ink)!important;
  font-size:clamp(16px,2.9vw,50px)!important;font-weight:650;line-height:1.28!important
}}
{_CARDS}::marker{{content:""}}
{_CARDS}::before{{
  content:counter(ax-dark-module,decimal-leading-zero);display:block;position:static;inset:auto;width:auto;height:auto;
  margin:0 0 .38em;border:0;border-radius:0;transform:none;box-shadow:none;background:none!important;color:var(--ax-muted);
  font-weight:750;font-size:clamp(11px,1.55vw,26px);line-height:1.15
}}
{_CARDS}::after{{content:none!important;display:none!important}}
@media(min-width:601px){{
  {_SIMPLE}{{display:flex;flex-direction:column}}
  {_SIMPLE}>.ax-copy{{margin-block-start:auto}}
}}
@media(max-width:600px){{
  {_LIST}{{margin-block-start:18px;grid-template-columns:minmax(0,1fr)!important}}
}}
'''


def _solid_sections(layout):
    if layout=='astryx-journey':
        return _journey()
    if layout in ('astryx-comparison','astryx-diagram','cards'):
        rules=f'''{_PAGE} .ax-reading>.ax-copy>:is(ol,ul)>li{{background:var(--ax-surface)!important}}
{_PAGE} .ax-reading>.ax-copy>:is(ol,ul)>li::marker{{color:var(--ax-muted)}}'''
        if layout=='astryx-diagram':
            rules+=f'{_PAGE} .ax-reading>.ax-copy>ol>li::before{{content:none}}'
        return rules
    return ''


def suggested(layout):
    if layout in ('astryx-journey','astryx-diagram','astryx-example'):
        return 'oceano'
    if layout in ('astryx-comparison','astryx-editorial'):
        return 'iris'
    return 'safira'


def _legacy_css(gradient,angle,intensity):
    light,dark=_LEGACY_TINTS[gradient]
    surface='var(--ax-appearance-bg,light-dark(#f4f7fc,#171e2d))'
    def mix(percent):
        return f'color-mix(in srgb,var(--ax-grad-tint) {percent}%,{surface})'
    stops=f'{mix(16)},{mix(30)} 52%,{mix(48)}' if intensity=='visible' else f'{mix(5)},{surface} 50%,{mix(12)}'
    return f'{_PAGE}{{--ax-grad-tint:light-dark({light},{dark});background:linear-gradient({angle},{stops})!important}}'


def clear(document):
    """Remove only the managed Astryx gradient; leave the authored theme intact."""
    return _STYLE.sub('',document)


def decorate(document,gradient,intensity='soft',layout=None,model=DARK_MODEL,*,editor=False):
    _,accent,angle,soft,visible=PALETTES[gradient]
    stops=visible if intensity=='visible' else soft
    if model==DARK_MODEL:
        rule=(f'{_PAGE}{{--ax-ink:#f4f7ff;--ax-muted:#dce9f7;--ax-surface:#222d3c;--ax-border:#63798d;'
              f'--ax-accent:{accent};--ax-appearance-bg:#131923;'
              f'color:var(--ax-ink)!important;background:linear-gradient({angle},{stops})!important}}')
        css=rule+_DARK_CARDS+_solid_sections(layout)
        if editor:
            css+=_EDITOR_CONTRAST+_saved_journey(angle,stops)
    else:
        # An already confirmed draft keeps the look it was approved with.
        css=_legacy_css(gradient,angle,intensity)
    snippet=f'<style id="{STYLE_ID}">'+css+'</style>'
    document=clear(document)
    return document.replace('</head>',snippet+'</head>',1) if '</head>' in document else snippet+document


# Existing courses may have didactic highlight styles and authored card art.
# Retint their surfaces, not their markup; the Editor does not change layout.
_EDITOR_CONTRAST=f'''
html:has({_PAGE}){{color-scheme:dark!important}}
{_PAGE} :is(h1,h2,h3,h4){{background:transparent!important;color:var(--ax-ink)!important;border-color:var(--ax-border)!important}}
{_PAGE} .ax-copy :is(p,li) :is(strong,b){{color:#ffedb8!important;background:#4b3b22!important}}
{_PAGE} .ax-copy :is(p,li) :is(strong,b) :is(span,em){{color:inherit!important;background:transparent!important}}
'''


def _saved_journey(angle,stops):
    # The saved illustrated journey uses its own palette, distinct from the
    # automatic journey in the Agent. Its original SVGs and captions stay put.
    return f'''
html:has(#emp-journey-slide) #emp-journey-slide[data-astryx-lesson]{{
 --ej-paper:var(--ax-appearance-bg);--ej-face:var(--ax-surface);--ej-ink:var(--ax-ink);
 --ej-body:var(--ax-muted);--ej-blue:var(--ax-accent);--ej-line:var(--ax-border);
 background:linear-gradient({angle},{stops})!important
}}
#emp-journey-slide .ax-copy>.ej-route>.ej-stage{{box-sizing:border-box;background:var(--ax-surface)!important;
 border:1px solid var(--ax-border)!important;border-radius:clamp(12px,1.55vw,30px);padding:clamp(12px,1.45vw,28px)!important}}
#emp-journey-slide .ej-stage .ej-art{{background:none!important;border:0!important;padding:0}}
#emp-journey-slide .ej-caption h3{{border:0!important}}
@media(min-width:601px){{#emp-journey-slide{{--ej-art-height:clamp(100px,22vh,220px)}}}}
'''
