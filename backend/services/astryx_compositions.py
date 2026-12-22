"""CSS-only compositions for an existing editable Astryx lesson."""
from html.parser import HTMLParser
from urllib.parse import quote
import re
import unicodedata


COMPOSITIONS = {
    'astryx-editorial': ('Capa editorial', 'Título em destaque e painel de leitura; preserva a imagem, se houver.'),
    'astryx-diagram': ('Explicação com diagrama', 'Organiza uma lista numerada de três passos em sequência visual.'),
    'astryx-comparison': ('Comparação em cartões', 'Coloca dois itens de uma lista ou duas citações lado a lado.'),
    'astryx-journey': ('Trilha visual', 'Apresenta etapas ou módulos existentes em sequência, com elementos vetoriais.'),
    'astryx-example': ('Explicação com exemplo', 'Separa a explicação de um exemplo já identificado no texto.'),
}


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(value).casefold()) if not unicodedata.combining(c))


class LessonBlocks(HTMLParser):
    """Recognize direct author blocks without reordering or rewriting HTML."""
    void = frozenset('area base br col embed hr img input link meta param source track wbr'.split())

    def __init__(self, raw):
        super().__init__()
        self.stack = []
        self.copies = []
        self.feed(raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        parent = self.stack[-1] if self.stack else None
        lesson = (parent is not None and parent[1]) or (tag == 'main' and 'data-astryx-lesson' in attrs)
        classes = (attrs.get('class') or '').split()
        node = [tag, lesson, None, [], False, '']
        if lesson and 'ax-copy' in classes:
            node[2] = 'copy'
            self.copies.append(node)
        if parent and parent[2] in ('copy', 'block', 'item'):
            parent[3].append(node)
            node[2] = 'block' if parent[2] == 'copy' else 'item'
        if tag not in self.void:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        if data.strip() and self.stack and self.stack[-1][0] not in ('script', 'style', 'template', 'noscript'):
            for node in reversed(self.stack):
                if not node[1]:
                    break
                node[4] = True
                if node[0] in ('h2','h3','h4') and len(node[5])<120:
                    node[5] = (node[5]+data)[:120]

    def lists(self, tags):
        return [len(n[3]) for copy in self.copies for n in copy[3]
                if n[0] in tags and n[3] and all(item[0]=='li' and item[4] for item in n[3])]

    def matches(self, layout):
        if layout=='astryx-journey':
            return any(2<=size<=24 for size in self.lists(('ol','ul')))
        if layout=='astryx-example':
            for copy in self.copies:
                b=copy[3]
                if (len(b)==3 and b[0][0]==b[2][0]=='p' and b[1][0] in ('h2','h3','h4')
                    and all(n[4] for n in b)
                    and re.match(r'^(?:(?:um |por )?exemplo\b|na pratica\b|caso pratico\b|example\b)',normalized(b[1][5]).strip())):
                    return True
            return False
        for copy in self.copies:
            blocks = copy[3]
            if layout == 'astryx-comparison' and [n[0] for n in blocks] == ['blockquote', 'blockquote'] and all(n[4] for n in blocks):
                return True
            count = 3 if layout == 'astryx-diagram' else 2
            tags = ('ol',) if count == 3 else ('ul', 'ol')
            if any(n[0] in tags and [child[0] for child in n[3]] == ['li'] * count
                   and all(child[4] for child in n[3]) for n in blocks):
                return True
        return False


def compatibility(raw, layout):
    if 'data-astryx-lesson=' not in raw:
        return False, 'Disponível somente em lições Astryx editáveis.'
    if layout == 'astryx-editorial':
        return True, 'Título, conteúdo e imagens existentes preservados.'
    if LessonBlocks(raw).matches(layout):
        return True, 'Estrutura existente reaproveitada sem reescrever o texto.'
    if layout=='astryx-journey':
        return False,'Precisa de uma lista com 2 a 24 módulos ou etapas preenchidas.'
    if layout=='astryx-example':
        return False,'Precisa de uma explicação seguida de um subtítulo de exemplo e seu parágrafo.'
    return False, ('Precisa de uma lista numerada com exatamente três passos preenchidos.'
                   if layout == 'astryx-diagram' else
                   'Precisa de uma lista com exatamente dois itens ou de duas citações no mesmo bloco.')


_BASE = '''
.ax-viewport{--ax-layout-gap:clamp(12px,2.1vw,28px);--ax-layout-radius:.75rem}
.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1fr) minmax(0,.32fr)!important;grid-template-rows:minmax(0,1fr)!important;gap:var(--ax-layout-gap)!important}
.ax-viewport-text>h1,.ax-viewport-text>h2{max-width:none}
.ax-viewport .ax-reading{scrollbar-gutter:auto;overflow-wrap:anywhere}
@media(max-width:940px){.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1fr)!important;grid-template-rows:minmax(0,1fr) minmax(0,.35fr)!important}}
'''

_EDITORIAL = '''
.ax-viewport>.ax-kicker{border:0;border-bottom:1px solid var(--ax-border);border-radius:0;background:none!important;padding:0 0 10px;letter-spacing:.13em}
.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1.12fr) minmax(0,.88fr)!important}
.ax-viewport .ax-viewport-text>:is(h1,h2){
  font-family:Georgia,"Times New Roman",serif!important;font-weight:600!important;
  font-size:clamp(28px,5vw,82px)!important;line-height:1.08!important;
  letter-spacing:-.035em;text-wrap:balance;padding:0;background:none!important;border:0;
}
.ax-viewport .ax-viewport-text>.ax-rule{height:3px;width:64px}
.ax-viewport .ax-reading{
  border:1px solid var(--ax-border);border-radius:var(--ax-layout-radius);
  background:color-mix(in srgb,var(--ax-accent) 9%,var(--ax-surface));padding:clamp(12px,2vw,26px);
  flex:0 1 auto
}
.ax-viewport .ax-viewport-text{justify-content:center}
@media(min-width:701px){
  .ax-viewport>.ax-viewport-text:has(>.ax-reading){
    display:grid!important;grid-template-columns:minmax(0,1.12fr) minmax(0,.88fr);
    grid-template-rows:minmax(0,1fr) auto minmax(0,1fr);column-gap:var(--ax-layout-gap);
    align-content:center;align-items:center;max-height:100%
  }
  .ax-viewport>.ax-viewport-text>h1,.ax-viewport>.ax-viewport-text>h2{grid-area:1/1;align-self:end;max-height:100%}
  .ax-viewport>.ax-viewport-text>.ax-rule{grid-area:2/1}
  .ax-viewport>.ax-viewport-text>.ax-reading{grid-area:1/2/4/3;max-height:100%}
}
@media(max-width:940px){.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1fr)!important}}
@media(max-width:700px){.ax-viewport .ax-viewport-text>:is(h1,h2){font-size:clamp(24px,7vw,42px)!important}}
'''

_DIAGRAM = '.ax-viewport .ax-reading>.ax-copy>ol:has(>li:nth-child(3):last-child):not(:has(>:not(li)))'
_PAIR = '.ax-viewport .ax-reading>.ax-copy>:is(ol,ul):has(>li:nth-child(2):last-child):not(:has(>:not(li)))'
_QUOTES = '.ax-viewport .ax-reading>.ax-copy:has(>blockquote:first-child+blockquote:last-child)'
_JOURNEY = '.ax-viewport .ax-reading>.ax-copy>:is(ol,ul):has(>li:nth-child(2)):not(:has(>:not(li),>li:nth-child(25)))'
_EXAMPLE = '.ax-viewport .ax-reading>.ax-copy:has(>p:first-child+:is(h2,h3,h4)+p:last-child)'


def _line_mask(details):
    # Static geometric furniture, not a generated image or an external asset.
    svg=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 94" fill="none" stroke="black" '
         'stroke-width="2" stroke-linejoin="round" stroke-linecap="round">'
         '<path d="M45 12l88 16-29 51-88-16z m88 16 3 6-29 51-88-16-3-6"/>'
         f'<path d="{details}"/></svg>')
    return 'url("data:image/svg+xml,'+quote(svg,safe='')+'")'


