from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

from app.core.http import fetch_bytes
from app.services.ffmpeg import detect_ffmpeg

logger = logging.getLogger(__name__)

_COVER_NAME = "cover.jpg"
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_YT_ID_RE = re.compile(r"(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{11})")


def _youtube_id(info: dict) -> str | None:
    extractor = str(info.get("extractor_key") or info.get("extractor") or "").lower()
    vid = str(info.get("id") or "")
    if vid and len(vid) == 11 and (not extractor or "youtube" in extractor):
        return vid
    url = str(info.get("webpage_url") or info.get("original_url") or info.get("thumbnail") or "")
    match = _YT_ID_RE.search(url)
    return match.group(1) if match else None


def thumbnail_candidates(info: dict) -> list[str]:
    """Rank thumbnail URLs, preferring JPEG stills over storyboards and webp."""
    ordered: list[str] = []
    seen: set[str] = set()

    def add(url: str | None) -> None:
        if not url or url in seen:
            return
        lowered = url.lower()
        if "storyboard" in lowered or "/sb/" in lowered:
            return
        seen.add(url)
        ordered.append(url)

    thumbs = [t for t in (info.get("thumbnails") or []) if isinstance(t, dict) and t.get("url")]

    def score(thumb: dict) -> tuple:
        url = str(thumb.get("url") or "")
        width = thumb.get("width") or 0
        height = thumb.get("height") or 0
        lowered = url.lower()
        webp = ".webp" in lowered
        jpg = (not webp) and any(
            token in lowered for token in (".jpg", ".jpeg", "hqdefault", "sddefault", "mqdefault", "maxres")
        )
        return (0 if webp else 1, 1 if jpg else 0, int(width) * int(height))

    thumbs.sort(key=score, reverse=True)
    for thumb in thumbs:
        add(thumb.get("url"))
    add(info.get("thumbnail"))
    video_id = _youtube_id(info)
    if video_id:
        for name in ("maxresdefault.jpg", "sddefault.jpg", "hq720.jpg", "hqdefault.jpg", "mqdefault.jpg"):
            add(f"https://i.ytimg.com/vi/{video_id}/{name}")
    return ordered


def best_thumbnail_url(info: dict) -> str | None:
    """Return the highest-ranked thumbnail URL, if any."""
    urls = thumbnail_candidates(info)
    return urls[0] if urls else None


def _local_cover_files(dest_dir: Path) -> list[Path]:
    if not dest_dir.is_dir():
        return []
    rank = {".jpg": 0, ".jpeg": 1, ".png": 2, ".webp": 3, ".gif": 4}
    files = [
        path
        for path in dest_dir.iterdir()
        if path.is_file() and path.suffix.lower() in _IMAGE_EXTS
    ]
    files.sort(key=lambda p: (rank.get(p.suffix.lower(), 9), -p.stat().st_size))
    return files


def _is_jpeg(data: bytes) -> bool:
    return data.startswith(b"\xff\xd8")


def _is_png(data: bytes) -> bool:
    return data.startswith(b"\x89PNG\r\n\x1a\n")


def cover_mime(data: bytes) -> str:
    """MIME type for an embedded cover image."""
    if _is_png(data):
        return "image/png"
    return "image/jpeg"


def to_jpeg(data: bytes, dest_dir: Path) -> bytes | None:
    """Keep JPEG/PNG bytes, or convert other image formats with FFmpeg."""
    if _is_jpeg(data) or _is_png(data):
        return data
    ffmpeg = detect_ffmpeg()
    if not ffmpeg:
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    src = dest_dir / "cover.bin"
    out = dest_dir / _COVER_NAME
    try:
        src.write_bytes(data)
        subprocess.run(
            [ffmpeg, "-y", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(out)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        if out.is_file() and out.stat().st_size > 200:
            converted = out.read_bytes()
            if _is_jpeg(converted):
                return converted
    except Exception:
        logger.warning("no se pudo convertir la portada a JPEG")
    finally:
        src.unlink(missing_ok=True)
    return None


def fetch_cover(url: str | None, dest_dir: Path) -> bytes | None:
    """Download a remote cover and normalize it for embedding."""
    if not url:
        return None
    data = fetch_bytes(
        url,
        timeout=20,
        max_bytes=5_000_000,
        headers={
            "Accept": "image/avif,image/webp,image/apng,image/jpeg,image/png,image/*,*/*;q=0.8",
            "Referer": "https://www.youtube.com/",
        },
        reject_html=True,
    )
    if not data or len(data) < 200:
        return None
    return to_jpeg(data, dest_dir)


def resolve_cover(info: dict, dest_dir: Path) -> bytes | None:
    """Pick the best local or remote cover art for a downloaded track."""
    best: bytes | None = None
    for path in _local_cover_files(dest_dir):
        try:
            converted = to_jpeg(path.read_bytes(), dest_dir)
        except OSError:
            continue
        if converted and (best is None or len(converted) > len(best)):
            best = converted
            if len(best) > 12_000:
                return best
    for url in thumbnail_candidates(info):
        data = fetch_bytes(
            url,
            timeout=20,
            max_bytes=5_000_000,
            headers={
                "Accept": "image/avif,image/webp,image/apng,image/jpeg,image/png,image/*,*/*;q=0.8",
                "Referer": "https://www.youtube.com/",
            },
            reject_html=True,
        )
        if not data or len(data) < 200:
            continue
        converted = to_jpeg(data, dest_dir)
        if converted and (best is None or len(converted) > len(best)):
            best = converted
            if len(best) > 20_000:
                break
    return best
