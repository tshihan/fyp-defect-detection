from threading import Lock

from fastapi import APIRouter, HTTPException

from backend import retrain_job
from backend.schemas.retrain import HistoryRun, Readiness, RetrainJob, StartRetrain
from backend.services import context
from backend.services import retrain as svc

router = APIRouter(tags=["retrain"])
_job_lock = Lock()


@router.get("/retrain/job", response_model=RetrainJob)
def get_job():
    return svc.job_view()


@router.post("/retrain", response_model=RetrainJob)
def start(req: StartRetrain):
    """Start a retrain, or a comparison run (the same training without corrections), in the background."""
    context.domain_spec(req.domain)
    view = svc.readiness_view(req.domain, req.epochs)
    if req.kind == "retrain" and not view["can_retrain"]:
        raise HTTPException(409, view["retrain_hint"])
    if req.kind == "control" and not view["can_compare"]:
        raise HTTPException(409, "The training data can't be prepared, so a comparison run can't start.")
    with _job_lock:
        job = retrain_job.read()
        if job and retrain_job.is_running(job):
            raise HTTPException(409, "A training job is already running.")
        retrain_job.start(req.domain, req.kind, req.epochs)
    return svc.job_view()


@router.post("/retrain/job/stop", response_model=RetrainJob)
def stop():
    with _job_lock:
        job = retrain_job.read()
        if not job or not retrain_job.is_running(job):
            raise HTTPException(409, "No training job is running.")
        retrain_job.stop(job)
    return svc.job_view()


@router.post("/retrain/job/dismiss", response_model=RetrainJob)
def dismiss():
    job = retrain_job.read()
    if job and not retrain_job.is_running(job):
        retrain_job.dismiss(job)
    return svc.job_view()


@router.get("/retrain/{domain}/readiness", response_model=Readiness)
def readiness(domain: str, epochs: int = 30):
    context.domain_spec(domain)
    return svc.readiness_view(domain, epochs)


@router.get("/retrain/{domain}/history", response_model=list[HistoryRun])
def history(domain: str):
    context.domain_spec(domain)
    return svc.history(domain)