def _journey_styles():
    item=_JOURNEY+'>li'
    figures=[
        'M51 23l63 12-5 9-63-12z M44 42l42 8m-47 1 37 7m21-8a10 7 20 1 0 19 4 10 7 20 1 0-19-4z m17 8 13 10',
        'M51 25l51 10-9 13-13-2-7 5 2-6-33-7z M70 53l48 9-7 12-6-1-3 5-5-7-34-6z',
        'M51 24l64 12-5 9-64-12z M41 44l3 4 8-4m-17 12 3 4 8-4 M58 48l36 7m-42 5 34 6',
    ]
    art=''.join(f'{item}:nth-child(3n+{i+1}){{--ax-stage-icon:{_line_mask(path)};}}'
                for i,path in enumerate(figures))
    return _BASE+f'''
.ax-viewport>.ax-viewport-text{{max-width:none!important;width:100%;margin-inline:0}}
{_JOURNEY}{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:clamp(20px,3vw,50px);
padding:0;margin:clamp(14px,4vh,36px) 0 0;white-space:normal}}
{_JOURNEY}:has(>li:nth-child(2):last-child){{grid-template-columns:repeat(2,minmax(0,1fr))}}
{item}{{min-width:0;position:relative;list-style:decimal inside;margin:0!important;
font-size:clamp(17px,1.75vw,32px)!important;line-height:1.38!important;overflow-wrap:anywhere}}
{item}::marker{{color:var(--ax-accent);font-weight:750}}
{item}::before{{content:"";display:block;height:clamp(70px,25vh,230px);margin:0 0 .55em;
border:1px solid var(--ax-border);border-radius:var(--ax-layout-radius);
background:color-mix(in srgb,var(--ax-accent) 8%,var(--ax-surface));}}
{item}::after{{content:"";position:absolute;top:0;left:0;width:100%;height:clamp(70px,25vh,230px);
mask:var(--ax-stage-icon) center / min(76%,29vh) auto no-repeat;background:var(--ax-accent);pointer-events:none}}
@media(min-width:601px){{
{_JOURNEY}:has(>li:is(:nth-child(2),:nth-child(3)):last-child){{background:
linear-gradient(var(--ax-border),var(--ax-border)) center calc(clamp(70px,25vh,230px)/2) / 95% 2px no-repeat}}
}}
@media(max-width:600px){{
{_JOURNEY},{_JOURNEY}:has(>li:nth-child(2):last-child){{grid-template-columns:minmax(0,1fr);gap:16px}}
{item}{{position:relative;--ax-mini:85px;min-height:68px;padding-left:calc(var(--ax-mini) + 12px)!important}}
{item}::before,{item}::after{{position:absolute;left:0;top:0;width:var(--ax-mini);height:64px}}
{item}::after{{mask-size:86% auto}}
}}
'''+art


