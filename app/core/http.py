from __future__ import annotations

import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.exceptions import InvalidUrlError, RateLimitedError
from app.core.urls import validate_media_url

logger = logging.getLogger(__name__)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def fetch_bytes(
    url: str,
    *,
    timeout: float = 20,
    max_bytes: int = 5_000_000,
    headers: dict[str, str] | None = None,
    reject_html: bool = False,
    safe: bool = True,
    stop_on_429: bool = False,
) -> bytes | None:
    """Download up to max_bytes from an http(s) URL. Returns None on failure."""
    if safe:
        try:
            url = validate_media_url(url)
        except InvalidUrlError:
            logger.warning("blocked unsafe fetch host")
            return None
    request_headers = {"User-Agent": DEFAULT_UA, **(headers or {})}
    try:
        req = Request(url, headers=request_headers)
        with urlopen(req, timeout=timeout) as response:
            data = response.read(max_bytes + 1)
    except HTTPError as exc:
        if exc.code == 429:
            logger.info("http 429, recurso omitido")
            if stop_on_429:
                raise RateLimitedError() from exc
            return None
        if exc.code != 404:
            logger.warning("http fetch failed (%s)", exc.code)
        return None
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        logger.warning("http fetch failed (%s)", type(exc).__name__)
        return None
    if not data or len(data) > max_bytes:
        return None
    if reject_html:
        head = data[:32].lstrip().lower()
        if head.startswith(b"<!doctype") or head.startswith(b"<html"):
            return None
    return data


def fetch_text(
    url: str,
    *,
    timeout: float = 15,
    max_bytes: int = 512_000,
    headers: dict[str, str] | None = None,
    safe: bool = True,
    stop_on_429: bool = False,
) -> str | None:
    """Download a URL and decode it as UTF-8 text."""
    data = fetch_bytes(
        url,
        timeout=timeout,
        max_bytes=max_bytes,
        headers=headers,
        safe=safe,
        stop_on_429=stop_on_429,
    )
    if not data:
        return None
    return data.decode("utf-8", errors="replace")


def fetch_json(
    url: str,
    *,
    timeout: float = 12,
    max_bytes: int = 512_000,
    headers: dict[str, str] | None = None,
    safe: bool = True,
) -> dict | list | None:
    """Download a URL and parse JSON. Returns None if the body is not an object or array."""
    import json

    text = fetch_text(
        url,
        timeout=timeout,
        max_bytes=max_bytes,
        headers=headers,
        safe=safe,
    )
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, (dict, list)):
        return None
    return payload
