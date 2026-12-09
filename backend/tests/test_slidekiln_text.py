import base64
import re
from services.slidekiln import runtime_document,inline_module_assets,module_html,MEDIA_KEYS
from services.slidekiln_text import TEXT_FLIP_CSS, readable_text_markup
from services.slidekiln_cover import build_cover
from services.slidekiln_typography import SCRIPT as TYPOGRAPHY
from services.reading_scrollbars import scrollbar_style


def sample():
    return '<html><head>'+MEDIA_KEYS+'</head><body><div id="stage" data-w="1280" data-h="720"><section class="slide active"><div id="text" class="shp" style="left:942px;width:173px;transform:scaleX(-1)"><div class="txt-l" style="transform:rotate(4deg)">ALVOS CERTOS</div><svg><path d="M0 0L10 10"/></svg></div><div class="shp" style="transform:rotate(30deg)"><div class="txt-l">Normal</div></div></section></div><script>window.__DECK__={"slides":[{"timeline":[{"target":"text","effect":"fade"}]}]}</script><img src="data:image/png;base64,AAAA"></body></html>'


def test_legacy_keyboard_patched_document_receives_text_fix_once():
    source=sample();fixed=runtime_document(source)
    assert fixed.count('id="sk-readable-text-flips-v2"')==1
    assert fixed.count('id="sk-media-keyboard-v1"')==1
    assert runtime_document(fixed)==fixed
    # Every shape, rotation, text run, media payload and animation remains exact.
    assert fixed.replace(TEXT_FLIP_CSS,'').replace(TYPOGRAPHY,'').replace(scrollbar_style('*'),'').replace(' data-sk-text-flip="x"','')==source
    assert 'scale:-1 1!important' in TEXT_FLIP_CSS
    assert 'scale:1 -1!important' in TEXT_FLIP_CSS
    assert 'scale:-1 -1!important' in TEXT_FLIP_CSS
    assert '.txt-l[data-sk-text-flip=' in TEXT_FLIP_CSS and 'transform:' not in TEXT_FLIP_CSS


def test_offline_export_copy_has_fix_but_asset_is_not_rewritten(tmp_path):
    filename='a'*32+'.sk.html';asset=tmp_path/filename
    source=sample();asset.write_text(source,encoding='utf-8')
    host=inline_module_assets(module_html('150826df-0a9a-4b16-acaa-d675b7fffbe9',filename),str(tmp_path))
    encoded=re.search('data:text/html;base64,([A-Za-z0-9+/=]+)',host)[1]
    assert TEXT_FLIP_CSS in base64.b64decode(encoded).decode('utf-8')
    assert asset.read_text(encoding='utf-8')==source


def test_passive_cover_also_keeps_readable_text_without_scripts(tmp_path):
    asset=tmp_path/'module.html';asset.write_text(sample(),encoding='utf-8')
    cover=build_cover(asset)['html']
    assert 'scale:-1 1!important' in cover and 'ALVOS CERTOS' in cover
    assert '<script' not in cover
    assert 'transform:scaleX(-1)' in cover and 'transform:rotate(4deg)' in cover


def test_group_flip_is_countered_only_on_text_not_geometry_or_animation():
    # YAD slide 19: grp > grp-inner > shp > txt-l. V1 only handled shp > txt-l.
    source='''<section class="slide" id="s19"><div class="shp grp" style="transform:scaleX(-1)"><div class="grp-inner" style="transform:matrix(1,0,0,1,-46.68,-413.9)"><div class="shp" style="left:46.68px;top:456.41px;width:308.7px"><div class="txt-l" style="transform:rotate(4deg)">DESENVOLVIMENTO</div></div><svg><path d="M0 0L10 10"/></svg></div></div><script>animate('s19')</script></section>'''
    fixed=readable_text_markup(source)
    assert fixed.count('data-sk-text-flip="x"')==1
    assert fixed.replace(' data-sk-text-flip="x"','')==source
    assert readable_text_markup(fixed)==fixed


def test_nested_flip_parity_and_both_axes_preserve_siblings():
    source='''<div class="shp grp" style="transform: scaleX( -1 )"><div class="grp-inner"><div class="shp" style="transform:scaleX(-1)"><div class="txt-l" id="even">EVEN</div></div><div class="shp" style="transform:scaleY(-1)"><div class="txt-l" id="both">BOTH</div></div><div class="shp"><div class="txt-l" id="odd">ODD</div></div></div></div><div class="shp"><div class="txt-l" id="normal">NORMAL</div></div>'''
    fixed=readable_text_markup(source)
    assert 'id="even">EVEN' in fixed and 'id="normal">NORMAL' in fixed
    assert 'id="both" data-sk-text-flip="xy"' in fixed
    assert 'id="odd" data-sk-text-flip="x"' in fixed


def test_upgrade_v1_removes_obsolete_rules_and_keeps_document_idempotent(tmp_path):
    old='<style id="sk-readable-text-flips-v1">.shp[style*="scaleX(-1)"]>.txt-l{scale:-1 1!important}</style>'
    source=sample().replace('<head>','<head>'+old)
    fixed=runtime_document(source)
    assert 'sk-readable-text-flips-v1' not in fixed
    assert runtime_document(fixed)==fixed
    asset=tmp_path/'legacy.html';asset.write_text(source,encoding='utf-8')
    cover=build_cover(asset)['html']
    assert '.shp[style*=' not in cover
    assert 'data-sk-text-flip="x"' in cover


def test_multiline_void_tags_comments_scripts_and_entities_remain_exact():
    source='''<!--before--><div class="shp grp" style="transform:scaleY(-1)">
<img src="data:image/png;base64,AAAA"><br/>
<div class="txt-l">A &amp; B &#231;</div>
<script>const x="<div class='shp'>";</script></div>'''
    fixed=readable_text_markup(source)
    assert fixed.replace(' data-sk-text-flip="y"','')==source
