from __future__ import annotations

import ipaddress
import re
from urllib.parse import parse_qs, urlparse

from app.core.exceptions import InvalidUrlError

_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
}


def _parse_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse a hostname as an IP, including decimal IPv4 forms."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    if host.isdigit():
        try:
            return ipaddress.ip_address(int(host))
        except ValueError:
            return None
    return None


def _unsafe_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True for loopback, private, link-local, multicast, or unspecified addresses."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_media_url(raw: str) -> str:
    """Reject non-http(s) URLs and loopback, private, or link-local hosts."""
    if not raw or not isinstance(raw, str):
        raise InvalidUrlError("El enlace es obligatorio.")

    url = raw.strip()
    if len(url) > 2048:
        raise InvalidUrlError("El enlace es demasiado largo.")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise InvalidUrlError("Solo se aceptan enlaces http o https.")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise InvalidUrlError("El enlace no tiene un host válido.")

    if host in _BLOCKED_HOSTS or host.endswith(".localhost"):
        raise InvalidUrlError("Ese host no está permitido.")

    ip = _parse_ip(host)
    if ip is not None and _unsafe_ip(ip):
        raise InvalidUrlError("No se permiten direcciones locales o privadas.")

    return url


def hostname_of(url: str) -> str:
    """Return the lowercase hostname of a URL, or an empty string."""
    return (urlparse(url).hostname or "").lower()


_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YOUTUBE_PATH_KINDS = {"shorts", "embed", "live", "v", "clip"}


def _is_youtube_host(host: str) -> bool:
    """True for youtube.com, youtu.be, and youtube-nocookie hosts."""
    host = host.lower().removeprefix("www.")
    return (
        host == "youtu.be"
        or host == "youtube.com"
        or host.endswith(".youtube.com")
        or host == "youtube-nocookie.com"
        or host.endswith(".youtube-nocookie.com")
    )


def youtube_video_id(url: str) -> str | None:
    """Return the 11-character YouTube id when the URL is actually YouTube."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if not _is_youtube_host(host):
        return None
    if host.removeprefix("www.") == "youtu.be":
        ident = (parsed.path or "/").strip("/").split("/", 1)[0]
        return ident if _YOUTUBE_ID.fullmatch(ident) else None
    query_id = (parse_qs(parsed.query).get("v") or [None])[0]
    if query_id and _YOUTUBE_ID.fullmatch(query_id):
        return query_id
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[0].lower() in _YOUTUBE_PATH_KINDS:
        ident = parts[1][:11]
        return ident if _YOUTUBE_ID.fullmatch(ident) else None
    return None


def candidate_media_urls(url: str) -> list[str]:
    """URLs to try, including Facebook when a YouTube id is only digits."""
    ordered = [url]
    ident = youtube_video_id(url)
    if ident and ident.isdigit():
        for alt in (
            f"https://www.facebook.com/watch/?v={ident}",
            f"https://www.facebook.com/reel/{ident}",
        ):
            if alt not in ordered:
                ordered.append(alt)
    return ordered
