"""Paths and ports, resolved once. The data folders and everything per product (classes, models, folders)
come from dataset_config.py; this file only adds what the web app itself needs."""
from backend.dataset_config import (
    AUDIT_REPORTS_DIR,
    CORRECTIONS_DIR,
    ENV_FILE,
    INPUT_IMAGES_DIR,
    INSPECTION_REPORTS_DIR,
    OUTPUT_DIR,
    REGISTRY_PATH,
    RETRAIN_RUNS_DIR,
)
from backend.dataset_config import REPO_ROOT as ROOT

UPLOADS_DIR = INPUT_IMAGES_DIR / "uploads"

LS_PYTHON = ROOT / ".venv-labelstudio" / "bin" / "python"
LS_ENV = ENV_FILE
RETRAIN_JOB = RETRAIN_RUNS_DIR / "job.json"

FRONTEND_DIST = ROOT / "frontend" / "dist"

# URL prefix -> folder, served read-only under /files/<prefix>/...
FILE_ROOTS = {
    "input": INPUT_IMAGES_DIR,
    "output": OUTPUT_DIR,
    "corrections": CORRECTIONS_DIR,
    "reports": INSPECTION_REPORTS_DIR,
    "audit-reports": AUDIT_REPORTS_DIR,
}

__all__ = [
    "AUDIT_REPORTS_DIR", "CORRECTIONS_DIR", "FILE_ROOTS", "FRONTEND_DIST", "INPUT_IMAGES_DIR",
    "INSPECTION_REPORTS_DIR", "LS_ENV", "LS_PYTHON", "OUTPUT_DIR", "REGISTRY_PATH", "RETRAIN_JOB",
    "RETRAIN_RUNS_DIR", "ROOT", "UPLOADS_DIR",
]
