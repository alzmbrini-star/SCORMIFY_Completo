"""SCORM-only visual startup and lossless media externalization."""
import base64
import hashlib
import re
import uuid
from pathlib import Path


def install_initial_loader(html):
    script = (Path(__file__).parent / 'export_assets/initial-loader.js').read_text(encoding='utf-8')
    pattern = re.compile(r'<script\b[^>]*>(.*?)</script\s*>', re.I | re.S)
    for match in pattern.finditer(html):
        if "document.getElementById('scormify-loader')" in match.group(1):
            return html[:match.start()] + '<script id="scormify-initial-loader-v2">\n' + script + '\n</script>' + html[match.end():]
    raise ValueError('Initial SCORM loader block not found; refusing to silently export the old loader.')


def externalize_scorm_images(course, assets_dir):
    """Keep exact raster bytes, deduplicate and rewrite the export snapshot only.

    HTML/SVG snippets stay untouched. srcdoc relative image URLs resolve against
    the parent package URL. No recompression, learning-rule changes or database writes.
    """
    assets_dir = Path(assets_dir)
    assets_dir.mkdir(parents=True, exist_ok=True)
    extensions = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/jpg': '.jpg',
                  'image/gif': '.gif', 'image/webp': '.webp', 'image/avif': '.avif', 'image/bmp': '.bmp'}
    known = {}
    for path in assets_dir.iterdir():
        if path.is_file() and path.suffix.lower() in extensions.values():
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''): digest.update(chunk)
            known[digest.hexdigest()] = path.name
    stats = {'references': 0, 'newFiles': 0, 'removedDataChars': 0}
    def store(blocks, extension):
        # Deferred media must stay bounded-memory too: copy decoded bytes, never
        # expand an entire token into a giant base64 string just to decode it.
        temporary = assets_dir / ('.scorm-image-' + uuid.uuid4().hex + '.part')
        digest = hashlib.sha256()
        try:
            size = 0
            with temporary.open('wb') as target:
                for block in blocks:
                    size += len(block)
                    if size > 33 * 1024 * 1024: raise ValueError('Imagem acima do limite seguro.')
                    digest.update(block); target.write(block)
            if not size: raise ValueError('Imagem vazia.')
            key = digest.hexdigest()
            name = known.get(key)
            if name is None:
                name = 'scorm-image-' + key + extension
                temporary.replace(assets_dir / name)
                known[key] = name
                stats['newFiles'] += 1
            return name
        finally:
            temporary.unlink(missing_ok=True)
    def file_chunks(path, encoded=False):
        with Path(path).open('rb') as source:
            for block in iter(lambda: source.read(48 * 1024), b''):
                yield base64.b64decode(block, validate=True) if encoded else block
    def image(value):
        match = re.match(r'^data:(image/(?:png|jpeg|jpg|gif|webp|avif|bmp));base64,', value, re.I)
        if not match or len(value) > 44 * 1024 * 1024:
            return value
        try:
            from services.export_media_stream import CURRENT
            stream = CURRENT.get()
            payload = value[match.end():]
            deferred = stream.pattern.fullmatch(payload) if stream else None
            if deferred:
                kind, path = stream.entries[int(deferred[1])]
                if kind not in ('file', 'literal_file'): return value
                name = store(file_chunks(path, encoded=kind=='literal_file'), extensions[match.group(1).lower()])
            else:
                raw = base64.b64decode(payload, validate=True)
                name = store([raw], extensions[match.group(1).lower()])
        except (ValueError, base64.binascii.Error):
            return value
        stats['references'] += 1
        stats['removedDataChars'] += len(value)
        return 'assets/' + name
    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items(): value[key] = visit(item)
        elif isinstance(value, list):
            for index, item in enumerate(value): value[index] = visit(item)
        elif isinstance(value, str) and value.startswith('data:image/'):
            return image(value)
        return value
    visit(course)
    return stats
