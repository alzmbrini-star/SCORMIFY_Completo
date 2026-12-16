"""Local HQ presentation; no model calls, face analysis or existing-course migration."""

STYLE = r'''<style id="comic-presentation-v3">
*{box-sizing:border-box}body{background:#fffdf5;color:#18353b;padding:26px;font:clamp(18px,1.32vw,26px)/1.4 Arial,sans-serif}
header{margin-bottom:18px}header small{font-size:13px;text-transform:uppercase;letter-spacing:2px;color:#4c6866}h1{font:700 clamp(30px,2.5vw,45px)/1.1 Georgia,serif;margin:8px 0 20px}
.panels{display:grid;grid-template-columns:1.06fr 1fr;grid-template-rows:none;grid-auto-rows:auto;gap:14px;align-items:start}
.panels article{position:relative;isolation:isolate;border:3px solid #243b3d;border-radius:0;padding:0;background:#e6ece2;overflow:visible;min-width:0;max-width:100%;height:auto}
.panels article:first-child{grid-column:1/-1}
.panels[data-panel-count="2"] article:first-child{grid-column:auto}
.comic-panel-caption{display:flex;align-items:baseline;gap:12px;padding:9px 12px;background:#fff6d8;border-bottom:1px solid #536b60;min-width:0}
.comic-panel-caption h2{position:static;flex:none;background:#224b4c;color:#fff;padding:3px 8px;font-size:13px;line-height:1.3;margin:0}
.comic-panel-caption>p{position:static;margin:0;padding:0;border:0;background:none;min-width:0;overflow-wrap:anywhere;font-size:clamp(13px,1vw,18px);line-height:1.35}
.panels .art{position:relative;inset:auto;height:clamp(240px,25vw,430px);border-radius:0;overflow:hidden;background:#dde5db}
.panels article:first-child .art{height:clamp(280px,28vw,470px)}
.panels .art img{display:block;width:100%;height:100%;object-fit:contain;object-position:center}
.panels .art.placeholder{padding:20px;font-size:18px;overflow:auto}
.comic-dialogues{position:relative;inset:auto;width:auto;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));align-items:start;gap:22px;padding:28px 18px 20px;background:#e6ece2;min-width:0}
.comic-dialogues .bubble{position:relative;inset:auto;min-width:0;max-width:100%;width:auto;height:auto;min-height:0;margin:0;border:2px solid #243b3d;border-radius:24px;padding:22px 28px;background:#fffef8;color:#18353b;text-align:center;font-size:clamp(18px,1.28vw,24px);line-height:1.4;overflow:visible;box-shadow:2px 3px 0 #18353b22}
.bubble strong{display:block;font-size:11px;text-transform:uppercase;letter-spacing:1px;color:#456b69;margin-bottom:6px}
.bubble span{display:block;min-width:0;font-weight:700;white-space:normal;overflow-wrap:anywhere;word-break:normal}
.comic-dialogues .speech:before{content:"";position:absolute;top:-16px;left:50%;width:24px;height:23px;background:#fffef8;clip-path:polygon(0 100%,100% 100%,40% 0);border-left:2px solid #243b3d}
.comic-dialogues .thought{border-style:dashed}.comic-dialogues .thought:before,.comic-dialogues .thought:after{content:"";position:absolute;top:-15px;left:50%;width:12px;height:12px;border:2px solid #243b3d;border-radius:50%;background:#fffef8}.comic-dialogues .thought:after{top:-26px;left:55%;width:6px;height:6px}
.lesson{font-size:clamp(17px,1.2vw,23px);margin:18px 0;background:#e2f0e8;border-color:#18716b}
.comic-practice{margin:20px 0;border:2px solid #bed0c1;border-radius:9px;background:#eff5ed;padding:18px}.comic-practice>summary{font-weight:bold;cursor:pointer;color:#174e4d;min-height:32px}.comic-practice[open]>summary{margin-bottom:18px}.comic-practice fieldset{background:#fffdf5;border-color:#829f93;font-size:clamp(18px,1.3vw,25px)}.comic-practice label{background:#e9f0e8;color:#18353b;padding:13px}.comic-practice button{background:#174e4d}.comic-practice #feedback{background:#e1efe7;color:#18353b}[hidden]{display:none!important}
@media(max-width:700px){body{padding:12px}.panels{grid-template-columns:minmax(0,1fr)}.panels article:first-child{grid-column:auto}.panels .art,.panels article:first-child .art{height:auto;min-height:0}.panels .art img{height:auto;max-width:100%;object-fit:contain}.panels .art.placeholder{min-height:180px}.comic-panel-caption{gap:8px}.comic-dialogues{grid-template-columns:minmax(0,1fr);gap:28px;padding:28px 12px 16px}.comic-dialogues .bubble{padding:20px 24px;font-size:18px}}
</style>'''

SCRIPT = r'''<script id="comic-presentation-script-v3">(function(){'use strict';
var panels=document.querySelector('.panels');if(!panels)return;
panels.setAttribute('data-panel-count',panels.children.length);
Array.from(panels.children).forEach(function(article){
var lines=Array.from(article.children).filter(function(n){return n.classList.contains('bubble');});
if(!lines.length)return;
var group=document.createElement('div');group.className='comic-dialogues';
lines[0].before(group);lines.forEach(function(n){group.appendChild(n);});
var heading=Array.from(article.children).find(function(n){return n.tagName==='H2';});
var caption=Array.from(article.children).find(function(n){return n.tagName==='P'&&!n.classList.contains('bubble');});
var strip=document.createElement('div');strip.className='comic-panel-caption';article.prepend(strip);
if(heading)strip.appendChild(heading);if(caption)strip.appendChild(caption);
article.setAttribute('data-dialogue-placement','reserved-band');
});
var field=document.querySelector('fieldset');if(field&&!field.closest('.comic-practice')){var details=document.createElement('details');details.className='comic-practice';var summary=document.createElement('summary');summary.textContent='Já li a história · Conferir entendimento';field.before(details);details.appendChild(summary);details.appendChild(field);}
})();</script>'''


def upgrade_html(source):
    """Only fresh renderer output gets v3; saved v2/v3 HTML is never migrated."""
    if not isinstance(source, str) or 'data-comic-course="v1"' not in source:
        if isinstance(source, str) and any('data-comic-course="'+v+'"' in source for v in ('v2','v3')):
            return source
        raise ValueError('Somente HTML HQ original validado pode receber este visual.')
    required = ['class="panels"', 'id="check"', 'id="reset"', 'id="feedback"', '</head>', '</body>']
    if not all(marker in source for marker in required):
        raise ValueError('HTML HQ incompleto; nada foi substituído.')
    return source.replace('data-comic-course="v1"', 'data-comic-course="v3"', 1).replace('</head>', STYLE+'</head>', 1).replace('</body>', SCRIPT+'</body>', 1)
