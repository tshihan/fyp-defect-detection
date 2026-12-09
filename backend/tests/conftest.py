"""Shared fixtures. Tests read the real repo data (runs, corrections, registry) but never write to it:
anything that writes is redirected to a temp folder, and Label Studio / retrain processes are mocked."""
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from backend import settings
from backend.dataset_config import OUTPUT_DIR as REAL_OUTPUT_DIR  # the real runs; settings.OUTPUT_DIR is patched per test
from backend.main import app
from backend.services import inspect as inspect_svc


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def _have_runs(domain):
    try:
        return bool(inspect_svc.runs_for_domain(domain))
    except Exception:  # noqa: BLE001
        return False


requires_data = pytest.mark.skipif(not _have_runs("steel"), reason="needs the repo's real inspection runs")


@pytest.fixture
def steel_run():
    """Newest steel run that has a review queue (the one that was sent to Label Studio)."""
    for run_dir, _ in inspect_svc.runs_for_domain("steel"):
        if (run_dir / "review_queue.json").exists():
            return run_dir.name
    pytest.skip("no steel run with a review queue")


@pytest.fixture
def tmp_output(tmp_path, monkeypatch):
    """Point every output location at temp folders, so jobs can write without touching real data."""
    out, reports, audit = tmp_path / "output", tmp_path / "reports", tmp_path / "audit"
    for d in (out, reports, audit):
        d.mkdir()
    monkeypatch.setattr(settings, "OUTPUT_DIR", out)
    monkeypatch.setattr(settings, "INSPECTION_REPORTS_DIR", reports)
    monkeypatch.setattr(settings, "AUDIT_REPORTS_DIR", audit)
    monkeypatch.setitem(settings.FILE_ROOTS, "output", out)
    monkeypatch.setitem(settings.FILE_ROOTS, "reports", reports)
    monkeypatch.setitem(settings.FILE_ROOTS, "audit-reports", audit)
    return out


@pytest.fixture
def copy_run(tmp_output):
    """Copy a real run's results.json into the temp output folder (so review queues can be written)."""
    def _copy(run_id):
        src = REAL_OUTPUT_DIR / run_id
        dst = tmp_output / run_id
        dst.mkdir()
        shutil.copy(src / "results.json", dst / "results.json")
        return dst
    return _copy


def wait_job(client, job_id, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.3)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s")
