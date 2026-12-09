"""Module 3 data layer: gather the pipeline's existing records into flat tables (lists of dicts).

Nothing here creates new data. Sources:
  module1/output_images/<run>/results.json       Module 1 detections (one row per box)
  module1/output_images/<run>/review_queue.json  Module 2 flagging decision per image
  module2/corrections/<export>/<domain>/manifest.json   Module 2 reviews (annotator audit trail)
  module1/models/registry.json                   Phase 6 model versions and retraining runs

Standard library only, so it can be imported from either virtualenv.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "module2"))
from dataset_config import CORRECTIONS_DIR, DATASETS, REGISTRY_PATH, domain_of  # noqa: E402

OUTPUT_DIR = ROOT / "module1" / "output_images"
CLASS_TO_DOMAIN = {c: d for d, spec in DATASETS.items() for c in spec["names"]}
DEFAULT_REVIEW_MODE = "Label Studio review"


def _domain(model, classes):
    """Domain from the model file name, else (runs made before the model was recorded) from class names."""
    domain = domain_of(model)
    if domain:
        return domain
    for c in classes:
        if c in CLASS_TO_DOMAIN:
            return CLASS_TO_DOMAIN[c]
    return "unknown"


def _run_time(run_name):
    try:
        return datetime.strptime(run_name, "%Y-%m-%d_%H%M%S").isoformat(sep=" ")
    except ValueError:
        return run_name


def _review_status(queue):
    """filename → flagging decision, from a run's review_queue.json."""
    status = {}
    if not queue:
        return status
    for item in queue.get("queue", []):
        status[item["filename"]] = "flagged: " + ", ".join(item.get("reasons", []))
    # auto_accepted / excluded hold plain filenames (or, defensively, full items)
    for item in queue.get("auto_accepted", []):
        status[item if isinstance(item, str) else item["filename"]] = "auto-accepted"
    for item in queue.get("excluded", []):
        status[item if isinstance(item, str) else item["filename"]] = "excluded by user"
    return status


MATCH_IOU = 0.5  # a reviewer's box overlapping the AI's by at least this much is the same box


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def match_boxes(predicted, final, iou=MATCH_IOU):
    """Pair the AI's boxes with the reviewer's by overlap: [{'class', 'xyxy'}] each → counts and pairs.

    Pairs are taken greedily, best overlap first. A pair with the same class is kept (small moves or
    resizes are fine), a pair with another class is a class change, the AI's unpaired boxes were removed
    and the reviewer's unpaired boxes were added."""
    pairs = sorted(((_iou(p["xyxy"], f["xyxy"]), i, j) for i, p in enumerate(predicted)
                    for j, f in enumerate(final)), reverse=True)
    used_p, used_f, kept, changed = set(), set(), [], []
    for score, i, j in pairs:
        if score < iou or i in used_p or j in used_f:
            continue
        used_p.add(i), used_f.add(j)
        (kept if predicted[i]["class"] == final[j]["class"] else changed).append((i, j))
    removed = [i for i in range(len(predicted)) if i not in used_p]
    added = [j for j in range(len(final)) if j not in used_f]
    if changed or (removed and added):
        verdict = "redrawn"
    elif added:
        verdict = "missed"
    elif removed:
        verdict = "non_defect"
    else:
        verdict = "agreed"
    return {"kept": kept, "class_changed": changed, "removed": removed, "added": added, "verdict": verdict}


def _queue_items(run):
    path = OUTPUT_DIR / str(run) / "review_queue.json"
    if not path.exists():
        return {}
    q = json.loads(path.read_text())
    return {i["filename"]: i for i in q.get("queue", []) if isinstance(i, dict)}


def review_boxes(export_dir, manifest_row, queue_items):
    """(predicted, final, width, height) for one review: the boxes sent to Label Studio (from the run's
    review queue) and the reviewer's boxes (the export's YOLO label), both as pixel xyxy."""
    item = queue_items.get(manifest_row["filename"])
    if item is None:
        return None
    w, h = item.get("image_width"), item.get("image_height")
    predicted = [{"class": d["class"], "xyxy": d["bbox_xyxy"], "confidence": d.get("confidence")}
                 for d in item["detections"]]
    names = (export_dir / "classes.txt").read_text().split()
    label = export_dir / "labels" / f"{Path(manifest_row['filename']).stem}.txt"
    final = []
    if label.exists() and w and h:
        for line in label.read_text().splitlines():
            if line.strip():
                c, x, y, bw, bh = line.split()[:5]
                x, y, bw, bh = float(x) * w, float(y) * h, float(bw) * w, float(bh) * h
                final.append({"class": names[int(c)], "xyxy": [x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2]})
    return predicted, final, w, h


