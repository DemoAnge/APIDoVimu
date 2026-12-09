from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.errors import register_exception_handlers
from app.api.router import register_routes
from app.config import Settings, get_settings
from app.core.files import remove_job_dir
from app.services.downloader import DownloadRunner, YtDlpDownloader
from app.services.extractor import YtDlpExtractor
from app.services.ffmpeg import ffmpeg_available
from app.services.inspect_cache import InspectCache
from app.services.jobs import JobStore

logger = logging.getLogger("dovimu")


def _configure_logging(debug: bool) -> None:
    """Configure root logging once at process start."""
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s [%(threadName)s] %(message)s",
        force=True,
    )


async def _cleanup_loop(app: FastAPI) -> None:
    """Drop expired terminal jobs and stuck active jobs, then delete their files."""
    settings: Settings = app.state.settings
    jobs: JobStore = app.state.jobs
    try:
        while True:
            await asyncio.sleep(60)
            doomed = jobs.expired(settings.job_ttl_seconds) + jobs.stuck(settings.job_max_runtime_seconds)
            seen: set[str] = set()
            for job in doomed:
                if job.id in seen:
                    continue
                seen.add(job.id)
                remove_job_dir(settings, job.id)
                jobs.pop(job.id)
                logger.info("reaped job id=%s status=%s", job.id, job.status)
    except asyncio.CancelledError:
        return


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create shared services on startup and stop background tasks on shutdown."""
    settings = get_settings()
    _configure_logging(settings.app_debug)
    settings.download_dir.mkdir(parents=True, exist_ok=True)
    jobs = JobStore()
    inspect_cache = InspectCache()
    has_ffmpeg = ffmpeg_available(settings)
    extractor = YtDlpExtractor(settings)
    downloader = YtDlpDownloader(settings, jobs, has_ffmpeg)
    semaphore = asyncio.Semaphore(settings.max_concurrent_downloads)
    runner = DownloadRunner(settings, jobs, downloader, semaphore)

    app.state.settings = settings
    app.state.jobs = jobs
    app.state.inspect_cache = inspect_cache
    app.state.extractor = extractor
    app.state.downloader = downloader
    app.state.runner = runner
    app.state.ffmpeg_available = has_ffmpeg
    app.state.cleanup_task = asyncio.create_task(_cleanup_loop(app), name="job-reaper")

    if not has_ffmpeg:
        logger.warning(
            "FFmpeg no está en PATH. Solo se ofrecerán videos progresivos (audio+video juntos) "
            "y audio original. Instala FFmpeg para 720p/1080p unidos y MP3."
        )
    logger.info("DoVimu API %s lista (ffmpeg=%s)", __version__, has_ffmpeg)
    try:
        yield
    finally:
        app.state.cleanup_task.cancel()
        await asyncio.gather(app.state.cleanup_task, return_exceptions=True)
        await runner.shutdown()


def create_app() -> FastAPI:
    """Build the FastAPI application with CORS, routes, and error handlers."""
    settings = get_settings()
    application = FastAPI(
        title="DoVimu API",
        description="API para inspeccionar y descargar video o audio desde un enlace, con varias calidades.",
        version=__version__,
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_routes(application)
    register_exception_handlers(application)

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        """Echo X-Request-ID or assign a short id to every response."""
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @application.get("/")
    def root() -> dict:
        """Return API name, version, and discovery links."""
        return {
            "name": "DoVimu API",
            "version": __version__,
            "docs": "/docs",
            "health": "/health",
        }

    return application


app = create_app()
