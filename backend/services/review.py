"""The review side: which images to send to Label Studio, what already happened to a run's queue,
review progress and the latest collected corrections."""
import json
import re
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from backend import settings
from backend.dataset_config import CORRECTIONS_DIR, parse_data_timestamp
from backend.review.retrain import load_registry
from backend.review.select_for_review import (
    DEFAULT_ACCEPT_MIN,
    DEFAULT_REVIEW_MIN,
    DEFAULT_SPOT_CHECK,
    build_queue_file,
    run_warnings,
    select_for_review,
)
from backend.services import context, inspect, labelstudio

_collect_lock = threading.Lock()


def defaults() -> dict:
    return {"review_min": DEFAULT_REVIEW_MIN, "accept_min": DEFAULT_ACCEPT_MIN,
            "spot_check": DEFAULT_SPOT_CHECK, "seed": 42}


def sent_status(run_dir: Path, domain: str) -> dict | None:
    """What already happened to this run's review queue: when it was sent, how many corrections came
    back from it, and which promoted model was trained on them. None if it was never sent."""
    queue_path = run_dir / "review_queue.json"
    if not queue_path.exists():
        return None
    queue_file = json.loads(queue_path.read_text())

    collected, exports = set(), set()  # images, not rows: collecting twice repeats the same images
    for manifest_path in CORRECTIONS_DIR.glob(f"*/{domain}/manifest.json"):
        rows = [r for r in json.loads(manifest_path.read_text()) if r.get("source_run") == run_dir.name]
        if rows:
            collected |= {r["filename"] for r in rows}
            exports.add(manifest_path.parent.parent.name)

    trained_into = next(
        (run["promoted_as"] for run in load_registry()[domain]["runs"]
         if run.get("promoted") and exports & set(run.get("data", {}).get("corrections_exports", []))),
        None,
    )
    return {
        "sent_at": queue_file["created_at"],
        "queued": queue_file["summary"]["queued"],
        "collected": len(collected),
        "trained_into": trained_into,
    }


def _run_dir(run_id: str, domain: str) -> tuple[Path, list[dict]]:
    for d, r in inspect.runs_for_domain(domain):
        if d.name == run_id:
            return d, r
    raise FileNotFoundError(run_id)


def run_options(domain: str) -> list[dict]:
    """Runs of this product, newest first, for the run picker."""
    out = []
    for run_dir, results in inspect.runs_for_domain(domain):
        first = results[0]
        stamp = parse_data_timestamp(run_dir.name)
        out.append({
            "run": run_dir.name,
            "run_time": stamp.isoformat() if stamp else None,
            "input_folder": Path(first["image_path"]).parent.name if first.get("image_path") else "?",
            "images": len(results),
            "conf_threshold": first.get("conf_threshold"),
            "sent": sent_status(run_dir, domain),
        })
    return out


def queue_preview(domain: str, run_id: str, review_min: float, accept_min: float, spot_check: float,
                  seed: int, manual: list[str]) -> dict:
    run_dir, results = _run_dir(run_id, domain)
    if review_min >= accept_min:
        raise ValueError("The lower end of the doubtful range must be below the upper end.")
    warnings = run_warnings(results, review_min, manual)
    missing = [r["filename"] for r in results if r.get("image_path") and not Path(r["image_path"]).exists()]
    if missing:
        warnings.append(
            f"{len(missing)} original image(s) no longer exist (moved or deleted, or uploaded before uploads "
            "were kept) and will be skipped. Re-run the inspection.")
    queue, accepted = select_for_review(results, review_min, accept_min, spot_check, manual, seed)
    annotated = {r["filename"]: context.file_url(r.get("output_path")) for r in results}
    return {
        "run": run_id,
        "total": len(results),
        "warnings": warnings,
        "sent": sent_status(run_dir, domain),
        "flagged": len(queue),
        "low_confidence": sum("low_confidence" in q["reasons"] for q in queue),
        "spot_check": sum("spot_check" in q["reasons"] for q in queue),
        "manual": sum("manual" in q["reasons"] for q in queue),
        "auto_accepted": len(accepted),
        "filenames": [r["filename"] for r in results],
        "queue": [{"filename": q["filename"], "min_confidence": q["min_confidence"], "reasons": q["reasons"],
                   "annotated_url": annotated.get(q["filename"])} for q in queue],
    }