def load_audit_trail(corrections_dir=CORRECTIONS_DIR):
    """One row per reviewed image, from every corrections export. The boxes_* counts are the exact
    matches Label Studio recorded; matched_* and verdict compare the boxes by overlap instead."""
    rows, queues = [], {}
    for manifest in sorted(Path(corrections_dir).glob("*/*/manifest.json")):
        domain, export = manifest.parent.name, manifest.parent.parent.name
        for m in json.loads(manifest.read_text()):
            run = m.get("source_run")
            if run not in queues:
                queues[run] = _queue_items(run)
            boxes = review_boxes(manifest.parent, m, queues[run])
            match = match_boxes(boxes[0], boxes[1]) if boxes else None
            rows.append({
                "export": export,
                "domain": domain,
                "image": m["filename"],
                "source_run": m.get("source_run"),
                "model": m.get("model"),
                "review_reasons": m.get("review_reasons"),
                "reviewer": m.get("reviewer"),
                "review_mode": m.get("review_mode", DEFAULT_REVIEW_MODE),
                "reviewed_at_utc": m.get("reviewed_at"),
                "predicted_boxes": m.get("predicted_boxes"),
                "final_boxes": m.get("final_boxes"),
                "boxes_kept": m.get("boxes_kept"),
                "boxes_removed_or_changed": m.get("boxes_removed_or_changed"),
                "boxes_added_or_changed": m.get("boxes_added_or_changed"),
                "unchanged": m.get("unchanged"),
                "label_studio_task": m.get("task_id"),
                "matched_kept": len(match["kept"]) if match else None,
                "matched_class_changed": len(match["class_changed"]) if match else None,
                "matched_removed": len(match["removed"]) if match else None,
                "matched_added": len(match["added"]) if match else None,
                "verdict": match["verdict"] if match else ("agreed" if m.get("unchanged") else "redrawn"),
            })
    return rows


def load_detection_log(output_dir=OUTPUT_DIR, corrections_dir=CORRECTIONS_DIR):
    """(runs, detections, images): one row per Module 1 run, per detected box, and per image.

    Older runs (before Module 2) did not record the model; their domain is inferred from the
    detected class names and their model shown as the v1 file, with model_inferred=True.
    """
    reviewed = {(r["source_run"], r["image"]): r for r in load_audit_trail(corrections_dir)}
    runs, detections, images = [], [], []
    for run_dir in sorted(p for p in Path(output_dir).iterdir() if (p / "results.json").exists()):
        results = json.loads((run_dir / "results.json").read_text())
        if not results:
            continue
        queue_path = run_dir / "review_queue.json"
        status = _review_status(json.loads(queue_path.read_text()) if queue_path.exists() else None)
        classes = {d["class"] for r in results for d in r["detections"]}
        model = results[0].get("model")
        domain = _domain(model, classes)
        inferred = model is None
        if inferred and domain in DATASETS:
            model = DATASETS[domain]["v1_model"]
        image_path = results[0].get("image_path")
        source = Path(image_path).parent.name if image_path else "unknown"
        run_time = _run_time(run_dir.name)

        n_boxes = 0
        for r in results:
            review = status.get(r["filename"], "not screened")
            correction = reviewed.get((run_dir.name, r["filename"]))
            reviewed_label = ("accepted as-is" if correction["verdict"] == "agreed" else "corrected") if correction else ""
            images.append({
                "run": run_dir.name, "run_time": run_time, "domain": domain, "model": model,
                "image": r["filename"], "detections": len(r["detections"]),
                "min_confidence": min((d["confidence"] for d in r["detections"]), default=None),
                "review_status": review, "review_result": reviewed_label,
                "processing_time_s": r.get("processing_time_s"),
            })
            for i, d in enumerate(r["detections"]):
                x1, y1, x2, y2 = d["bbox_xyxy"]
                detections.append({
                    "run": run_dir.name, "run_time": run_time, "domain": domain, "model": model,
                    "model_inferred": inferred, "input_folder": source, "image": r["filename"],
                    "box": i + 1, "class": d["class"], "confidence": round(d["confidence"], 4),
                    "x1": round(x1, 1), "y1": round(y1, 1), "x2": round(x2, 1), "y2": round(y2, 1),
                    "image_width": r.get("image_width"), "image_height": r.get("image_height"),
                    "review_status": review, "review_result": reviewed_label,
                })
                n_boxes += 1

        runs.append({
            "run": run_dir.name, "run_time": run_time, "domain": domain, "model": model,
            "model_inferred": inferred, "input_folder": source,
            "conf_threshold": results[0].get("conf_threshold"),
            "images": len(results), "detections": n_boxes,
            "flagged": sum(s.startswith("flagged") for s in (status.get(r["filename"], "") for r in results)),
            "reviewed": sum(1 for r in results if (run_dir.name, r["filename"]) in reviewed),
        })
    return runs, detections, images


