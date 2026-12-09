from __future__ import annotations

import shutil
from pathlib import Path
from uuid import UUID

from app.config import Settings
from app.core.exceptions import JobNotFoundError, JobNotReadyError


def parse_job_id(job_id: str) -> str:
    """Accept only UUID job identifiers."""
    try:
        UUID(job_id)
    except (ValueError, TypeError) as exc:
        raise JobNotFoundError("No existe esa descarga.") from exc
    return job_id


def job_dir(settings: Settings, job_id: str) -> Path:
    """Resolved directory for a job under the download root."""
    return (settings.download_dir / parse_job_id(job_id)).resolve()


def remove_job_dir(settings: Settings, job_id: str) -> None:
    """Delete a job directory tree if it exists."""
    dest = settings.download_dir / job_id
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)


def confined_file(settings: Settings, job_id: str, filepath: Path | str) -> Path:
    """Return a file path only if it stays inside the job directory."""
    root = job_dir(settings, job_id)
    path = Path(filepath).resolve()
    if not path.is_file() or not path.is_relative_to(root):
        raise JobNotReadyError("El archivo ya no está disponible.")
    return path
