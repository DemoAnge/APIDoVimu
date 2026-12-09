from __future__ import annotations

from typing import Protocol

import yt_dlp

from app.config import Settings
from app.core.exceptions import ExtractionError
from app.core.urls import candidate_media_urls, hostname_of
from app.services.ydl import base_ydl_opts


def extraction_message(exc: BaseException, url: str) -> str:
    """Build a short Spanish error from a yt-dlp failure."""
    text = str(exc).lower()
    host = hostname_of(url) or "este sitio"
    if "unavailable" in text:
        return f"Este video no está disponible ({host})."
    if "private" in text:
        return "Este video es privado."
    if "login" in text or "sign in" in text or "cookies" in text:
        return (
            "Este sitio pide sesión. Exporta cookies del navegador "
            "si el video no es público."
        )
    if "no video found" in text or "cannot parse data" in text:
        return (
            f"No se encontró un video público en {host}. "
            "Si es de Facebook o Instagram, exporta cookies."
        )
    if "unsupported url" in text:
        return f"Este tipo de enlace no está soportado ({host})."
    return f"No se pudo leer este enlace ({host})."


class MediaExtractor(Protocol):
    def inspect(self, url: str, playlist: bool = False) -> dict: ...
    def search(self, query: str, limit: int = 10) -> dict: ...


class YtDlpExtractor:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def inspect(self, url: str, playlist: bool = False) -> dict:
        """Extract metadata for a media URL without downloading it."""
        first_exc: BaseException | None = None
        for candidate in candidate_media_urls(url):
            try:
                return self._extract(candidate, playlist)
            except yt_dlp.utils.DownloadError as exc:
                if first_exc is None:
                    first_exc = exc
            except ExtractionError:
                raise
            except Exception as exc:  # noqa: BLE001
                if first_exc is None:
                    first_exc = exc
        if first_exc is not None:
            raise ExtractionError(extraction_message(first_exc, url)) from first_exc
        raise ExtractionError("El enlace no devolvió información.")

    def _extract(self, url: str, playlist: bool) -> dict:
        """Run one yt-dlp metadata extract for a single URL."""
        opts = base_ydl_opts(self._settings, skip_download=True)
        opts["noplaylist"] = not playlist
        if playlist:
            opts["extract_flat"] = "in_playlist"
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            raise ExtractionError("El enlace no devolvió información.")
        return info

    def search(self, query: str, limit: int = 10) -> dict:
        """Search YouTube via yt-dlp ytsearchN:query."""
        limit = max(1, min(limit, 20))
        opts = base_ydl_opts(self._settings, skip_download=True)
        opts["extract_flat"] = True
        opts["noplaylist"] = True
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise ExtractionError("La búsqueda no está disponible ahora mismo.") from exc
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("No se pudo completar la búsqueda.") from exc
        return info or {"_type": "playlist", "entries": []}
