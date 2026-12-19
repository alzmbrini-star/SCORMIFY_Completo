import asyncio
import base64
import copy
import hashlib
import json
import zipfile
from pathlib import Path

from PIL import Image
import pytest
from services.comic_export_images import lossless_image, prepare_comic_export_images, omit_replaced_package_originals


def fixture(tmp_path):
    root = tmp_path / 'p1' / 'assets'
    root.mkdir(parents=True)
    name = 'ai_img_abcdef123456.png'
    image = Image.new('RGBA', (800, 600), (40, 120, 200, 170))
    # Uncompressed PNG guarantees a useful lossless test, without paid media.
    image.save(root / name, compress_level=0)
    document = ('<html><body data-comic-course="v3"><img alt="Cena" src="/api/projects/p1/assets/' + name + '">'
                '<img src="/api/projects/p1/assets/' + name + '"><b>Diálogo original</b>'
                '<fieldset><input type="radio" name="q" value="1"><button>Conferir</button></fieldset>'
                '<script>const answer=1;const score=7;</script></body></html>')
    return root, name, document


def test_lossless_pixels_dimensions_transparency_and_source_bytes(tmp_path):
    root, name, _ = fixture(tmp_path)
    original = (root / name).read_bytes()
    result = lossless_image(root / name)
    assert result.suffix == '.webp' and result.stat().st_size < len(original) * .9
    with Image.open(root / name) as a, Image.open(result) as b:
        assert a.size == b.size and a.convert('RGBA').tobytes() == b.convert('RGBA').tobytes()
    assert (root / name).read_bytes() == original
    assert lossless_image(root / name) == result


def test_fallbacks_and_protected_artwork(tmp_path):
    root, name, document = fixture(tmp_path)
    (root / name).write_bytes(b'corrupt' * 20000)
    assert prepare_comic_export_images(document, root) == document
    Image.new('RGB', (100, 100)).save(root / name)
    assert prepare_comic_export_images(document, root) == document
    for filename in ['logo.png', 'capture.png', '../secret.png']:
        candidate = document.replace(name, filename)
        assert prepare_comic_export_images(candidate, root) == candidate


def test_only_img_src_in_controlled_hq_not_scripts_links_css_or_other_courses(tmp_path):
    root, name, doc = fixture(tmp_path)
    script = '<script>const example=\'<img src="/api/projects/p1/assets/' + name + '">\';</script>'
    doc = doc.replace('</body>', script + '<a href="/api/projects/p1/assets/' + name + '">Original</a></body>')
    output = prepare_comic_export_images(doc, root)
    assert output.count('data:image/webp;base64,') == 2
    assert script in output and '<a href="/api/projects/p1/assets/' + name in output
    assert prepare_comic_export_images(doc.replace('data-comic-course', 'data-other'), root) == doc.replace('data-comic-course', 'data-other')
    assert prepare_comic_export_images(output, root) == output


def test_html_entrypoint_and_stream_are_offline_and_preserve_question(tmp_path):
    from services.html_exporter import process_html_content_images
    from services.export_media_stream import MediaStream, CURRENT
    root, name, doc = fixture(tmp_path)
    stream = MediaStream()
    token = CURRENT.set(stream)
    try:
        output = asyncio.run(process_html_content_images(doc, str(root), ''))
        assert len(output) < 2000
        expanded = b''.join(stream.chunks(output)).decode()
        assert expanded.count('data:image/webp;base64,') == 2
        assert '/api/projects/' not in expanded
        assert '<fieldset>' in expanded and 'const answer=1;const score=7;' in expanded
    finally:
        CURRENT.reset(token)
        stream.close()


def test_packaged_files_dedup_and_conservative_original_pruning(tmp_path):
    root, name, doc = fixture(tmp_path)
    copied = tmp_path / 'package' / 'assets'
    copied.mkdir(parents=True)
    (copied / name).write_bytes((root / name).read_bytes())
    replaced = set()
    output = prepare_comic_export_images(doc, copied, package=True, replaced=replaced)
    assert output.count('assets/hq-') == 2 and len(list(copied.glob('hq-*.webp'))) == 1
    assert 'data:image/' not in output
    # Other uses protect their exact original, even custom-script references.
    for extra in [name, '<script>const asset="' + name + '";</script>']:
        omit_replaced_package_originals([doc, extra], replaced, copied)
        assert (copied / name).is_file()
    omit_replaced_package_originals([doc], replaced, copied)
    assert not (copied / name).exists() and (root / name).exists()


