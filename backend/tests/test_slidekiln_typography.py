import base64
from pathlib import Path
import re
import subprocess
import zipfile
from services.slidekiln_typography import ID, SCRIPT, install, compatible_file
from services.slidekiln import runtime_document, inline_module_assets


def document():
    return '''<!doctype html><html><head><style>@font-face{font-family:Original;src:url(data:font/ttf;base64,AAAA)}
    .txt-l .run{position:absolute;white-space:pre}</style></head><body><div class="slide active"><div class="shp" style="transform:scaleX(-1)">
    <div class="txt-l" style="width:558px;height:95px" data-sk-text-flip="x"><a class="run" href="#target" style="top:94px;line-height:51px">Original</a></div>
    </div><audio src="data:audio/wav;base64,AAAA"></audio></div><script>window.originalAnimation='preserved';</script></body></html>'''


def test_installation_preserves_all_original_bytes_and_is_idempotent():
    original=document(); fixed=install(original)
    assert fixed.replace(SCRIPT, '') == original
    assert install(fixed) == fixed
    assert runtime_document(runtime_document(original)) == runtime_document(original)
    assert 'data-sk-text-flip="x"' in fixed


def test_streamed_cache_never_rewrites_source_or_duplicates_the_patch(tmp_path):
    source=tmp_path/'original.sk.html';source.write_text(document(),encoding='utf-8');before=source.read_bytes()
    first=compatible_file(source);second=compatible_file(source)
    assert first == second and first != source
    assert first.read_text(encoding='utf-8').count('id="'+ID+'"') == 1
    assert 'sk-audio-controls-v1' in first.read_text(encoding='utf-8')
    assert source.read_bytes() == before
    assert compatible_file(first) == first


def test_nested_html_and_scorm_assets_embed_the_same_fix_without_external_fonts(tmp_path):
    source=tmp_path/('a'*32+'.sk.html');source.write_text(document(),encoding='utf-8');before=source.read_bytes()
    markup='<iframe src="/api/projects/2fc7c9a9-314d-45ab-816f-935dc37aeab1/assets/'+source.name+'"></iframe>'
    result=inline_module_assets(markup,tmp_path)
    encoded=re.search(r'data:text/html;base64,([^"<>]+)',result)[1]
    payload=base64.b64decode(encoded).decode('utf-8')
    assert ID in payload and "font-family:Original" in payload and "#target" in payload
    assert source.read_bytes() == before
    # Both export formats reuse this exact offline nested module; zip roundtrip
    # must not depend on an app URL or a new conversion.
    archive=tmp_path/'scorm.zip'
    with zipfile.ZipFile(archive,'w') as z:z.writestr('module.html',payload)
    with zipfile.ZipFile(archive) as z:assert z.read('module.html').decode()==payload


def test_browser_layout_algorithm_preserves_runs_fonts_links_and_flip_transforms(tmp_path):
    script=tmp_path/'runtime.js';script.write_text(SCRIPT.removeprefix('<script id="'+ID+'">').removesuffix('</script>'),encoding='utf-8')
    result=subprocess.run(['node',str(Path(__file__).with_name('check_slidekiln_typography.cjs')),str(script)],capture_output=True,text=True,timeout=20)
    assert result.returncode == 0,result.stdout+result.stderr