def send_to_label_studio(domain: str, run_id: str, review_min: float, accept_min: float, spot_check: float,
                         seed: int, manual: list[str], excluded: list[str], job=None) -> dict:
    """Write the run's review_queue.json and upload it with export_to_labelstudio.py. {ok, log}."""
    run_dir, results = _run_dir(run_id, domain)
    queue, accepted = select_for_review(results, review_min, accept_min, spot_check, manual, seed)
    excluded_set = set(excluded)
    to_send = [q for q in queue if q["filename"] not in excluded_set]
    if not to_send:
        raise ValueError("Nothing to send: every flagged image is unticked.")
    queue_path = run_dir / "review_queue.json"
    queue_file = build_queue_file(
        run_dir / "results.json", len(results), to_send, accepted, review_min, accept_min, spot_check, seed,
        [q["filename"] for q in queue if q["filename"] in excluded_set],
    )
    with TemporaryDirectory(dir=run_dir) as pending_dir:
        pending = Path(pending_dir) / queue_path.name
        pending.write_text(json.dumps(queue_file, indent=2))
        if job:
            job.update(0.3, "Sending to Label Studio…")
        result_path = Path(pending_dir) / "result.json"
        ok, log = labelstudio.run_script("backend.review.export_to_labelstudio", "--queue", str(pending),
                                         "--result", str(result_path))
        counts = {"sent": 0, "skipped": 0}
        if ok:
            try:
                counts = json.loads(result_path.read_text())
            except (OSError, json.JSONDecodeError):
                return {"ok": False, "log": f"{log}\nLabel Studio did not report the import counts.", **counts}
            pending.replace(queue_path)
    return {"ok": ok, "log": log, **counts}


def collect_corrections(domain: str, job=None, run: str | None = None) -> dict:
    args = ["--domain", domain]
    if run is not None:
        args.extend(("--run", run))
    with _collect_lock:
        if job:
            job.update(0.3, "Collecting corrections…")
        ok, log = labelstudio.run_script("backend.review.import_corrections", *args)
    return {"ok": ok, "log": log}


# ── Latest corrections ──────────────────────────────────────────────────────────
def short_name(filename: str) -> str:
    """crazing_116_jpg.rf.b2e1….jpg -> crazing_116 (drop the Roboflow export hash)."""
    return re.sub(r"_(jpg|jpeg|png|bmp)\.rf\.[0-9a-f]+$", "", Path(filename).stem, flags=re.I)


def _final_boxes(export_dir: Path, filename: str, class_names: list[str]) -> tuple[list[dict], int | None, int | None]:
    """The reviewer's boxes (YOLO label file) in pixel xyxy, plus the image size."""
    from PIL import Image

    img_path = export_dir / "images" / filename
    if not img_path.exists():
        return [], None, None
    with Image.open(img_path) as im:
        w, h = im.size
    label = export_dir / "labels" / f"{Path(filename).stem}.txt"
    boxes = []
    if label.exists():
        for line in label.read_text().splitlines():
            parts = line.split()
            if len(parts) != 5:
                continue
            cls, cx, cy, bw, bh = int(parts[0]), *map(float, parts[1:])
            boxes.append({
                "class": class_names[cls] if cls < len(class_names) else str(cls),
                "xyxy": [round((cx - bw / 2) * w, 1), round((cy - bh / 2) * h, 1),
                         round((cx + bw / 2) * w, 1), round((cy + bh / 2) * h, 1)],
            })
    return boxes, w, h


def latest_corrections(domain: str, run: str | None = None) -> dict | None:
    """Latest corrections export for this product: what the reviewer changed, image by image."""
    exports = sorted(CORRECTIONS_DIR.glob(f"*/{domain}/manifest.json"), reverse=True)
    for path in exports:
        manifest = json.loads(path.read_text())
        if run is not None:
            manifest = [row for row in manifest if row.get("source_run") == run]
        if manifest:
            export_dir = path.parent
            break
    else:
        return None
    classes_txt = export_dir / "classes.txt"
    class_names = classes_txt.read_text().split() if classes_txt.exists() else []
    collected = export_dir.parent.name
    timestamp = parse_data_timestamp(collected)
    collected_at = timestamp.isoformat() if timestamp else None

    items = []
    for m in manifest:
        stem = Path(m["filename"]).stem
        before = settings.OUTPUT_DIR / m["source_run"] / f"{stem}_detected.jpg"
        boxes, w, h = _final_boxes(export_dir, m["filename"], class_names)
        raw = m["review_reasons"]
        raw = raw if isinstance(raw, list) else str(raw).split(",")
        items.append({
            "filename": m["filename"],
            "short_name": short_name(m["filename"]),
            "reasons": ", ".join(r.strip().replace("_", " ") for r in raw if r.strip()),
            "unchanged": bool(m["unchanged"]),
            "predicted_boxes": m["predicted_boxes"],
            "final_boxes": m["final_boxes"],
            "boxes_kept": m["boxes_kept"],
            "boxes_removed_or_changed": m["boxes_removed_or_changed"],
            "boxes_added_or_changed": m["boxes_added_or_changed"],
            "reviewer": m["reviewer"],
            "reviewed_at": m["reviewed_at"],
            "before_url": context.file_url(before) if before.exists() else None,
            "after_url": context.file_url(export_dir / "images" / m["filename"]) if w else None,
            "after_width": w,
            "after_height": h,
            "after_boxes": boxes,
        })
    corrected = sum(not m["unchanged"] for m in manifest)
    return {
        "export": collected,
        "collected_at": collected_at,
        "path": str(export_dir.relative_to(settings.ROOT)),
        "reviewers": sorted({m["reviewer"] for m in manifest}),
        "reviewed": len(manifest),
        "corrected": corrected,
        "accepted": len(manifest) - corrected,
        "boxes_model": sum(m["predicted_boxes"] for m in manifest),
        "boxes_final": sum(m["final_boxes"] for m in manifest),
        "items": items,
    }
