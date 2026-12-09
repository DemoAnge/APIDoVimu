from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path
from typing import Protocol

import yt_dlp

from app.config import Settings
from app.core.exceptions import CancelledByUser, DownloadFailedError, MediaTooLargeError
from app.core.urls import candidate_media_urls
from app.models.schemas import JobStatus
from app.services.extractor import extraction_message
from app.services.jobs import Job, JobStore
from app.services.lyrics import enrich_lyrics
from app.services.quality import MEDIA_EXTS, build_ydl_plan, mime_for_path, parse_quality_id
from app.services.tags import collect_tags, embed_tags, pretty_filename, resolve_cover
from app.services.ydl import base_ydl_opts

logger = logging.getLogger(__name__)


def is_skippable_caption_error(message: object) -> bool:
    """True when yt-dlp failed only on captions (missing, 429, or download error)."""
    text = str(message).lower()
    return "subtitle" in text or "captions" in text


class _CaptionLogger:
    """Keep media logs, and downgrade caption 429/missing errors to info."""

    def debug(self, msg):
        """Forward yt-dlp debug lines."""
        logger.debug("%s", msg)

    def info(self, msg):
        """Keep yt-dlp info off the default log level."""
        logger.debug("%s", msg)

    def warning(self, msg):
        """Downgrade caption warnings so a missing VTT is not a failed job."""
        if is_skippable_caption_error(msg):
            logger.info("subtítulos omitidos")
            return
        logger.warning("%s", msg)

    def error(self, msg):
        """Log caption failures as info so a 429 does not look like a failed download."""
        if is_skippable_caption_error(msg):
            logger.info("subtítulos omitidos")
            return
        logger.error("%s", msg)


class MediaDownloader(Protocol):
    def download(self, job: Job, dest_dir: Path) -> Path: ...


