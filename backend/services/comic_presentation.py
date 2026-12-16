"""Local presentation upgrade only; never generates or rewrites lesson data."""

STYLE = r'''<style id="comic-presentation-v2">
body{background:#fffdf5;color:#18353b;padding:26px;font:clamp(18px,1.32vw,26px)/1.4 Arial,sans-serif}
header{margin-bottom:18px}header small{font-size:13px;text-transform:uppercase;letter-spacing:2px;color:#4c6866}h1{font:700 clamp(30px,2.5vw,45px)/1.1 Georgia,serif;margin:8px 0 20px}
.panels{display:grid;grid-template-columns:1.06fr 1fr;grid-template-rows:clamp(280px,23vw,420px) clamp(310px,25vw,460px);gap:12px}
.panels article{position:relative;isolation:isolate;border:3px solid #243b3d;border-radius:0;padding:0;background:#dfe6de;overflow:hidden;min-width:0}
.panels article:first-child{grid-column:1/-1}.panels article>h2{position:absolute;left:10px;top:10px;z-index:3;background:#224b4c;color:white;padding:3px 8px;font-size:13px;margin:0}
.panels .art{position:absolute;inset:0;height:auto;border-radius:0;background:#dfe6de}.panels .art img{width:100%;height:100%;object-fit:contain}
.panels article:first-child .art img{object-fit:cover;object-position:center 22%}
.panels article>p:not(.bubble){position:absolute;top:10px;left:100px;right:12px;width:max-content;max-width:80%;z-index:3;background:#fff6d8;border:1px solid #405449;margin:0;padding:6px 10px;font-size:clamp(12px,.9vw,17px);line-height:1.25}
.panels article:first-child>p:not(.bubble){top:auto;left:3%;bottom:12px;max-width:48%}
.comic-dialogues{position:absolute;left:12px;right:12px;bottom:14px;z-index:2;display:flex;gap:15px;align-items:flex-end}
.comic-dialogues .bubble{flex:1;min-width:0;border:2px solid #243b3d;border-radius:48% 44% 45% 43%/43% 46% 41% 48%;background:#fffef8;padding:13px 20px;margin:0;text-align:center;font-size:clamp(16px,1.28vw,24px);line-height:1.2;position:relative;box-shadow:2px 3px 0 #18353b22}
.bubble strong{display:block;font-size:11px;text-transform:uppercase;letter-spacing:1px;color:#456b69;margin-bottom:5px}.bubble span{display:block}
.comic-dialogues .speech:before{content:"";position:absolute;top:-16px;left:60%;width:24px;height:23px;background:#fffef8;clip-path:polygon(0 100%,100% 100%,40% 0);border-left:2px solid #243b3d}
.comic-dialogues .thought{border-style:dashed;border-radius:35px}.comic-dialogues .thought:before,.comic-dialogues .thought:after{content:"";position:absolute;top:-15px;left:65%;width:12px;height:12px;border:2px solid #243b3d;border-radius:50%;background:#fffef8}.comic-dialogues .thought:after{top:-26px;left:70%;width:6px;height:6px}
.panels article:first-child .comic-dialogues{left:3%;right:auto;top:6%;bottom:auto;width:34%;flex-direction:column;align-items:stretch;gap:28px}.panels article:first-child .bubble{flex:none}
.panels article:first-child .speech:before{top:auto;bottom:14px;left:96%;transform:rotate(90deg);width:33px;height:22px}.panels article:first-child .thought:before{left:100%;top:55%}.panels article:first-child .thought:after{left:calc(100% + 16px);top:68%}
.panels[data-panel-count="2"]{grid-template-columns:1.1fr 1fr;grid-template-rows:clamp(400px,36vw,660px)}.panels[data-panel-count="2"] article:first-child{grid-column:auto}.panels[data-panel-count="2"] article:first-child .art img{object-fit:contain}.panels[data-panel-count="2"] article:first-child .comic-dialogues{top:auto;bottom:14px;left:12px;right:12px;width:auto;gap:15px;flex-direction:row}.panels[data-panel-count="2"] article:first-child>p:not(.bubble){top:10px;bottom:auto;left:100px;max-width:75%}
.panels article[data-existing-balloon="cloud"] .comic-dialogues{left:11%;top:0;width:29%;bottom:auto;gap:0}.panels article[data-existing-balloon="cloud"] .bubble{border:0!important;border-radius:0;box-shadow:none;background:#fffaf6;min-height:120px;padding:18px 14px;font-size:clamp(17px,1.3vw,24px)}.panels article[data-existing-balloon="cloud"] .bubble:before,.panels article[data-existing-balloon="cloud"] .bubble:after{display:none}
.panels article[data-existing-balloon="illustration"] .bubble{border:0;border-radius:7px;box-shadow:none;background:#fffef8ed}.panels article[data-existing-balloon="illustration"] .bubble:before,.panels article[data-existing-balloon="illustration"] .bubble:after{display:none}
.lesson{font-size:clamp(17px,1.2vw,23px);margin:18px 0;background:#e2f0e8;border-color:#18716b}.comic-practice{margin:20px 0;border:2px solid #bed0c1;border-radius:9px;background:#eff5ed;padding:18px}.comic-practice>summary{font-weight:bold;cursor:pointer;color:#174e4d;min-height:32px}.comic-practice[open]>summary{margin-bottom:18px}.comic-practice fieldset{background:#fffdf5;border-color:#829f93;font-size:clamp(18px,1.3vw,25px)}.comic-practice label{background:#e9f0e8;color:#18353b;padding:13px}.comic-practice button{background:#174e4d}.comic-practice #feedback{background:#e1efe7;color:#18353b}[hidden]{display:none!important}
@media(max-width:700px){body{padding:12px}.panels,.panels[data-panel-count="2"]{display:flex;flex-direction:column}.panels article{height:430px;flex:none}.panels article:first-child .art img{object-fit:contain}.panels article:first-child .comic-dialogues{top:auto;bottom:54px;width:auto;left:12px;right:12px;gap:12px;flex-direction:row}.comic-dialogues .bubble{padding:10px 13px;font-size:16px}.panels article>p:not(.bubble){left:12px;top:10px;max-width:95%}.panels article:first-child>p:not(.bubble){bottom:10px;max-width:93%}.panels article[data-existing-balloon="cloud"] .comic-dialogues{top:0;bottom:auto;left:11%;width:29%;right:auto}.panels article[data-existing-balloon="cloud"] .bubble{font-size:13px;padding:7px 4px;min-height:100px}}
</style>'''