def load_model_history(registry_path=REGISTRY_PATH):
    """(versions, runs) across domains from registry.json; empty lists if no retraining has run yet."""
    path = Path(registry_path)
    if not path.exists():
        return [], []
    registry = json.loads(path.read_text())
    versions, runs = [], []
    for domain, entry in registry.items():
        for v in entry.get("versions", []):
            m = v.get("test_metrics") or {}
            bench = v.get("benchmark") or {}
            lat, thr = bench.get("latency") or {}, bench.get("threshold") or {}
            versions.append({
                "domain": domain, "version": f"v{v['version']}", "file": v["file"],
                "current": v["file"] == entry.get("current"), "source": v.get("source"),
                "created_at": v.get("created_at"),
                "mAP50_95": m.get("mAP50_95"), "mAP50": m.get("mAP50"),
                "precision": m.get("precision"), "recall": m.get("recall"),
                "per_class_AP50": m.get("per_class_AP50"),
                "latency_ms": lat.get("median_ms"), "latency_p95_ms": lat.get("p95_ms"),
                "images_per_s": lat.get("images_per_s"), "latency_machine": lat.get("machine"),
                "suggested_conf": thr.get("conf"), "suggested_conf_slider": thr.get("conf_slider"),
                "suggested_f1": thr.get("f1"), "suggested_precision": thr.get("precision"),
                "suggested_recall": thr.get("recall"), "benchmarked_at": bench.get("measured_at"),
                "pipeline": bench.get("pipeline"),
            })
        for r in entry.get("runs", []):
            base, new = r["test_metrics_base"], r["test_metrics_new"]
            runs.append({
                "domain": domain, "run": r["run"], "kind": r.get("kind", "retrain"),
                "started_at": r.get("started_at"), "machine": r.get("machine", r.get("device")),
                "base_model": r["base_model"], "epochs": r["hyperparameters"]["epochs"],
                "train_minutes": r.get("train_minutes"),
                "corrections_used": r["data"]["corrections_used"],
                "corrections_new": r["data"].get("corrections_new"),
                "train_images": r["data"]["train_images"], "val_images": r["data"]["val_images"],
                "test_images": r["data"]["test_images"],
                "base_mAP50_95": base["mAP50_95"], "new_mAP50_95": new["mAP50_95"],
                "base_mAP50": base["mAP50"], "new_mAP50": new["mAP50"],
                "base_precision": base["precision"], "new_precision": new["precision"],
                "base_recall": base["recall"], "new_recall": new["recall"],
                "base_per_class_AP50": base.get("per_class_AP50"),
                "new_per_class_AP50": new.get("per_class_AP50"),
                "checks": r.get("promotion_checks", []),
                "compared_control_run": r.get("compared_control_run"),
                "promoted": r.get("promoted", False), "promoted_as": r.get("promoted_as"),
            })
    return versions, runs


def latest_comparison(model_runs, domain):
    """Latest retrain run of a domain with its control → {'base','control','new', ...} metrics, or None."""
    retrains = [r for r in model_runs if r["domain"] == domain and r["kind"] == "retrain"]
    if not retrains:
        return None
    run = retrains[-1]
    control = next((r for r in model_runs if r["run"] == run["compared_control_run"]), None)

    def pick(prefix, r):
        return {k: r[f"{prefix}_{k}"] for k in ("mAP50_95", "mAP50", "precision", "recall")} | {
            "per_class_AP50": r[f"{prefix}_per_class_AP50"] or {}}

    return {
        "run": run,
        "control_run": control,
        "base": pick("base", run),
        "control": pick("new", control) if control else None,
        "new": pick("new", run),
    }