def _example_styles():
    return _BASE+f'''
{_EXAMPLE}{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);grid-template-rows:auto 1fr;
column-gap:var(--ax-layout-gap);white-space:normal;align-items:start}}
{_EXAMPLE}>p:first-child{{grid-area:1/1/3/2;margin:0}}
{_EXAMPLE}>:is(h2,h3,h4){{grid-area:1/2;margin:0;padding:.75em 1em;
background:var(--ax-surface);border:1px solid var(--ax-border);border-bottom:0;border-radius:.75rem .75rem 0 0}}
{_EXAMPLE}>p:last-child{{grid-area:2/2;margin:0;padding:0 1em 1em;
background:var(--ax-surface);border:1px solid var(--ax-border);border-top:0;border-radius:0 0 .75rem .75rem}}
@media(max-width:660px){{
{_EXAMPLE}{{grid-template-columns:minmax(0,1fr);grid-template-rows:auto auto auto}}
{_EXAMPLE}>p:first-child{{grid-area:1/1;margin-bottom:1em}}
{_EXAMPLE}>:is(h2,h3,h4){{grid-area:2/1}}
{_EXAMPLE}>p:last-child{{grid-area:3/1}}
}}
'''


def _grid(selector, item, columns, min_width):
    return f'''
{selector}{{display:grid;grid-template-columns:repeat({columns},minmax(0,1fr));gap:var(--ax-layout-gap);
padding:0;margin:1em 0;white-space:normal}}
{item}{{min-width:0;max-width:100%;margin:0!important;padding:clamp(12px,2vw,24px)!important;
border:1px solid var(--ax-border);border-radius:var(--ax-layout-radius);
background:var(--ax-surface)!important;overflow-wrap:anywhere}}
@media(max-width:{min_width}px){{{selector}{{grid-template-columns:minmax(0,1fr)}}}}
'''


def styles(layout):
    if layout == 'astryx-editorial':
        return _BASE + _EDITORIAL
    if layout == 'astryx-journey':
        return _journey_styles()
    if layout == 'astryx-example':
        return _example_styles()
    if layout == 'astryx-diagram':
        item = _DIAGRAM+'>li'
        return _BASE + _grid(_DIAGRAM, item, 3, 640) + f'''
{item}{{list-style-position:inside;position:relative;border-top:3px solid var(--ax-accent)}}
{item}::marker{{color:var(--ax-accent);font-weight:750}}
{item}::before{{content:"";display:block;width:24px;height:13px;margin:6px 0 15px 3px;
background:color-mix(in srgb,var(--ax-accent) 13%,var(--ax-surface));border:1px solid var(--ax-accent);
box-shadow:3px 3px 0 var(--ax-surface),4px 4px 0 var(--ax-accent);transform:skewY(-18deg)}}
@media(min-width:641px){{
  {item}:not(:last-child)::after{{content:"";position:absolute;left:calc(100% + var(--ax-layout-gap)/4);
  top:50%;width:calc(var(--ax-layout-gap)/3);aspect-ratio:1;border-top:2px solid var(--ax-accent);
  border-right:2px solid var(--ax-accent);transform:translateY(-50%) rotate(45deg)}}
}}
'''
    return (_BASE + _grid(_PAIR, _PAIR+'>li', 2, 550) +
            _grid(_QUOTES, _QUOTES+'>blockquote', 2, 550) + f'''
{_PAIR}>li{{list-style-position:inside}}
{_PAIR}>li:nth-child(2),{_QUOTES}>blockquote:nth-child(2){{
background:color-mix(in srgb,var(--ax-accent) 12%,var(--ax-surface))!important;
border-top:3px solid var(--ax-accent)
}}
''')
