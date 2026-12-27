from fastapi import APIRouter, HTTPException

from backend import jobs
from backend.schemas.common import JobRef
from backend.schemas.review import (
    Corrections,
    QueueParams,
    QueuePreview,
    ReviewDefaults,
    ReviewProgress,
    RunOption,
    SendRequest,
)
from backend.services import context, labelstudio, review

router = APIRouter(tags=["review"])


@router.get("/review/defaults", response_model=ReviewDefaults)
def defaults():
    return review.defaults()


@router.get("/review/{domain}/runs", response_model=list[RunOption])
def runs(domain: str):
    context.domain_spec(domain)
    return review.run_options(domain)


@router.post("/runs/{run}/review-queue/preview", response_model=QueuePreview)
def preview(run: str, domain: str, p: QueueParams):
    context.domain_spec(domain)
    return review.queue_preview(domain, run, p.review_min, p.accept_min, p.spot_check, p.seed, p.manual)


@router.post("/runs/{run}/review-queue/send", response_model=JobRef)
def send(run: str, domain: str, p: SendRequest):
    """Write the run's review queue and upload it to Label Studio (a job). Result: {ok, log, sent}."""
    context.domain_spec(domain)
    if not labelstudio.is_online():
        raise HTTPException(409, "Label Studio is offline. Start it with ./start_all.sh.")
    if p.review_min >= p.accept_min:
        raise HTTPException(400, "The lower end of the doubtful range must be below the upper end.")
    job = jobs.submit("review-send", f"Send {run} to Label Studio",
                      lambda j: review.send_to_label_studio(domain, run, p.review_min, p.accept_min, p.spot_check,
                                                            p.seed, p.manual, p.excluded, j))
    return {"job_id": job.id}


@router.get("/review/{domain}/progress", response_model=ReviewProgress)
def progress(domain: str, run: str | None = None):
    context.domain_spec(domain)
    return labelstudio.progress(domain, run)


@router.post("/review/{domain}/collect", response_model=JobRef)
def collect(domain: str, run: str | None = None):
    """Download submitted reviews as YOLO corrections (a job). Result: {ok, log}."""
    context.domain_spec(domain)
    if not labelstudio.is_online():
        raise HTTPException(409, "Label Studio is offline. Start it with ./start_all.sh.")
    job = jobs.submit("review-collect", f"Collect {domain} corrections",
                      lambda j: review.collect_corrections(domain, j, run))
    return {"job_id": job.id}


@router.get("/review/{domain}/corrections", response_model=Corrections | None)
def corrections(domain: str, run: str | None = None):
    context.domain_spec(domain)
    return review.latest_corrections(domain, run)
