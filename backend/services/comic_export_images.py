"""Export-only lossless HQ derivatives. Never changes source assets or lessons."""
import hashlib
import html
import re
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from services.astryx_images import generated_filename

_LOCK = threading.Lock()
_PROTECTED = re.compile(r'(<(?:script|style|textarea|pre|code|template)\b[^>]*>.*?</(?:script|style|textarea|pre|code|template)\s*>|<!--.*?-->)', re.I | re.S)
_IMG = re.compile(r'<img\b[^>]*?(?<![\w:-])src\s*=\s*(["\'])([^"\']+)\1[^>]*>', re.I)


def _parts(document):
    return _PROTECTED.split(document)


def lossless_image(source, on_state=None):
    """Same dimensions and decoded RGBA pixels; keep original if not smaller."""
    source = Path(source)
    if not source.is_file() or source.stat().st_size < 120_000:
        return source
    stat = source.stat()
    digest = hashlib.sha256(b'hq-lossless-v1:')
    try:
        with source.open('rb') as stream:
            for block in iter(lambda: stream.read(192 * 1024), b''):
                digest.update(block)
    except OSError:
        return source
    key = digest.hexdigest()
    cache = Path(tempfile.gettempdir()) / 'scormify-hq-export'
    target = cache / (key + '.webp')
    try:
        # Atomic completed files are immutable. Warm exports must not wait
        # for an unrelated cold image holding the bounded codec lock.
        if target.is_file():
            _notify(on_state, 'cached')
            return target
        with _LOCK:
            if target.is_file():
                _notify(on_state, 'cached')
                return target
            if target.with_suffix('.original').is_file():
                return source
            from PIL import Image
            with Image.open(source) as original:
                # Orientation/color-profile semantics must not be lost. Do not
                # resize, flatten transparency or transcode animated artwork.
                if (original.format != 'PNG' or getattr(original, 'is_animated', False)
                        or original.width * original.height > 16_000_000
                        or original.info.get('icc_profile') or original.getexif()):
                    return source
                image = original.convert('RGBA')
                cache.mkdir(exist_ok=True)
                temporary = target.with_suffix('.part')
                try:
                    # In lossless mode quality controls compression effort,
                    # NOT visual quality. Keep the v1 content cache compatible.
                    image.save(temporary, 'WEBP', lossless=True, exact=True, method=1, quality=50)
                    if temporary.stat().st_size >= stat.st_size * .9:
                        target.with_suffix('.original').touch()
                        return source
                    with Image.open(temporary) as check:
                        if check.size != image.size or check.convert('RGBA').tobytes() != image.tobytes():
                            return source
                    temporary.replace(target)
                finally:
                    temporary.unlink(missing_ok=True)
            return target
    except Exception:
        return source


def _notify(callback, *args):
    if callback:
        try:
            callback(*args)
        except Exception:
            pass  # Telemetry must never break or change the exported lesson.


def light_image(source, on_state=None):
    """Explicitly opted-in screen derivative. Originals remain byte-identical."""
    source = Path(source)
    if not source.is_file(): return source
    try:
        digest = hashlib.sha256(b'hq-light-q88-1440-v1:')
        with source.open('rb') as stream:
            for block in iter(lambda: stream.read(192 * 1024), b''):
                digest.update(block)
        cache = Path(tempfile.gettempdir()) / 'scormify-hq-export'
        target = cache / (digest.hexdigest() + '.webp')
        if target.is_file():
            _notify(on_state, 'cached'); return target
        with _LOCK:
            if target.is_file():
                _notify(on_state, 'cached'); return target
            from PIL import Image
            with Image.open(source) as original:
                if (original.format not in ('PNG','JPEG','WEBP') or getattr(original,'is_animated',False)
                        or original.width * original.height > 16_000_000
                        or original.info.get('icc_profile') or original.getexif()): return source
                image = original.convert('RGBA' if 'A' in original.getbands() else 'RGB')
                image.thumbnail((1440,1440),Image.Resampling.LANCZOS)
                cache.mkdir(exist_ok=True)
                temporary = target.with_suffix('.part')
                try:
                    image.save(temporary,'WEBP',quality=88,method=4)
                    if temporary.stat().st_size >= source.stat().st_size * .9: return source
                    with Image.open(temporary) as check:
                        check.load()
                        if check.size != image.size: return source
                    temporary.replace(target)
                finally:
                    temporary.unlink(missing_ok=True)
        return target
    except Exception:
        return source


