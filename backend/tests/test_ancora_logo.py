import base64
import hashlib
import json
from pathlib import Path

import pytest
from services import ancora_logo as logo


def manifest():
    return json.loads(logo.MANIFEST.read_text(encoding='utf-8'))


def package():
    data = manifest()
    result = b'<html><head></head><body>'
    # Exercise replacement across the streaming chunk boundary, twice.
    for token, meta in data['originals'].items():
        for i in range(meta['count']):
            result += b' '*65530 + b'<img src="data:image/png;base64,'+meta['data'].encode()+b'" style="width:222px;height:58px">'
    return result+b'<a href="https://example.com">Link</a><audio src="untouched.mp3"></audio><script>animate()</script></body></html>'


def source(tmp_path, content=None, project=logo.PROJECT, filename=logo.ASSET):
    path = tmp_path/project/'assets'/filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(package() if content is None else content)
    return path


def test_only_fifteen_exact_payloads_change_and_source_is_retained(tmp_path):
    path = source(tmp_path)
    before = path.read_bytes()
    actual = logo.compatible_file(path)
    expected = before.replace(b'<head>', b'<head>'+logo.MARKER, 1)
    data = manifest()
    for item in data['originals'].values():
        expected = expected.replace(item['data'].encode(), data['replacement'].encode())
    assert actual.read_bytes() == expected
    assert expected.count(data['replacement'].encode()) == 15
    assert path.read_bytes() == before and actual != path
    assert logo.compatible_file(path) == actual


@pytest.mark.parametrize('project,filename', [('other',logo.ASSET),(logo.PROJECT,'other.sk.html')])
def test_other_courses_and_assets_are_never_changed(tmp_path, project, filename):
    path = source(tmp_path, project=project, filename=filename)
    assert logo.compatible_file(path) == path
    assert not (path.parent/'_sk-logo').exists()


def test_changed_package_fails_closed_without_overwriting_it(tmp_path):
    path = source(tmp_path, content=b'<html><head></head><body>Changed</body></html>')
    with pytest.raises(ValueError, match='pacote mudou'): logo.compatible_file(path)
    assert path.read_bytes() == b'<html><head></head><body>Changed</body></html>'
    assert not list(path.parent.rglob('*.partial'))


def test_scorm_temporary_assets_use_explicit_module_owner(tmp_path):
    path = source(tmp_path, project='temporary-scorm-package')
    assert logo.compatible_file(path, project_id='other') == path
    result = logo.compatible_file(path, project_id=logo.PROJECT)
    assert result.read_bytes().count(manifest()['replacement'].encode()) == 15


def test_approved_image_bytes_match_the_user_supplied_original():
    from PIL import Image
    import io
    data = manifest(); raw = base64.b64decode(data['replacement'], validate=True)
    assert hashlib.sha256(raw).hexdigest() == '299fcc3a05b258fb1e5b8bb0d73bad099ca1fbfeeeedfdc453a22c0f3a6fe7e0'
    image = Image.open(io.BytesIO(raw))
    assert image.size == (348, 91) and image.mode == 'RGBA'


def test_typography_and_audio_are_applied_after_logo_without_touching_source(tmp_path):
    from services.slidekiln_typography import compatible_file, ID
    path = source(tmp_path)
    before = path.read_bytes()
    result = compatible_file(path).read_bytes()
    assert ID.encode() in result and logo.MARKER in result
    assert result.count(manifest()['replacement'].encode()) == 15
    assert path.read_bytes() == before
