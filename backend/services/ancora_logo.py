"""User-approved image substitution for one saved deck, not a reconversion.

The original asset remains untouched. Only two exact image payloads can change;
no markup, geometry, timing, script, typography, or assessment is rewritten.
"""
import base64
import hashlib
import json
import re
import uuid
from pathlib import Path

PROJECT = '2fc7c9a9-314d-45ab-816f-935dc37aeab1'
ASSET = 'cdba062dc7684b33a5c4a166869d44b8.sk.html'
ID = 'ancora-group-approved-logo-v1'
MANIFEST = Path(__file__).with_name('ancora_logo_approved.json')
MARKER = ('<meta name="scormify-approved-logo" content="'+ID+';occurrences=15">').encode()


def compatible_file(path, project_id=None):
    path = Path(path)
    # The exact course/asset scope prevents applying this customer's logo to
    # other imports or other projects, even if they share an image fingerprint.
    owner = project_id if project_id is not None else path.parent.parent.name
    if path.name != ASSET or path.parent.name != 'assets' or owner != PROJECT:
        return path
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    new = manifest['replacement'].encode('ascii')
    assert hashlib.sha256(base64.b64decode(new, validate=True)).hexdigest() == manifest['sha256']
    old = {v['data'].encode('ascii'): v['count'] for k,v in manifest['originals'].items()
           if hashlib.sha256(base64.b64decode(v['data'], validate=True)).hexdigest() == k}
    assert len(old) == 2 and sum(old.values()) == 15 and all(token not in new for token in old)
    stat = path.stat()
    folder = path.parent / '_sk-logo'; folder.mkdir(exist_ok=True)
    target = folder / (ID+'-'+manifest['sha256'][:16]+'-'+str(stat.st_mtime_ns)+'-'+str(stat.st_size)+'.sk.html')
    if target.is_file(): return target
    partial = target.with_name(target.name+'.'+uuid.uuid4().hex+'.partial')
    counts = {token: 0 for token in old}
    pattern = re.compile(b'|'.join(re.escape(token) for token in old))
    keep = max(map(len, old))
    try:
        with path.open('rb') as source, partial.open('wb') as output:
            head = source.read(8192)
            head, count = re.subn(rb'(<head\b[^>]*>)', lambda m:m[0]+MARKER, head, count=1, flags=re.I)
            if not count: raise ValueError('Cabeçalho não reconhecido; logo não substituído.')
            pending = head
            while True:
                block = source.read(64*1024)
                pending += block
                cursor = 0
                for match in pattern.finditer(pending):
                    output.write(pending[cursor:match.start()]); output.write(new)
                    counts[match[0]] += 1; cursor = match.end()
                pending = pending[cursor:]
                if not block:
                    output.write(pending); break
                cut = max(0, len(pending)-keep)
                output.write(pending[:cut]); pending = pending[cut:]
        if counts != old:
            raise ValueError('O pacote mudou: substituição do logo não aplicada.')
        partial.replace(target)
        return target
    finally:
        partial.unlink(missing_ok=True)
