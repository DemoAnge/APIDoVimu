from fastapi import Header, Request

from app.config import Settings
from app.core.exceptions import UnauthorizedError
from app.services.downloader import DownloadRunner
from app.services.extractor import MediaExtractor
from app.services.inspect_cache import InspectCache
from app.services.jobs import JobStore


def get_settings(request: Request) -> Settings:
    """Return process settings from app state."""
    return request.app.state.settings


def get_jobs(request: Request) -> JobStore:
    """Return the in-memory job store."""
    return request.app.state.jobs


def get_extractor(request: Request) -> MediaExtractor:
    """Return the media metadata extractor."""
    return request.app.state.extractor


def get_inspect_cache(request: Request) -> InspectCache:
    """Return the short-lived inspect cache."""
    return request.app.state.inspect_cache


def get_runner(request: Request) -> DownloadRunner:
    """Return the background download runner."""
    return request.app.state.runner


def get_ffmpeg_available(request: Request) -> bool:
    """Whether FFmpeg was detected at startup."""
    return bool(request.app.state.ffmpeg_available)


async def verify_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    """Reject the request when an API key is configured and the header does not match."""
    expected = request.app.state.settings.api_key
    if expected and x_api_key != expected:
        raise UnauthorizedError("API key inválida.")
