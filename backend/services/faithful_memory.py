"""Conservative child-process budget within the web container's memory limit."""
from pathlib import Path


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
    for root, limit_name, current_name in (
        ('/sys/fs/cgroup', 'memory.max', 'memory.current'),
        ('/sys/fs/cgroup/memory', 'memory.limit_in_bytes', 'memory.usage_in_bytes'),
    ):
        try:
            limit = int((Path(root)/limit_name).read_text().strip())
            current = int((Path(root)/current_name).read_text().strip())
            if 0 < limit < 16 * 1024**3:
                available = (limit-current)//1024**2 - 64
                if available < 96:
                    raise ValueError('Servidor sem memória livre suficiente para renderizar com segurança. As páginas salvas podem ser retomadas mais tarde.')
                return min(160, available)
        except (OSError, OverflowError):
            continue
        except ValueError as exc:
            if str(exc).startswith('Servidor'):
                raise
    return 160
