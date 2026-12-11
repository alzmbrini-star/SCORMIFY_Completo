"""Display-only upgrade for Agent Astryx lessons. Never writes a course."""
import base64
import re
from functools import lru_cache
from pathlib import Path

READING_MARGIN_ID='astryx-reading-end-margin-v1'
READING_MARGIN_CSS='''.ax-reading>.ax-copy:last-child,
.ax-reading>.ax-copy:last-child>:last-child,
.ax-reading>.ax-copy:last-child>:last-child>:last-child{margin-bottom:0!important}'''

def reading_margin_style():
    return '<style id="'+READING_MARGIN_ID+'">'+READING_MARGIN_CSS+'</style>'

@lru_cache(maxsize=1)
def viewport_script():
    source=(Path(__file__).with_name('astryx_assets')/'viewport.js').read_text(encoding='utf-8')
    return source.replace('export const ', 'const ').replace('export function ', 'function ')+'\nastryxViewportRuntime(astryxViewportCss);'

def upgrade_astryx_viewport(document):
    if not isinstance(document,str):return document
    if document.startswith('__B64__:'):
        try:raw=base64.b64decode(document[8:],validate=True).decode('utf-8')
        except (ValueError,UnicodeError):return document
        fixed=upgrade_astryx_viewport(raw)
        return document if fixed==raw else '__B64__:'+base64.b64encode(fixed.encode()).decode()
    from services.astryx_images import prepare_astryx_images
    document=prepare_astryx_images(document)
    if not re.search(r'data-astryx-lesson=["\']',document):return document
    # Upgrade legacy v2 documents too, without replacing their animation runtime.
    if 'id="'+READING_MARGIN_ID+'"' not in document:
        snippet=reading_margin_style()
        document=re.sub(r'</head\s*>',lambda m:snippet+m[0],document,count=1,flags=re.I) if re.search(r'</head\s*>',document,re.I) else snippet+document
    from services.reading_scrollbars import SCROLLBAR_ID, scrollbar_style
    if 'id="'+SCROLLBAR_ID+'"' not in document:
        snippet=scrollbar_style('.ax-agent *')
        document=re.sub(r'</head\s*>',lambda m:snippet+m[0],document,count=1,flags=re.I) if re.search(r'</head\s*>',document,re.I) else snippet+document
    if 'id="astryx-viewport-v2"' in document:return document
    document=re.sub(r'<script id="astryx-viewport-v1">[\s\S]*?</script>', '', document, flags=re.I)
    snippet='<script id="astryx-viewport-v2">'+viewport_script()+'</script>'
    return re.sub(r'</body\s*>',lambda m:snippet+m[0],document,count=1,flags=re.I) if re.search(r'</body\s*>',document,re.I) else document+snippet
