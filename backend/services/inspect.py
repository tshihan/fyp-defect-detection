"""Inspection as a service: batch inspection, single-image inspection (conveyor), uploads, saved runs and
the PDF inspection report."""
import json
import shutil
from datetime import datetime
from pathlib import Path
from unicodedata import normalize

from backend import model_cache, settings
from backend.dataset_config import DATASETS, IMAGE_EXT, domain_of, needs_grayscale, parse_data_timestamp
from backend.services import context

REPORT_NAME = "inspection_report.pdf"  # copy kept next to a run's results, so the run page can link it


# ── Uploads ─────────────────────────────────────────────────────────────────────
def save_uploads(domain: str, files: list[tuple[str, bytes]]) -> str:
    """Write uploaded images to input_images/uploads/<domain>_<timestamp>/ and return that folder's name
    (relative to input_images/, as the other endpoints expect). Kept so Label Studio can still serve them."""
    import cv2
    import numpy as np

    images = [(Path(name).name, data) for name, data in files if Path(name).suffix.lower() in IMAGE_EXT]
    if not images:
        raise ValueError("No supported images in the upload (jpg, jpeg, png, bmp, tif, tiff).")
    for name, data in images:
        try:
            decoded = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR) if data else None
        except cv2.error:
            decoded = None
        if decoded is None:
            raise ValueError(f"Could not read image {name}. Remove or replace it and try again.")

    base = f"{domain}_{datetime.now():%Y-%m-%d_%H%M%S}"
    folder, n = settings.UPLOADS_DIR / base, 1
    while True:
        try:
            folder.mkdir(parents=True)
            break
        except FileExistsError:
            n += 1
            folder = settings.UPLOADS_DIR / f"{base}_{n}"
    seen = set()
    for name, data in images:
        original = Path(name)
        number = 1
        while normalize("NFC", name).casefold() in seen:
            number += 1
            name = f"{original.stem}_{number}{original.suffix}"
        (folder / name).write_bytes(data)
        seen.add(normalize("NFC", name).casefold())
    return folder.relative_to(settings.INPUT_IMAGES_DIR).as_posix()


# ── Batch inspection ────────────────────────────────────────────────────────────
def run_inspection(domain: str, folder: str, conf: float, report: bool, job=None) -> dict:
    """Inspect every image in a folder with the product's current model; optionally write the PDF report.
    Returns {run_id, images, report_url}."""
    from backend.inference.predict_batch_images import predict_batch  # imports ultralytics

    input_dir = context.resolve_input_folder(folder)
    if not input_dir.is_dir():
        raise ValueError(f"Input folder not found: {folder}")
    model_file = context.model_path(domain)
    steps = 2 if report else 1

    def on_progress(done, total, name):
        if job:
            job.update(done / total / steps, f"Inspecting {done} of {total}: {name}")

    if job:
        job.update(0.0, "Loading the model…")
    with model_cache.inference_lock:
        results = predict_batch(str(model_file), str(input_dir), conf, str(settings.OUTPUT_DIR),
                                progress=on_progress, model=model_cache.get_model(model_file))
    if not results:
        raise ValueError("No images found in the selected input folder.")
    run_id = Path(results[0]["output_path"]).parent.name

    report_url = None
    if report:
        if job:
            job.update(0.5, "Writing the PDF report…")
        report_url = _build_report(run_id, results, input_dir, model_file.stem)
    return {"run_id": run_id, "images": len(results), "report_url": report_url}


def _build_report(run_id: str, results: list[dict], input_dir: Path, model_stem: str) -> str | None:
    from backend.inference.generate_report import generate_report

    path = Path(generate_report(results, str(input_dir), str(settings.INSPECTION_REPORTS_DIR), model_stem))
    shutil.copyfile(path, settings.OUTPUT_DIR / run_id / REPORT_NAME)
    return context.file_url(settings.OUTPUT_DIR / run_id / REPORT_NAME)


def build_report_for_run(run_id: str, job=None) -> dict:
    """Write (or rewrite) the PDF report of a saved run."""
    results = load_results(run_id)
    if job:
        job.update(0.2, "Writing the PDF report…")
    input_dir = Path(results[0]["image_path"]).parent if results[0].get("image_path") else settings.INPUT_IMAGES_DIR
    stem = Path(results[0].get("model") or "model").stem
    return {"run_id": run_id, "report_url": _build_report(run_id, results, input_dir, stem)}


