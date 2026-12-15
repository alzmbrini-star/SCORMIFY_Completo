"""Approved flashcard presentation. Pure rendering; no migration or providers."""
import json

PALETTE = [('#1d4ed8', '#dbeafe'), ('#0f766e', '#ccfbf1'),
           ('#6d28d9', '#ede9fe'), ('#9a3412', '#ffedd5'),
           ('#be185d', '#fce7f3'), ('#0369a1', '#e0f2fe')]

STYLE = '''
*{box-sizing:border-box}html,body{margin:0;min-height:100%;background:#edf1f7;color:#101a30;font-family:system-ui,Arial,sans-serif}
main.resource-cards{height:100dvh;min-height:540px;padding:28px 32px;border:1px solid #f3bddb;border-radius:22px;background:radial-gradient(at 100% 0%,#f3dae8,transparent 45%),#fff;position:relative;overflow:auto;display:flex;flex-direction:column;gap:18px}
.resource-cards:before{content:"";height:5px;position:absolute;inset:0 0 auto;background:linear-gradient(90deg,#db2777,#8b5cf6)}
header{display:flex;align-items:center;justify-content:space-between;gap:20px;flex-shrink:0}.eyebrow{font-size:14px;font-weight:750;color:#be185d}h1{font-size:clamp(28px,2.4vw,42px);line-height:1.2;margin:6px 0;letter-spacing:-.03em}#intro{font-size:18px;color:#41516b;margin:5px 0;line-height:1.4}
.cards{display:grid;grid-template-columns:repeat(var(--columns,3),minmax(0,1fr));grid-auto-rows:minmax(210px,1fr);gap:20px;flex:1;min-height:0;overflow:auto;padding:5px}
.resource-card{--accent:#1d4ed8;--tint:#dbeafe;min-width:0;min-height:210px;border:1px solid var(--accent);border-top:5px solid var(--accent);background:linear-gradient(135deg,var(--tint),#f8fafc);border-radius:17px;box-shadow:0 7px 16px #18223916;padding:19px;display:flex;flex-direction:column;gap:14px;color:#101a30;transition:background .18s,color .18s,box-shadow .18s}
.resource-card.revealed{background:var(--accent);color:white;box-shadow:0 10px 24px #1822392b}
.resource-card .flip{border:0;padding:0;background:transparent;color:inherit;font:inherit;width:100%;display:flex;flex-direction:column;gap:15px;min-height:0;flex:1;overflow:auto;cursor:pointer}
.meta{display:flex;width:100%;justify-content:space-between;font-size:12px;letter-spacing:.04em;font-weight:800;color:var(--accent)}.revealed .meta{color:white}
.resource-cards .resource-card .copy{align-items:center;justify-content:center;flex:1;width:100%;font-size:clamp(20px,1.5vw,28px)!important;font-weight:800;line-height:1.4;text-align:center;overflow-wrap:anywhere;white-space:pre-wrap}
.front{display:flex}.back{display:none}.revealed .back{display:flex}.revealed .front{display:none}.hint{align-self:flex-end;font-size:11px;font-weight:500;line-height:1.4;opacity:.9}
.controls{display:flex;gap:8px;flex-wrap:wrap;flex-shrink:0}.controls button,header button,footer button{border:1px solid #8290a5;border-radius:8px;background:#ffffffed;color:#172744;padding:7px 11px;font:600 13px system-ui;cursor:pointer}
.controls button[aria-pressed=true]{outline:3px solid #172744;outline-offset:1px}.revealed .controls button[aria-pressed=true]{outline-color:white}.flip:focus-visible{outline:3px solid #172744;outline-offset:-3px;border-radius:8px}.revealed .flip:focus-visible{outline-color:white}button:focus-visible{outline:3px solid #172744;outline-offset:3px}button:disabled{opacity:.45;cursor:default}
footer{display:flex;gap:12px;flex-wrap:wrap;align-items:center;justify-content:space-between;font-size:14px;color:#41516b;flex-shrink:0}footer p{margin:0}
@media(max-width:700px){main.resource-cards{height:auto;min-height:100dvh;padding:22px 18px}header{align-items:flex-start;flex-direction:column}.cards{flex:none;grid-auto-rows:auto}.resource-card{min-height:330px}.resource-card .flip{min-height:235px}.resource-cards .resource-card .copy{font-size:22px!important}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
'''

