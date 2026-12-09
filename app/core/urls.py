from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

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
