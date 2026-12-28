"""Repair the legacy four-node diagram when it contains the broken alert stub."""
import re

from bs4 import BeautifulSoup


_STUB = ("document.querySelectorAll('.node').forEach(function(node){node.onclick = "
         "function(){alert('Detalhes do ' + this.querySelector('text').textContent);}});")
_SCRIPT = re.compile(r'<script>\s*' + re.escape(_STUB) + r'\s*</script>')
_SVG = re.compile(r'<svg\b[^>]*>[\s\S]*?</svg>', re.I)
_MARKER = 'scormify-problem-map-v1'
_INTRO = 'Clique nos nós para explorar detalhes sobre cada aspecto da definição de problemas.'
_DETAILS = {
    'Problema': 'Descreva o que está acontecendo e em que isso difere do esperado, sem antecipar a solução.',
    'Causa': 'Investigue por que o problema pode estar ocorrendo. Confirme as hipóteses com evidências.',
    'Impacto': 'Identifique quem é afetado e quais são as consequências. Use dados para medir o efeito quando possível.',
    'Contexto': 'Observe onde e quando o problema aparece, em quais condições e quando ele não acontece.',
}
_STYLE = """
.scormify-problem-map-v1{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);
 align-items:center;gap:clamp(16px,3vw,48px);padding:clamp(20px,5vw,80px);
 box-sizing:border-box;max-width:1450px;min-height:min(93vh,820px);margin-inline:auto;color:#173a3d}
.scormify-problem-map-v1 svg{display:block;width:100%;height:auto}
.scormify-problem-map-v1 .links,.scormify-problem-map-v1 g[role=button]>text{pointer-events:none}
.scormify-problem-map-v1 g[role=button]{cursor:pointer}
.scormify-problem-map-v1 g[role=button]:focus circle,
.scormify-problem-map-v1 g[role=button][aria-pressed=true] circle{fill:#bae9e4;stroke:#095950;stroke-width:3px}
.scormify-problem-map-v1 aside{background:#fffdf7;border:2px solid #b8d6ce;border-radius:16px;
 padding:clamp(16px,2.5vw,44px);font:clamp(17px,1.7vw,28px)/1.45 Arial,sans-serif;min-height:9em}
.scormify-problem-map-v1 strong{display:block;font-size:1.25em}
.scormify-problem-map-v1 p{margin:.5em 0 0}
@media(max-width:620px){.scormify-problem-map-v1{grid-template-columns:minmax(0,1fr);min-height:0}}
"""
_RUNTIME = """
(()=>{
 const map=document.querySelector('.scormify-problem-map-v1');
 const buttons=[...map.querySelectorAll('g[role=button]')];
 const title=map.querySelector('aside strong'), details=map.querySelector('aside p');
 for(const node of buttons){
  const select=()=>{
   buttons.forEach(button=>button.setAttribute('aria-pressed', String(button===node)));
   title.textContent=node.getAttribute('aria-label');
   details.textContent=node.dataset.detail;
  };
  node.addEventListener('click',select);
  node.addEventListener('keydown',event=>{
   if(event.key==='Enter'||event.key===' '){event.preventDefault();select();}
  });
 }
})();
"""


def upgrade_problem_map(document):
    if _MARKER in document or _INTRO not in document or not (script := _SCRIPT.search(document)):
        return document
    svg_span = _SVG.search(document, 0, script.start())
    if not svg_span:
        return document
    soup = BeautifulSoup(svg_span[0], 'html.parser')
    svg = soup.svg
    nodes = svg.select('g.nodes > circle.node')
    instruction = svg.select_one('text.details')
    if len(nodes) != len(_DETAILS) or not instruction or instruction.get_text(strip=True) != _INTRO:
        return document
    labels = [circle.find_next_sibling() for circle in nodes]
    if any(not label or label.name != 'text' for label in labels):
        return document
    if [label.get_text(strip=True) for label in labels] != list(_DETAILS):
        return document
    if svg.get('width') != '960' or svg.get('height') != '540':
        return document
    for circle, label in zip(nodes, labels, strict=True):
        name = label.get_text(strip=True)
        button = soup.new_tag('g', attrs={'role': 'button', 'tabindex': '0', 'aria-label': name,
                                         'aria-pressed': 'false', 'data-detail': _DETAILS[name]})
        circle.insert_before(button)
        button.append(circle.extract())
        button.append(label.extract())
    instruction.extract()
    svg['viewBox'] = '310 90 340 350'
    svg['role'] = 'group'
    svg['aria-label'] = 'Mapa da definição de problemas'
    replacement = (f'<style>{_STYLE}</style><div class="{_MARKER}">{svg}'
                   f'<aside role="status" aria-atomic="true"><strong>Explore o mapa</strong><p>{_INTRO}</p></aside>'
                   '</div>')
    return (document[:svg_span.start()] + replacement + document[svg_span.end():script.start()]
            + f'<script>{_RUNTIME}</script>' + document[script.end():])
