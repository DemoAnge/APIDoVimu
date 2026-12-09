from __future__ import annotations

import shutil
from functools import lru_cache
from typing import Any

from app.config import Settings
from app.core.http import DEFAULT_UA
from app.services.ffmpeg import detect_ffmpeg


@lru_cache(maxsize=1)
def _chrome_impersonate() -> Any:
    """Return a Chrome impersonate target when curl_cffi can serve it."""
    try:
        import yt_dlp
        from yt_dlp.networking.impersonate import ImpersonateTarget

        target = ImpersonateTarget.from_str("chrome")
        ydl = yt_dlp.YoutubeDL(
            {"quiet": True, "noprogress": True, "no_warnings": True, "impersonate": target}
        )
        ydl.close()
        return target
    except Exception:
        return None


def _js_runtimes() -> dict[str, dict]:
    """Enable Deno by default and Node when it is on PATH."""
    runtimes: dict[str, dict] = {"deno": {}}
    node = shutil.which("node")
    if node:
        runtimes["node"] = {"path": node}
    return runtimes


def base_ydl_opts(settings: Settings, *, skip_download: bool = False) -> dict[str, Any]:
    """Shared yt-dlp options for inspect, search, and download."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "no_color": True,
        "socket_timeout": settings.socket_timeout,
        "retries": 2,
        "http_headers": {
            "User-Agent": DEFAULT_UA,
            "Accept-Language": "en-US,en;q=0.9",
        },
        "extractor_args": {"youtube": {"skip": ["translated_subs"]}},
        "js_runtimes": _js_runtimes(),
    }
    impersonate = _chrome_impersonate()
    if impersonate is not None:
        opts["impersonate"] = impersonate
    if skip_download:
        opts["skip_download"] = True
        opts["extract_flat"] = False
    ffmpeg = detect_ffmpeg(settings)
    if ffmpeg:
        opts["ffmpeg_location"] = str(ffmpeg)
    if settings.cookies_file:
        opts["cookiefile"] = settings.cookies_file
    if settings.proxy:
        opts["proxy"] = settings.proxy
    return opts
