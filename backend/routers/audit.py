from fastapi import APIRouter, HTTPException, Response

from backend import jobs
from backend.schemas.audit import (
    BatchDetail,
    BatchListItem,
    HistoryDetail,
    HistoryListItem,
    ImageDetail,
    Quality,
    ReportFile,
)
from backend.schemas.common import JobRef
from backend.services import context, history, quality, record, reports

router = APIRouter(prefix="/audit", tags=["audit"])


def _download(text: str, filename: str, media_type: str) -> Response:
    return Response(text, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ── Reports (declared first: /audit/reports must not be read as a {domain}) ─────
@router.get("/reports", response_model=list[ReportFile])
def list_reports():
    return reports.list_reports()


@router.post("/reports", response_model=JobRef)
def generate_report():
    """Build the PDF audit report (a job). Result: {report: {name, size_kb, url}}."""
    job = jobs.submit("audit-report", "Audit report", lambda j: reports.generate_pdf(j))
    return {"job_id": job.id}


@router.get("/exports.zip")
def exports_zip():
    data, _ = reports.tables_zip()
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="audit_tables.zip"'})


# ── AI quality ──────────────────────────────────────────────────────────────────
@router.get("/{domain}/quality", response_model=Quality)
def get_quality(domain: str):
    context.domain_spec(domain)
    return quality.view(domain)


# ── Inspection history ──────────────────────────────────────────────────────────
@router.get("/{domain}/history", response_model=list[HistoryListItem])
def history_list(domain: str):
    context.domain_spec(domain)
    return history.list_runs(domain)


@router.get("/{domain}/history/{run}", response_model=HistoryDetail)
def history_detail(domain: str, run: str):
    context.domain_spec(domain)
    try:
        return history.run_detail(domain, run)
    except FileNotFoundError as e:
        raise HTTPException(404, f"No inspection {run} for {domain}") from e


@router.get("/{domain}/history/{run}/csv")
def history_csv(domain: str, run: str):
    context.domain_spec(domain)
    return _download(history.download_csv(domain, run), f"inspection_{run}.csv", "text/csv")


@router.get("/{domain}/history/{run}/boxes.json")
def history_boxes(domain: str, run: str):
    context.domain_spec(domain)
    return _download(history.download_boxes(domain, run), f"inspection_{run}_boxes.json", "application/json")


# ── Human review record ─────────────────────────────────────────────────────────
@router.get("/{domain}/reviews", response_model=list[BatchListItem])
def reviews_list(domain: str):
    context.domain_spec(domain)
    return record.list_batches(domain)


@router.get("/{domain}/reviews/{export}", response_model=BatchDetail)
def reviews_detail(domain: str, export: str):
    context.domain_spec(domain)
    try:
        return record.batch_detail(domain, export)
    except FileNotFoundError as e:
        raise HTTPException(404, f"No review batch {export} for {domain}") from e


@router.get("/{domain}/reviews/{export}/images/{image}", response_model=ImageDetail)
def reviews_image(domain: str, export: str, image: str):
    context.domain_spec(domain)
    try:
        return record.image_detail(domain, export, image)
    except FileNotFoundError as e:
        raise HTTPException(404, f"No reviewed image {image} in {export}") from e


@router.get("/{domain}/reviews/{export}/csv")
def reviews_csv(domain: str, export: str):
    context.domain_spec(domain)
    return _download(record.download_csv(domain, export), f"reviews_{export}.csv", "text/csv")