def prepare_comic_export_images(document, assets_dir, *, package=False, replaced=None, on_progress=None):
    from services.course_display_layout import upgrade_display_html
    document = upgrade_display_html(document)
    if not isinstance(document, str) or not re.search(r'data-comic-course=["\']v3["\']', document) or not assets_dir:
        return document
    root = Path(assets_dir)
    parts = _parts(document)
    total = sum(1 for part in parts[::2] for match in _IMG.finditer(part)
                if re.fullmatch(r'/api/projects/[A-Za-z0-9_-]+/assets/[^/]+', urlsplit(html.unescape(match[2])).path)
                and generated_filename(urlsplit(html.unescape(match[2])).path.rsplit('/', 1)[-1]))
    current = 0

    def replace(match):
        nonlocal current
        url = urlsplit(html.unescape(match[2]))
        asset = re.fullmatch(r'/api/projects/([A-Za-z0-9_-]+)/assets/([^/]+)', url.path)
        if not asset or not generated_filename(asset[2]):
            return match[0]
        current += 1
        _notify(on_progress, current, total, 'preparing')
        source = root / asset[2]
        if not source.is_file():
            source = root.parent.parent / asset[1] / 'assets' / asset[2]
        profile = light_image if re.search(r'data-comic-image-profile=["\']light-v1["\']', document) else lossless_image
        result = profile(source, lambda state: _notify(on_progress, current, total, state))
        if result == source:
            _notify(on_progress, current, total, 'original')
            return match[0]
        if package:
            import shutil
            # Content-addressed: one packaged file even if reused in many panels.
            name = 'hq-' + hashlib.sha256(result.read_bytes()).hexdigest() + '.webp'
            destination = root / name
            if not destination.is_file():
                shutil.copyfile(result, destination)
            replacement = 'assets/' + name
            if replaced is not None:
                replaced.add(asset[2])
        else:
            from services.html_exporter import file_to_base64
            replacement = file_to_base64(str(result))
            if not replacement:
                return match[0]
            # Windows MIME tables do not always register WebP.
            replacement = 'data:image/webp;base64,' + replacement.split(';base64,', 1)[1]
        _notify(on_progress, current, total, 'ready')
        return match[0].replace(match[2], html.escape(replacement, quote=True), 1)

    for index in range(0, len(parts), 2):
        parts[index] = _IMG.sub(replace, parts[index])
    return ''.join(parts)


def omit_replaced_package_originals(original, candidates, assets_dir):
    """Remove ONLY export copies no longer referenced outside replaced HQ tags.

    Conservative for scripts, styles, custom links, backgrounds and other slides:
    any remaining filename mention protects the copied original. Source untouched.
    """
    def strings(value):
        if isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)
        elif isinstance(value, str):
            if value.startswith('__B64__:'):
                import base64
                try:
                    if len(value) > 4 * 1024 * 1024:
                        yield ' '.join(candidates)
                        return
                    value = base64.b64decode(value[8:], validate=True).decode('utf-8')
                except (ValueError, UnicodeError):
                    yield ' '.join(candidates)
                    return
            if re.search(r'data-comic-course=["\']v3["\']', value):
                parts = _parts(value)
                def clear(match):
                    asset = re.fullmatch(r'/api/projects/[A-Za-z0-9_-]+/assets/([^/]+)', urlsplit(html.unescape(match[2])).path)
                    return match[0].replace(match[2], '', 1) if asset and asset[1] in candidates else match[0]
                for index in range(0, len(parts), 2):
                    parts[index] = _IMG.sub(clear, parts[index])
                value = ''.join(parts)
            yield value
    protected = set()
    for value in strings(original):
        protected.update(name for name in candidates if name in value)
    for name in candidates - protected:
        if generated_filename(name):
            (Path(assets_dir) / name).unlink(missing_ok=True)