# ── Single image (conveyor) ─────────────────────────────────────────────────────
def inspect_single(domain: str, folder: str, filename: str, conf: float) -> dict:
    """One image through the detector, nothing written to disk. The frontend loops over a folder at the
    conveyor speed and calls this per image."""
    import cv2

    path = context.resolve_input_folder(folder) / Path(filename).name
    if not path.is_file():
        raise FileNotFoundError(filename)
    model_file = context.model_path(domain)
    img = cv2.imread(str(path))
    if img is None:
        raise ValueError(f"Could not read {filename}")
    if needs_grayscale(model_file):
        img_for_model = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    else:
        img_for_model = img
    model = model_cache.get_model(model_file)
    with model_cache.inference_lock:
        result = model.predict(img_for_model, conf=conf, save=False, verbose=False)[0]
    height, width = img.shape[:2]
    return {
        "filename": path.name,
        "image_url": context.file_url(path),
        "image_width": width,
        "image_height": height,
        "detections": [
            {"class": result.names[int(b.cls)], "confidence": round(float(b.conf), 4),
             "bbox_xyxy": [round(v, 1) for v in b.xyxy[0].tolist()]}
            for b in result.boxes
        ],
    }


# ── Saved runs ──────────────────────────────────────────────────────────────────
def load_results(run_id: str) -> list[dict]:
    path = (settings.OUTPUT_DIR / run_id / "results.json").resolve()
    if settings.OUTPUT_DIR.resolve() not in path.parents or not path.exists():
        raise FileNotFoundError(run_id)
    return json.loads(path.read_text())


def runs_for_domain(domain: str) -> list[tuple[Path, list[dict]]]:
    """Inspection runs (newest first) made with any version of this domain's model (pcb_best.pt, pcb_v2.pt…)."""
    runs = []
    if not settings.OUTPUT_DIR.exists():
        return runs
    for run_dir in sorted((p for p in settings.OUTPUT_DIR.iterdir() if p.is_dir()), reverse=True):
        results_path = run_dir / "results.json"
        if not results_path.exists():
            continue
        results = json.loads(results_path.read_text())
        if results and domain_of(results[0].get("model")) == domain:
            runs.append((run_dir, results))
    return runs


def run_summary(run_dir: Path, results: list[dict]) -> dict:
    first = results[0]
    defects = sum(bool(r["detections"]) for r in results)
    image_path = first.get("image_path")
    run_time = parse_data_timestamp(run_dir.name)
    return {
        "run": run_dir.name,
        "run_time": run_time.isoformat() if run_time else None,
        "model": first.get("model"),
        "input_folder": Path(image_path).parent.name if image_path else None,
        "images": len(results),
        "defect_images": defects,
        "boxes": sum(len(r["detections"]) for r in results),
        "conf_threshold": first.get("conf_threshold"),
        "has_review_queue": (run_dir / "review_queue.json").exists(),
    }


def list_runs(domain: str) -> list[dict]:
    return [run_summary(d, r) for d, r in runs_for_domain(domain)]


def run_detail(run_id: str) -> dict:
    results = load_results(run_id)
    run_dir = settings.OUTPUT_DIR / run_id
    if not results:
        raise FileNotFoundError(run_id)
    images = []
    for r in results:
        images.append({
            "filename": r["filename"],
            "image_url": context.file_url(r.get("image_path")),
            "annotated_url": context.file_url(r.get("output_path")),
            "image_width": r.get("image_width"),
            "image_height": r.get("image_height"),
            "processing_time_s": r.get("processing_time_s"),
            "detections": r["detections"],
        })
    defect = [r for r in results if r["detections"]]
    total_time = sum(r["processing_time_s"] for r in results)
    model = results[0].get("model")
    domain = domain_of(model)
    report = run_dir / REPORT_NAME
    return {
        **run_summary(run_dir, results),
        "domain": domain,
        "product": DATASETS[domain]["label"] if domain else None,
        "pass_images": len(results) - len(defect),
        "seconds_per_image": round(total_time / len(results), 2),
        "report_url": context.file_url(report) if report.exists() else None,
        "results": images,
    }
