from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, StreamingResponse

from app.api.deps import get_jobs, get_settings, verify_api_key
from app.config import Settings
from app.core.exceptions import JobNotFoundError, JobNotReadyError
from app.core.files import confined_file, parse_job_id, remove_job_dir
from app.models.schemas import JobResponse, JobStatus
from app.services.jobs import JobStore

router = APIRouter(
    prefix="/api/v1/jobs",
    tags=["jobs"],
    dependencies=[Depends(verify_api_key)],
)


@router.get("", response_model=list[JobResponse])
def list_jobs(jobs: JobStore = Depends(get_jobs)) -> list[JobResponse]:
    """List recent download jobs, newest first."""
    return [job.to_response() for job in jobs.list_recent()]


@router.get("/{job_id}", response_model=JobResponse)
def get_job(job_id: str, jobs: JobStore = Depends(get_jobs)) -> JobResponse:
    """Return the current status of a download job."""
    job = jobs.get(parse_job_id(job_id))
    if job is None:
        raise JobNotFoundError("No existe esa descarga.")
    return job.to_response()


@router.get("/{job_id}/events")
async def job_events(job_id: str, request: Request, jobs: JobStore = Depends(get_jobs)):
    """Stream job status as Server-Sent Events until the job finishes."""
    job_id = parse_job_id(job_id)
    if jobs.get(job_id) is None:
        raise JobNotFoundError("No existe esa descarga.")

    async def generate():
        terminal = {JobStatus.ready, JobStatus.failed, JobStatus.cancelled}
        while True:
            if await request.is_disconnected():
                break
            job = jobs.get(job_id)
            if job is None:
                break
            payload = job.to_response().model_dump(mode="json")
            yield f"data: {json.dumps(payload)}\n\n"
            if job.status in terminal:
                break
            await asyncio.sleep(0.4)

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.get("/{job_id}/file")
def download_file(
    job_id: str,
    jobs: JobStore = Depends(get_jobs),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Send the finished file if the job is ready."""
    job_id = parse_job_id(job_id)
    job = jobs.get(job_id)
    if job is None:
        raise JobNotFoundError("No existe esa descarga.")
    if job.status != JobStatus.ready or job.filepath is None:
        raise JobNotReadyError("La descarga todavía no está lista.")
    path = confined_file(settings, job_id, job.filepath)
    return FileResponse(
        path=path,
        filename=job.filename or path.name,
        media_type=job.mime or "application/octet-stream",
        content_disposition_type="attachment",
    )


@router.delete("/{job_id}", status_code=204)
def cancel_job(
    job_id: str,
    jobs: JobStore = Depends(get_jobs),
    settings: Settings = Depends(get_settings),
) -> None:
    """Cancel a job and delete its files when they are no longer in use."""
    job_id = parse_job_id(job_id)
    job = jobs.get(job_id)
    if job is None:
        raise JobNotFoundError("No existe esa descarga.")
    in_progress = job.status in {JobStatus.downloading, JobStatus.processing}
    jobs.cancel(job_id)
    if not in_progress:
        remove_job_dir(settings, job_id)