class YtDlpDownloader:
    def __init__(self, settings: Settings, jobs: JobStore, ffmpeg: bool) -> None:
        """Bind settings and the job store used by yt-dlp progress hooks."""
        self._settings = settings
        self._jobs = jobs
        self._ffmpeg = ffmpeg

    def download(self, job: Job, dest_dir: Path) -> Path:
        """Download media for a job into dest_dir and embed tags when possible."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        selector, postprocessors, merge_format = build_ydl_plan(job.quality_id, self._ffmpeg)

        def hook(data: dict) -> None:
            current = self._jobs.get(job.id)
            if current is None or current.cancelled:
                raise CancelledByUser()
            status = data.get("status")
            if status == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                done = data.get("downloaded_bytes") or 0
                if total and total > self._settings.max_file_bytes:
                    raise MediaTooLargeError("El archivo supera el tamaño máximo permitido.")
                percent = min(99.0, (done / total) * 100) if total else 0.0
                eta = data.get("eta")
                self._jobs.update(
                    job.id,
                    status=JobStatus.downloading,
                    progress=percent,
                    speed_bytes=data.get("speed"),
                    eta_seconds=int(eta) if eta is not None else None,
                )
            elif status == "finished":
                self._jobs.update(
                    job.id,
                    status=JobStatus.processing,
                    progress=99.0,
                    speed_bytes=None,
                    eta_seconds=None,
                )

        opts = base_ydl_opts(self._settings)
        opts.update(
            {
                "format": selector,
                "outtmpl": str(dest_dir / "%(title).80s.%(ext)s"),
                "windowsfilenames": True,
                "overwrites": True,
                "retries": 3,
                "fragment_retries": 3,
                "concurrent_fragment_downloads": 8,
                "progress_hooks": [hook],
                "noplaylist": True,
                "format_sort": ["res", "fps", "vcodec:h264", "acodec:aac", "br"],
                "logger": _CaptionLogger(),
            }
        )
        ffmpeg = bool(opts.get("ffmpeg_location")) or self._ffmpeg
        if merge_format:
            opts["merge_output_format"] = merge_format
        extras = list(postprocessors or [])
        parsed = parse_quality_id(job.quality_id)
        is_audio = parsed.kind == "audio"
        if ffmpeg:
            opts["writethumbnail"] = True
            extras.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg"})
            extras.append({"key": "FFmpegMetadata", "add_metadata": True})
        if extras:
            opts["postprocessors"] = extras

        info: dict = {}
        last_error: BaseException | None = None
        for url in candidate_media_urls(job.url):
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=True) or {}
                last_error = None
                break
            except CancelledByUser:
                raise
            except MediaTooLargeError:
                raise
            except yt_dlp.utils.DownloadError as exc:
                if is_skippable_caption_error(exc) and _pick_output_file(dest_dir) is not None:
                    logger.info("subtítulos omitidos, se conserva el archivo job=%s", job.id)
                    last_error = None
                    break
                if _pick_output_file(dest_dir) is not None:
                    logger.warning("yt-dlp falló en postproceso, se conserva el archivo job=%s", job.id)
                    last_error = None
                    break
                last_error = exc
            except Exception as exc:  # noqa: BLE001
                logger.exception("download crashed job=%s", job.id)
                last_error = exc
        if last_error is not None:
            logger.warning("download failed job=%s", job.id)
            raise DownloadFailedError(extraction_message(last_error, job.url)) from last_error

        path = _pick_output_file(dest_dir)
        if path is None:
            raise DownloadFailedError("La descarga terminó pero no se encontró el archivo.")
        tags = collect_tags(info)
        tags.lyrics = enrich_lyrics(
            tags.lyrics,
            info,
            dest_dir,
            title=tags.title,
            artist=tags.artist,
            album=tags.album,
            duration=tags.duration_seconds,
            catalog=is_audio,
        )
        if is_audio and not tags.lyrics:
            logger.warning("sin letra job=%s", job.id)
        cover = resolve_cover(info, dest_dir)
        if cover is None:
            logger.warning("sin portada job=%s", job.id)
        embedded = False
        try:
            embedded = embed_tags(path, tags, cover)
        except Exception:
            logger.exception("no se pudieron incrustar metadatos job=%s", job.id)
            if cover is not None:
                try:
                    embedded = embed_tags(path, tags, None)
                except Exception:
                    logger.exception("tampoco se pudieron incrustar tags de texto job=%s", job.id)
        path = _rename_pretty(path, tags)
        self._jobs.update(
            job.id,
            title=tags.title or info.get("title"),
            metadata=tags.to_schema(embedded=embedded),
        )
        return path


def _pick_output_file(dest_dir: Path) -> Path | None:
    """Pick the largest finished media file in the job directory."""
    files = [
        path
        for path in dest_dir.iterdir()
        if path.is_file() and path.suffix.lower() in MEDIA_EXTS and not path.name.endswith(".part")
    ]
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_size)


def _rename_pretty(path: Path, tags) -> Path:
    """Rename the file to a sanitized Artist - Title name."""
    target = path.with_name(pretty_filename(tags, path.suffix))
    if target == path:
        return path
    if target.exists():
        target = target.with_stem(f"{target.stem} {path.stem[-8:]}")
    try:
        return path.replace(target)
    except OSError:
        logger.warning("no se pudo renombrar %s", path.name)
        return path


class DownloadRunner:
    def __init__(
        self,
        settings: Settings,
        jobs: JobStore,
        downloader: MediaDownloader,
        semaphore: asyncio.Semaphore,
    ) -> None:
        """Hold the download worker pool and in-flight asyncio tasks."""
        self._settings = settings
        self._jobs = jobs
        self._downloader = downloader
        self._semaphore = semaphore
        self.tasks: set[asyncio.Task] = set()

    def spawn(self, job: Job) -> None:
        """Start a background task for this job."""
        task = asyncio.create_task(self._run(job), name=f"download-{job.id}")
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def shutdown(self) -> None:
        """Cancel in-flight download tasks and wait for them to stop."""
        pending = list(self.tasks)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    def _cleanup_dir(self, dest_dir: Path) -> None:
        """Delete a job directory after cancel or failure."""
        if dest_dir.exists():
            shutil.rmtree(dest_dir, ignore_errors=True)

    def _fail(self, job_id: str, dest_dir: Path, error: str) -> None:
        """Mark a job failed and remove its files."""
        self._cleanup_dir(dest_dir)
        self._jobs.update(job_id, status=JobStatus.failed, error=error, progress=0)

    async def _run(self, job: Job) -> None:
        """Download under the concurrency semaphore and update job status."""
        dest_dir = self._settings.download_dir / job.id
        async with self._semaphore:
            current = self._jobs.get(job.id)
            if current is None or current.cancelled:
                self._jobs.update(job.id, status=JobStatus.cancelled)
                self._cleanup_dir(dest_dir)
                return
            self._jobs.update(job.id, status=JobStatus.downloading)
            try:
                path = await asyncio.to_thread(self._downloader.download, job, dest_dir)
            except CancelledByUser:
                self._jobs.update(job.id, status=JobStatus.cancelled, error="Cancelado")
                self._cleanup_dir(dest_dir)
                return
            except MediaTooLargeError as exc:
                self._fail(job.id, dest_dir, exc.message)
                return
            except DownloadFailedError as exc:
                self._fail(job.id, dest_dir, exc.message)
                return
            except Exception:  # noqa: BLE001
                logger.exception("job failed id=%s", job.id)
                self._fail(job.id, dest_dir, "Error inesperado durante la descarga.")
                return

            current = self._jobs.get(job.id)
            if current is None or current.cancelled:
                self._jobs.update(job.id, status=JobStatus.cancelled, error="Cancelado")
                self._cleanup_dir(dest_dir)
                return

            size = path.stat().st_size if path.exists() else None
            if size and size > self._settings.max_file_bytes:
                self._fail(job.id, dest_dir, "El archivo supera el tamaño máximo permitido.")
                return
            self._jobs.update(
                job.id,
                status=JobStatus.ready,
                progress=100.0,
                filepath=path,
                filename=path.name,
                mime=mime_for_path(path),
                filesize_bytes=size,
                speed_bytes=None,
                eta_seconds=None,
            )
