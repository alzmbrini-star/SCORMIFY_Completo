"""Read durable Editor images without mistaking binary JPEGs for Base64."""
import base64
from binascii import Error as Base64Error
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def valid_asset_filename(filename: str) -> bool:
    return bool(filename) and filename not in {".", ".."} and not any(
        char in filename for char in ("/", "\\", ":", "\x00")
    )


def is_jpeg_name(filename: str) -> bool:
    return Path(filename).suffix.lower() in {".jpg", ".jpeg"}


def _is_jpeg(data: bytes) -> bool:
    return len(data) >= 4 and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")


def decode_global_asset(filename: str, data) -> bytes | None:
    if not isinstance(data, (str, bytes, bytearray, memoryview)) or not data:
        return None
    jpeg = is_jpeg_name(filename)
    raw = None if isinstance(data, str) else bytes(data)
    if raw is not None and (not jpeg or _is_jpeg(raw)):
        return raw
    try:
        decoded = base64.b64decode(data, validate=True)
    except (Base64Error, TypeError, ValueError):
        return None
    return decoded if decoded and (not jpeg or _is_jpeg(decoded)) else None


def read_global_asset_cache(path: Path) -> bytes | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data or (is_jpeg_name(path.name) and not _is_jpeg(data)):
        return None
    return data


def usable_image_cache(path: Path) -> bool:
    """Check JPEG boundary markers without loading the entire file for export."""
    if not is_jpeg_name(path.name):
        return path.is_file()
    try:
        with path.open("rb") as image:
            if image.read(3) != b"\xff\xd8\xff":
                return False
            image.seek(-2, os.SEEK_END)
            return image.read(2) == b"\xff\xd9"
    except OSError:
        return False


def cache_global_asset(path: Path, data: bytes) -> None:
    """A cache write must not expose a partially written asset to readers."""
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as target:
            temporary = Path(target.name)
            target.write(data)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
