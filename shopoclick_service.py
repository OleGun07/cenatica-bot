"""Optional cached loader for the Shopoclick city-price JSON feed."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import aiohttp

from providers.shopoclick import ShopoclickDataError, ShopoclickExport, parse_export


MAX_FEED_BYTES = 20 * 1024 * 1024
CACHE_TTL = timedelta(hours=6)


class ShopoclickService:
    def __init__(self, url: str, *, cache_ttl: timedelta = CACHE_TTL):
        self.url = url
        self.cache_ttl = cache_ttl
        self._export: ShopoclickExport | None = None
        self._loaded_at: datetime | None = None
        self._lock = asyncio.Lock()

    @property
    def is_configured(self) -> bool:
        return bool(self.url)

    async def get_export(self) -> ShopoclickExport:
        if not self.url:
            raise RuntimeError("Shopoclick feed URL is not configured")
        now = datetime.now(timezone.utc)
        if self._export is not None and self._loaded_at is not None:
            if now - self._loaded_at < self.cache_ttl:
                return self._export
        async with self._lock:
            now = datetime.now(timezone.utc)
            if self._export is not None and self._loaded_at is not None:
                if now - self._loaded_at < self.cache_ttl:
                    return self._export
            timeout = aiohttp.ClientTimeout(total=25)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(self.url, allow_redirects=False) as response:
                    if response.status != 200:
                        raise RuntimeError(
                            f"Shopoclick feed returned HTTP {response.status}"
                        )
                    if response.content_length and response.content_length > MAX_FEED_BYTES:
                        raise RuntimeError("Shopoclick feed is larger than 20 MB")
                    body = await response.content.read(MAX_FEED_BYTES + 1)
                    if len(body) > MAX_FEED_BYTES:
                        raise RuntimeError("Shopoclick feed is larger than 20 MB")
            try:
                data = json.loads(body)
                parsed = parse_export(data)
            except (UnicodeDecodeError, json.JSONDecodeError, ShopoclickDataError) as exc:
                raise RuntimeError(f"Shopoclick feed is invalid: {exc}") from exc
            self._export = parsed
            self._loaded_at = now
            return parsed
