"""Audit reports: the PDF, every table as a ZIP of CSV/JSON files, and the list of earlier reports."""
import io
import zipfile
from pathlib import Path

from backend import settings
from backend.services import context


def _entry(p: Path) -> dict:
    return {"name": p.name, "size_kb": round(p.stat().st_size / 1024), "url": context.file_url(p),
            "modified": p.stat().st_mtime}


def list_reports(limit: int = 10) -> list[dict]:
    d = settings.AUDIT_REPORTS_DIR
    previous = sorted(d.glob("audit_report_*.pdf"), reverse=True) if d.exists() else []
    return [_entry(p) for p in previous[:limit]]


def generate_pdf(job=None) -> dict:
    from backend.audit.generate_audit_report import generate_audit_report  # matplotlib + fpdf2

    if job:
        job.update(0.2, "Building the report…")
    path = Path(generate_audit_report())
    return {"report": _entry(path)}


def tables_zip() -> tuple[bytes, Path]:
    """Export every audit table (also written to data/audit_exports/<timestamp>/) and zip them."""
    from backend.audit.export_audit import export_all

    out_dir, files = export_all()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue(), out_dir
