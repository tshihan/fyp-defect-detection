from fastapi import APIRouter, HTTPException

from backend import jobs
from backend.schemas.common import JobRef
from backend.schemas.inspect import InspectionRequest, RunDetail, RunSummary, SingleRequest, SingleResult
from backend.services import context, inspect

router = APIRouter(tags=["inspect"])


@router.post("/inspections", response_model=JobRef)
def start_inspection(req: InspectionRequest):
    """Inspect a folder (a job). Its result is {run_id, images, report_url}."""
    context.domain_spec(req.domain)
    folder = context.resolve_input_folder(req.folder)
    if not folder.is_dir():
        raise HTTPException(404, f"Input folder not found: {req.folder}")
    job = jobs.submit("inspection", f"Inspect {req.folder}",
                      lambda j: inspect.run_inspection(req.domain, req.folder, req.conf, req.report, j))
    return {"job_id": job.id}


@router.post("/inspect/single", response_model=SingleResult)
def inspect_single(req: SingleRequest):
    """One image through the detector, for the conveyor. Nothing is saved."""
    context.domain_spec(req.domain)
    return inspect.inspect_single(req.domain, req.folder, req.filename, req.conf)


@router.get("/runs", response_model=list[RunSummary])
def list_runs(domain: str):
    context.domain_spec(domain)
    return inspect.list_runs(domain)


@router.get("/runs/{run}", response_model=RunDetail)
def get_run(run: str):
    return inspect.run_detail(run)


@router.post("/runs/{run}/report", response_model=JobRef)
def build_report(run: str):
    inspect.load_results(run)  # 404 early if the run does not exist
    job = jobs.submit("report", f"Report for {run}", lambda j: inspect.build_report_for_run(run, j))
    return {"job_id": job.id}
