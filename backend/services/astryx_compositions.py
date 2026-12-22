"""CSS-only compositions for an existing editable Astryx lesson."""
from html.parser import HTMLParser


COMPOSITIONS = {
    'astryx-editorial': ('Capa editorial', 'Título em destaque e painel de leitura; preserva a imagem, se houver.'),
    'astryx-diagram': ('Explicação com diagrama', 'Organiza uma lista numerada de três passos em sequência visual.'),
    'astryx-comparison': ('Comparação em cartões', 'Coloca dois itens de uma lista ou duas citações lado a lado.'),
}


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
        node = [tag, lesson, None, [], False]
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

    def matches(self, layout):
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
