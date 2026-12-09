from __future__ import annotations

import threading
import time
from urllib.parse import parse_qs, urlparse

from app.core.urls import youtube_video_id


class InspectCache:
    """Remember a successful inspect so a rewritten download URL can reuse it."""

    def __init__(self, ttl_seconds: int = 1800, max_entries: int = 128) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._lock = threading.Lock()
        self._items: dict[str, tuple[float, str, dict]] = {}

    def put(self, url: str, info: dict) -> None:
        """Store extract info under the request URL, webpage URL, and media id."""
        now = time.monotonic()
        payload = (now, url, info)
        with self._lock:
            for key in _keys_for(url, info):
                self._items[key] = payload
            self._evict_locked()

    def get(self, url: str) -> tuple[str, dict] | None:
        """Return (working_url, info) when a matching inspect is still fresh."""
        now = time.monotonic()
        with self._lock:
            for key in _keys_for(url, None):
                hit = self._items.get(key)
                if hit is None:
                    continue
                stored_at, working_url, info = hit
                if now - stored_at > self._ttl:
                    continue
                return working_url, info
        return None

    def _evict_locked(self) -> None:
        """Drop expired entries, then the oldest if the cache is over max_entries."""
        now = time.monotonic()
        expired = [key for key, (stored_at, _, _) in self._items.items() if now - stored_at > self._ttl]
        for key in expired:
            self._items.pop(key, None)
        if len(self._items) <= self._max:
            return
        ordered = sorted(self._items.items(), key=lambda item: item[1][0])
        overflow = len(self._items) - self._max
        for key, _ in ordered[:overflow]:
            self._items.pop(key, None)


def _keys_for(url: str, info: dict | None) -> list[str]:
    """Build lookup keys that survive a YouTube rewrite of a numeric id."""
    keys = [url]
    ident = youtube_video_id(url)
    if ident:
        keys.append(f"id:{ident}")
    query_id = (parse_qs(urlparse(url).query).get("v") or [None])[0]
    if query_id:
        keys.append(f"id:{query_id}")
    if info:
        media_id = str(info.get("id") or "").strip()
        if media_id:
            keys.append(f"id:{media_id}")
        for extra in (info.get("webpage_url"), info.get("original_url")):
            if extra:
                keys.append(str(extra))
    seen: set[str] = set()
    unique: list[str] = []
    for key in keys:
        if key and key not in seen:
            seen.add(key)
            unique.append(key)
    return unique
