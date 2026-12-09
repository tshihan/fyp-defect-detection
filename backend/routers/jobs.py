from fastapi import APIRouter, HTTPException

from backend import jobs
from backend.schemas.common import Job

router = APIRouter(tags=["jobs"])


@router.get("/jobs/{job_id}", response_model=Job)
def get_job(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Unknown job (the backend may have restarted).")
    return job.to_dict()
