from __future__ import annotations

from typing import Protocol

import yt_dlp

from app.config import Settings
from app.core.exceptions import ExtractionError
from app.core.urls import hostname_of
from app.services.ydl import base_ydl_opts


class MediaExtractor(Protocol):
    def inspect(self, url: str, playlist: bool = False) -> dict: ...
    def search(self, query: str, limit: int = 10) -> dict: ...


class YtDlpExtractor:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def inspect(self, url: str, playlist: bool = False) -> dict:
        """Extract metadata for a media URL without downloading it."""
        opts = base_ydl_opts(self._settings, skip_download=True)
        opts["noplaylist"] = not playlist
        if playlist:
            opts["extract_flat"] = "in_playlist"
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise ExtractionError(
                f"No se pudo leer este enlace ({hostname_of(url)})."
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("No se pudo extraer información de este enlace.") from exc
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
