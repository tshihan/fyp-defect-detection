"""Products (PCB / Steel), their current model and benchmark, and the input folders.

The registry is read on every call (it is small), so a model promoted by a retrain shows up without a
restart. The old Streamlit app read it once at import time.
"""
from pathlib import Path

from dataset_config import DATASETS, IMAGE_EXT, INPUT_IMAGES_DIR, current_model
from retrain import load_registry  # ultralytics is only imported when training

from backend import settings

DEFAULT_SUGGESTED_CONF = 0.50


def domain_spec(domain: str) -> dict:
    if domain not in DATASETS:
        raise KeyError(domain)
    return DATASETS[domain]


def model_path(domain: str) -> Path:
    return current_model(domain)


def current_version(domain: str) -> dict:
    entry = load_registry()[domain]
    return next(v for v in entry["versions"] if v["file"] == entry["current"])


def benchmark(domain: str) -> dict | None:
    """Benchmark stored for the current model file (module1/benchmark_model.py), if any."""
    return current_version(domain).get("benchmark")


def suggested_conf(domain: str) -> float:
    bench = benchmark(domain)
    return bench["threshold"]["conf_slider"] if bench else DEFAULT_SUGGESTED_CONF


def _speed(bench: dict | None) -> dict | None:
    if not bench or not bench.get("pipeline"):
        return None
    pipe, lat = bench["pipeline"], bench["latency"]
    verdict = ("within" if pipe["passed"] else "over") if pipe["complete"] else "incomplete vs"
    return {
        "seconds_per_image": round(pipe["total_median_ms"] / 1000, 2),
        "budget_s": pipe["total_budget_s"],
        "verdict": verdict,
        "passed": bool(pipe["passed"]),
        "complete": bool(pipe["complete"]),
        "images": pipe["images"],
        "machine": lat["machine"],
        "measured_at": bench["measured_at"][:10],
        "pdf_report_images": pipe["pdf_report_images"],
        "pdf_report_s": pipe["pdf_report_s"],
        "stages": [
            {"stage": s["stage"], "measured": bool(s["measured"]), "median_ms": s.get("median_ms"),
             "budget_s": s.get("budget_s")}
            for s in pipe["stages"]
        ],
    }


def product(domain: str) -> dict:
    spec = domain_spec(domain)
    ver = current_version(domain)
    return {
        "domain": domain,
        "label": spec["label"],
        "short": spec["short"],
        "classes": list(spec["names"]),
        "grayscale": bool(spec["grayscale"]),
        "ls_title": spec["ls_title"],
        "model_file": ver["file"],
        "model_version": ver["version"],
        "suggested_conf": suggested_conf(domain),
        "speed": _speed(ver.get("benchmark")),
    }


def products() -> list[dict]:
    return [product(d) for d in DATASETS]


# ── Input folders ───────────────────────────────────────────────────────────────
def count_images(folder: Path) -> int:
    return sum(p.suffix.lower() in IMAGE_EXT for p in folder.iterdir()) if folder.is_dir() else 0


def input_folders(domain: str) -> list[dict]:
    """Folders in module1/input_images/ for this product: <domain>, <domain>_pool, <domain>_<anything>."""
    folders = sorted(
        p for p in INPUT_IMAGES_DIR.iterdir()
        if p.is_dir() and (p.name == domain or p.name.startswith(domain + "_"))
    ) if INPUT_IMAGES_DIR.exists() else []
    if not folders:
        folders = [INPUT_IMAGES_DIR / domain]
    return [{"name": p.name, "images": count_images(p)} for p in folders]


def resolve_input_folder(name: str) -> Path:
    """A folder name relative to module1/input_images/ (e.g. 'steel_pool' or 'uploads/steel_2026-..').
    Refuses anything that climbs out of it."""
    root = INPUT_IMAGES_DIR.resolve()
    folder = (root / name).resolve()
    if folder != root and root not in folder.parents:
        raise ValueError(f"folder outside the input images directory: {name}")
    return folder


def folder_images(name: str) -> list[str]:
    folder = resolve_input_folder(name)
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT)


# ── Files → URLs ────────────────────────────────────────────────────────────────
def file_url(path: str | Path | None) -> str | None:
    """URL under /files for a path inside one of the served folders, else None."""
    from urllib.parse import quote
    if not path:
        return None
    p = Path(path).resolve()
    for prefix, root in settings.FILE_ROOTS.items():
        root = root.resolve()
        if root in p.parents:
            return f"/files/{prefix}/" + quote(p.relative_to(root).as_posix())
    return None
