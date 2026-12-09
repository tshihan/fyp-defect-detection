"""Paths and ports, resolved once. Everything per product (classes, models, folders) comes from
module2/dataset_config.py; this file only adds what the web app itself needs."""
from pathlib import Path

from dataset_config import (  # noqa: E402
    CORRECTIONS_DIR,
    INPUT_IMAGES_DIR,
    REGISTRY_PATH,
    RETRAIN_RUNS_DIR,
)

import backend  # noqa: F401  (puts module1/2/3 on sys.path)

ROOT = Path(__file__).resolve().parents[1]
MODULE1 = ROOT / "module1"
MODULE2 = ROOT / "module2"
MODULE3 = ROOT / "module3"

OUTPUT_DIR = MODULE1 / "output_images"
INSPECTION_REPORTS_DIR = MODULE1 / "reports"
AUDIT_REPORTS_DIR = MODULE3 / "reports"
UPLOADS_DIR = INPUT_IMAGES_DIR / "uploads"

LS_PYTHON = ROOT / ".venv-labelstudio" / "bin" / "python"
LS_ENV = MODULE2 / ".env"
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
    "INSPECTION_REPORTS_DIR", "LS_ENV", "LS_PYTHON", "MODULE1", "MODULE2", "MODULE3", "OUTPUT_DIR",
    "REGISTRY_PATH", "RETRAIN_JOB", "RETRAIN_RUNS_DIR", "ROOT", "UPLOADS_DIR",
]