@pytest.mark.parametrize('profile',['legacy','light'])
def test_real_exporters_preserve_snapshot_and_scorm_assets(tmp_path,profile):
    from models import Project
    from services.scorm_exporter import export_scorm_package
    from services.html_exporter import generate_standalone_html
    root, name, doc = fixture(tmp_path)
    if profile=='light': doc=doc.replace('data-comic-course="v3"','data-comic-course="v3" data-comic-image-profile="light-v1"')
    saved = {'id': 'p1', 'name': 'HQ', 'enableVlibras': False, 'course': {'slides': [
        {'id': 's1', 'title': 'HQ', 'elements': [{'id': 'e1', 'type': 'html', 'width': 960, 'height': 540, 'htmlContent': doc}]}]}}
    before = copy.deepcopy(saved)
    html_path = tmp_path / 'offline.html'
    asyncio.run(generate_standalone_html(saved, str(root), output_path=str(html_path)))
    exported_html = html_path.read_text(encoding='utf-8')
    embedded = json.JSONDecoder().raw_decode(exported_html.split('var courseData = ', 1)[1])[0]
    hq = embedded['slides'][0]['elements'][0]['htmlContent']
    if hq.startswith('__B64__:'):
        hq = base64.b64decode(hq[8:]).decode()
    assert hq.count('data:image/webp;base64,') == 2 and '/api/projects/' not in hq
    assert 'const answer=1;const score=7;' in hq
    project = Project(**saved)
    result = export_scorm_package(project, str(tmp_path), str(tmp_path / 'exports'))
    with zipfile.ZipFile(result) as archive:
        course = json.loads(archive.read('course.json'))
        content = course['slides'][0]['elements'][0]['htmlContent']
        if content.startswith('__B64__:'):
            content = base64.b64decode(content[8:]).decode()
        assert content.count('assets/hq-') == 2 and 'data:image/' not in content
        assert 'assets/' + name not in archive.namelist()
        images = [p for p in archive.namelist() if p.startswith('assets/hq-')]
        assert len(images) == 1
        assert images[0].encode() in archive.read('imsmanifest.xml')
        assert 'const answer=1;const score=7;' in content and '<fieldset>' in content
    assert saved == before


def test_profile_and_animation_fall_back_and_encoded_references_protect(tmp_path):
    root, name, doc = fixture(tmp_path)
    source = root / name
    Image.new('RGB', (800, 600)).save(source, compress_level=0, icc_profile=b'custom-profile')
    assert lossless_image(source) == source
    frames = [Image.new('RGBA', (800, 600), color) for color in ['red', 'blue']]
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=100, compress_level=0)
    assert lossless_image(source) == source
    encoded = '__B64__:' + base64.b64encode(('<script>const filename="' + name + '";</script>').encode()).decode()
    omit_replaced_package_originals([doc, encoded], {name}, root)
    assert source.is_file()


def test_warm_cache_bypasses_codec_queue_and_reports_reuse(tmp_path, monkeypatch):
    import services.comic_export_images as module
    root, name, document = fixture(tmp_path)
    prepared = lossless_image(root / name)
    class NoLock:
        def __enter__(self):
            raise AssertionError('Hot image must not wait for cold codec')
        def __exit__(self, *args):
            pass
    monkeypatch.setattr(module, '_LOCK', NoLock())
    events = []
    assert lossless_image(root / name, events.append) == prepared
    assert events == ['cached']
    notifications = []
    output = prepare_comic_export_images(document, root, on_progress=lambda *event: notifications.append(event))
    assert output.count('data:image/webp;base64,') == 2
    assert notifications == [(1,2,'preparing'),(1,2,'cached'),(1,2,'ready'),(2,2,'preparing'),(2,2,'cached'),(2,2,'ready')]


def test_thread_progress_is_ordered_scoped_and_optional(tmp_path):
    from services.html_export_recovery import REPORT, image_progress_bridge
    from services.html_exporter import generate_standalone_html
    async def run():
        assert image_progress_bridge(0,1) is None
        events = []
        async def record(event):
            events.append(event)
        token = REPORT.set(record)
        try:
            callback = image_progress_bridge(26,41)
            await asyncio.to_thread(callback,1,2,'preparing')
            await asyncio.to_thread(callback,1,2,'cached')
            await asyncio.to_thread(callback,1,2,'ready')
            assert len(events) == 3
            assert 'Slide 27 de 41 · imagem 1 de 2 deste bloco' in events[0]['message']
            assert 'reutilizando cópia pronta' in events[1]['message']
            assert [e['progress'] for e in events] == sorted(e['progress'] for e in events)
        finally:
            REPORT.reset(token)
        assert image_progress_bridge(0,1) is None
    asyncio.run(run())


def test_progress_failures_do_not_change_export_or_learning_rules(tmp_path):
    root, name, doc = fixture(tmp_path)
    def broken(*args):
        raise RuntimeError('progress unavailable')
    output = prepare_comic_export_images(doc, root, on_progress=broken)
    assert output.count('data:image/webp;base64,') == 2
    assert 'const answer=1;const score=7;' in output
