"""Read-only recovery of a HeyGen avatar look's catalog thumbnail."""
import asyncio
from collections import OrderedDict
import time
from urllib.parse import quote, urlsplit

import httpx


def _provider_image_url(value):
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (
            parts.scheme == "https"
            and parts.port in (None, 443)
            and parts.username is None
            and parts.password is None
            and host.endswith((".heygen.ai", ".heygen.com"))
        ):
            return value
    except ValueError:
        pass
    return None


class AvatarPreviewLookup:
    def __init__(self):
        self._cache = OrderedDict()
        self._pending = {}

    async def _get_url(self, base, headers, avatar_id, original):
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(8, connect=3), follow_redirects=False
            ) as client:
                response = await client.get(
                    f"{base.rstrip('/')}/v3/avatars/looks/{quote(avatar_id, safe='')}", headers=headers
                )
            if response.status_code != 200:
                return None
            data = response.json().get("data")
            if not isinstance(data, dict) or data.get("id") != avatar_id:
                return None
            updated = _provider_image_url(data.get("preview_image_url"))
            return updated if updated != original else None
        except (httpx.RequestError, AttributeError, ValueError):
            return None

    async def refresh(self, base, headers, avatar_id, original):
        key = (avatar_id, original)
        cached = self._cache.get(key)
        if cached and time.monotonic() < cached[0]:
            return cached[1]
        if key in self._pending:
            return await asyncio.shield(self._pending[key])
        if len(self._pending) >= 3:
            return None

        async def lookup():
            try:
                result = await self._get_url(base, headers, avatar_id, original)
                self._cache[key] = (time.monotonic() + 60, result)
                self._cache.move_to_end(key)
                if len(self._cache) > 256:
                    self._cache.popitem(last=False)
                return result
            finally:
                self._pending.pop(key, None)

        task = asyncio.create_task(lookup())
        self._pending[key] = task
        return await asyncio.shield(task)
