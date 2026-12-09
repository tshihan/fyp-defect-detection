"""In-memory registry for the short background jobs (inspection, report building, Label Studio send and
collect). Their results are files on disk, so losing the registry on a restart loses nothing but the
progress display. The long retrain job is separate (retrain_job.py) and survives restarts."""
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Callable

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job")
_jobs: dict[str, "Job"] = {}
_lock = threading.Lock()
MAX_KEPT = 100


class Job:
    def __init__(self, kind: str, title: str):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.title = title
        self.status = "queued"          # queued | running | done | failed
        self.progress: float | None = None  # 0..1, None if unknown
        self.message = ""
        self.log = ""
        self.result: Any = None
        self.error: str | None = None
        self.created_at = datetime.now().isoformat(timespec="seconds")

    def update(self, progress: float | None = None, message: str | None = None) -> None:
        if progress is not None:
            self.progress = max(0.0, min(1.0, progress))
        if message is not None:
            self.message = message

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title, "status": self.status,
                "progress": self.progress, "message": self.message, "log": self.log,
                "result": self.result, "error": self.error, "created_at": self.created_at}


def submit(kind: str, title: str, fn: Callable[[Job], Any]) -> Job:
    """Run fn(job) on a worker thread; its return value becomes job.result."""
    job = Job(kind, title)
    with _lock:
        _jobs[job.id] = job
        for old in list(_jobs)[:-MAX_KEPT]:
            if _jobs[old].status in ("done", "failed"):
                del _jobs[old]

    def run():
        job.status = "running"
        try:
            job.result = fn(job)
            job.progress = 1.0
            job.status = "done"
        except Exception as exc:  # noqa: BLE001 - reported to the user through the job
            job.error = f"{type(exc).__name__}: {exc}"
            job.log = traceback.format_exc()
            job.status = "failed"

    _pool.submit(run)
    return job


def get(job_id: str) -> Job | None:
    return _jobs.get(job_id)
