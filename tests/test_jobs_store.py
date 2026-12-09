from app.models.schemas import JobStatus
from app.services.jobs import JobStore


def test_expired_ignores_active_jobs():
    store = JobStore()
    job = store.create("https://example.com/a", "video:best")
    job.updated_at = 0
    assert store.expired(ttl_seconds=1) == []
    store.update(job.id, status=JobStatus.ready)
    job.updated_at = 0
    expired = store.expired(ttl_seconds=1)
    assert [item.id for item in expired] == [job.id]


def test_stuck_returns_old_active_jobs():
    store = JobStore()
    job = store.create("https://example.com/a", "audio:best")
    job.created_at = 0
    stuck = store.stuck(max_runtime_seconds=1)
    assert [item.id for item in stuck] == [job.id]
    store.update(job.id, status=JobStatus.ready)
    assert store.stuck(max_runtime_seconds=1) == []


def test_cancel_marks_status():
    store = JobStore()
    job = store.create("https://example.com/a", "video:360")
    store.cancel(job.id)
    current = store.get(job.id)
    assert current is not None
    assert current.cancelled is True
    assert current.status == JobStatus.cancelled