SCRIPT = '''
(()=>{
const data=JSON.parse(document.getElementById('resource-layout-data').textContent),items=data.items,palette=__PALETTE__;
const faces=new Set(),seen=new Set(),known=new Set(),missed=new Set();let reviewOnly=false,page=0;
const $=id=>document.getElementById(id);
function element(tag,text,cls){const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e}
$('title').textContent=data.title;$('intro').textContent=data.intro||'Selecione um cartão para revelar a explicação.';
function render(){
 const focusKey=document.activeElement?.dataset.focusKey;
 const list=items.map((_,i)=>i).filter(i=>!reviewOnly||missed.has(i));
 const columns=innerWidth>=1100?3:innerWidth>=700?2:1,rows=innerHeight>=650&&columns>1?2:1,capacity=columns*rows,total=Math.max(1,Math.ceil(list.length/capacity));
 page=Math.min(page,total-1);$('cards').style.setProperty('--columns',Math.min(columns,Math.max(1,list.length)));$('cards').replaceChildren();
 list.slice(page*capacity,(page+1)*capacity).forEach(i=>{
  const item=items[i],a=element('article','','resource-card'+(faces.has(i)?' revealed':''));a.style.setProperty('--accent',palette[i%palette.length][0]);a.style.setProperty('--tint',palette[i%palette.length][1]);
  const flip=element('button','','flip');flip.type='button';flip.dataset.focusKey='flip-'+i;flip.setAttribute('aria-expanded',String(faces.has(i)));flip.setAttribute('aria-label',(faces.has(i)?'Resposta: '+item.back:'Conceito: '+item.front));
  const meta=element('span','','meta');meta.append(element('span',faces.has(i)?'RESPOSTA · VERSO':'CONCEITO · FRENTE'),element('span','#'+String(i+1).padStart(2,'0')));
  flip.append(meta,element('span',item.front,'copy front'),element('span',item.back,'copy back'),element('span',faces.has(i)?'Clique, Enter ou Espaço para ver o conceito':'Clique, Enter ou Espaço para revelar a resposta','hint'));
  flip.onclick=()=>{if(faces.has(i))faces.delete(i);else{faces.add(i);seen.add(i)}render()};a.append(flip);
  const controls=element('div','','controls');
  for(const [label,ok] of [['Sei',true],['Preciso revisar',false]]){const b=element('button',label);b.type='button';b.dataset.focusKey=(ok?'known-':'missed-')+i;b.setAttribute('aria-pressed',String((ok?known:missed).has(i)));b.onclick=()=>{(ok?known:missed).add(i);(ok?missed:known).delete(i);if(reviewOnly&&!missed.size)reviewOnly=false;render()};controls.append(b)}
  a.append(controls);$('cards').append(a);
 });
 $('progress').textContent='Página '+(page+1)+' de '+total+' · '+seen.size+'/'+items.length+' respostas reveladas · '+known.size+' dominados · '+missed.size+' para revisar';
 $('review').disabled=!missed.size;$('show-all').disabled=!reviewOnly;$('prev').disabled=page===0;$('next').disabled=page>=total-1;$('turn-all').textContent=faces.size===items.length?'Voltar todos à frente':'Revelar todos';
 if(focusKey){const target=Array.from(document.querySelectorAll('[data-focus-key]')).find(e=>e.dataset.focusKey===focusKey);if(target)target.focus();else $('prev').focus()}
}
$('turn-all').onclick=()=>{if(faces.size===items.length)faces.clear();else items.forEach((_,i)=>{faces.add(i);seen.add(i)});render()};
$('review').onclick=()=>{reviewOnly=true;page=0;render()};$('show-all').onclick=()=>{reviewOnly=false;page=0;render()};
$('reset').onclick=()=>{faces.clear();seen.clear();known.clear();missed.clear();reviewOnly=false;page=0;render()};
$('prev').onclick=()=>{page=Math.max(0,page-1);render()};$('next').onclick=()=>{page++;render()};
addEventListener('resize',()=>{page=0;render()});render();
})();
'''


def render_flashcards(data):
    """Caller validates data. Escape JSON, never interpolate authored HTML."""
    serialized = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    script = SCRIPT.replace('__PALETTE__', json.dumps(PALETTE))
    return ('<!doctype html><html lang="pt-BR" data-resource-layout="study-resources-v1" data-flashcard-visual="2">'
            '<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<style id="flashcard-visual-v2">'+STYLE+'</style></head><body><main class="resource-cards">'
            '<header><div><div class="eyebrow">FLASHCARDS DE MEMORIZAÇÃO</div><h1 id="title"></h1><p id="intro"></p></div>'
            '<button id="turn-all" type="button">Revelar todos</button></header>'
            '<section id="cards" class="cards" aria-label="Flashcards de revisão"></section>'
            '<footer><button id="prev" type="button">← Anterior</button><p id="progress" role="status" aria-live="polite"></p>'
            '<div class="controls"><button id="review" type="button">Revisar marcados</button>'
            '<button id="show-all" type="button">Ver todos</button><button id="reset" type="button">Reiniciar revisão</button></div>'
            '<button id="next" type="button">Próximo →</button></footer></main>'
            '<script id="resource-layout-data" type="application/json">'+serialized+'</script><script>'+script+'</script></body></html>')
