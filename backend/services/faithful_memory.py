"""Conservative child-process budget within the web container's memory limit."""
from pathlib import Path

MIB = 1024**2


class FaithfulMemoryBusy(ValueError):
    """Pre-launch pressure only: safe to wait, no native renderer was started."""


def release_file_cache(path):
    """Advisory eviction of our own closed temporary files, not global caches."""
    import os
    if not hasattr(os, 'posix_fadvise') or not hasattr(os, 'POSIX_FADV_DONTNEED'):
        return
    try:
        with open(path, 'rb') as source:
            os.posix_fadvise(source.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    except (OSError, ValueError):
        pass


def clean_inactive_file_bytes(root, version, current):
    # cgroup file usage includes tmpfs/shmem and dirty pages: those are NOT
    # spare memory. Credit only half of clean inactive disk cache, <=64MiB.
    try:
        stats = dict(line.split() for line in (Path(root)/'memory.stat').read_text().splitlines())
        prefix = 'total_' if version == 1 else ''
        def value(key):return max(0, int(stats.get(prefix+key, 0)))
        file_bytes = value('cache' if version == 1 else 'file')
        clean = max(0, file_bytes-value('shmem')-value('file_dirty' if version == 2 else 'dirty')-value('file_writeback' if version == 2 else 'writeback'))
        return min(value('inactive_file'), clean, current)//2 if current >= 0 else 0
    except (OSError, ValueError):
        return 0


def release_unused_memory():
    import gc
    import sys
    gc.collect()
    if sys.platform.startswith('linux'):
        try:
            import ctypes
            ctypes.CDLL(None).malloc_trim(0)
        except (AttributeError, OSError):
            pass


def worker_memory_mb():
    # RLIMIT_AS also counts mappings, so cap address space, not only the pixmap.
    # Leave at least 64 MiB for Mongo, HTTP requests and the parent renderer.
    for root, limit_name, current_name, version in (
        ('/sys/fs/cgroup', 'memory.max', 'memory.current', 2),
        ('/sys/fs/cgroup/memory', 'memory.limit_in_bytes', 'memory.usage_in_bytes', 1),
    ):
        try:
            limit = int((Path(root)/limit_name).read_text().strip())
            current = int((Path(root)/current_name).read_text().strip())
            if 0 < limit < 16 * 1024**3:
                reclaimable = min(64*MIB, clean_inactive_file_bytes(root, version, current))
                available = (limit-current+reclaimable)//MIB - 64
                if available < 96:
                    raise FaithfulMemoryBusy('Servidor sem memória livre suficiente para renderizar com segurança. O PDF e as páginas salvas estão preservados.')
                return min(160, available)
        except (OSError, OverflowError):
            continue
        except ValueError as exc:
            if isinstance(exc, FaithfulMemoryBusy):
                raise
    return 160