SCRIPT = r'''<script id="comic-presentation-script-v2">(function(){'use strict';
var panels=document.querySelector('.panels');if(!panels)return;
panels.setAttribute('data-panel-count',panels.children.length);
Array.from(panels.children).forEach(function(article){var lines=Array.from(article.children).filter(function(n){return n.classList.contains('bubble');});if(!lines.length)return;var group=document.createElement('div');group.className='comic-dialogues';lines[0].before(group);lines.forEach(function(n){group.appendChild(n);});});
var field=document.querySelector('fieldset');if(field&&!field.closest('.comic-practice')){var details=document.createElement('details');details.className='comic-practice';var summary=document.createElement('summary');summary.textContent='Já li a história · Conferir entendimento';field.before(details);details.appendChild(summary);details.appendChild(field);}
})();</script>'''


def upgrade_html(source):
    """Idempotent display-only upgrade of our known HQ document, not arbitrary HTML."""
    if not isinstance(source, str) or 'data-comic-course="v1"' not in source:
        if isinstance(source, str) and 'data-comic-course="v2"' in source:
            return source
        raise ValueError('Somente HTML HQ original validado pode receber este visual.')
    required = ['class="panels"', 'id="check"', 'id="reset"', 'id="feedback"', '</head>', '</body>']
    if not all(marker in source for marker in required):
        raise ValueError('HTML HQ incompleto; nada foi substituído.')
    return source.replace('data-comic-course="v1"', 'data-comic-course="v2"', 1).replace('</head>', STYLE+'</head>', 1).replace('</body>', SCRIPT+'</body>', 1)
