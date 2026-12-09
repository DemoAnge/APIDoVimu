from __future__ import annotations

from typing import Any

from app.config import Settings
from app.services.ffmpeg import detect_ffmpeg


def base_ydl_opts(settings: Settings, *, skip_download: bool = False) -> dict[str, Any]:
    """Shared yt-dlp options for inspect, search, and download."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "no_color": True,
        "socket_timeout": settings.socket_timeout,
        "retries": 2,
    }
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
