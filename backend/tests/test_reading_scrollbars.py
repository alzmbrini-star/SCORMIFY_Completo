import re
from pathlib import Path
from services.reading_scrollbars import SCROLLBAR_ID, SCROLLBAR_RULES, scrollbar_style
from services.astryx_viewport import upgrade_astryx_viewport,reading_margin_style
from services.slidekiln import runtime_document

def test_existing_astryx_runtime_gets_scrollbars_without_rebuilding_content():
    raw='<html><head></head><body><main data-astryx-lesson="1">Texto<img src="original.png"></main><script id="astryx-viewport-v2">original()</script></body></html>'
    fixed=upgrade_astryx_viewport(raw)
    assert fixed.replace(scrollbar_style('.ax-agent *'),'').replace(reading_margin_style(),'')==raw
    assert upgrade_astryx_viewport(fixed)==fixed

def test_slidekiln_scoped_document_upgrade_is_idempotent_and_preserves_authored_media():
    raw='<html><head></head><body><div id="viewport"><p>Texto original</p><audio src="data:audio/mp4;base64,YQ==" controls></audio><a href="https://example.com">Link</a></div><script>animate()</script></body></html>'
    fixed=runtime_document(raw)
    assert fixed.count('id="'+SCROLLBAR_ID+'"')==1
    assert 'scrollbar-width:thin' in fixed and '::-webkit-scrollbar{width:6px;height:6px}' in fixed
    assert 'forced-colors:active' in fixed
    assert '<p>Texto original</p>' in fixed and '<script>animate()</script>' in fixed
    assert 'data:audio/mp4;base64,YQ==' in fixed and 'href="https://example.com"' in fixed
    assert runtime_document(fixed)==fixed

def test_frontend_and_export_scrollbar_rules_match():
    source=(Path(__file__).resolve().parents[2]/'frontend/src/utils/readingScrollbars.js').read_text(encoding='utf-8')
    rules=re.search(r'`([\s\S]+?)`',source).group(1)
    assert rules==SCROLLBAR_RULES
    assert 'overflow:' not in rules and 'display:none' not in rules.split('::-webkit-scrollbar-button')[0]
