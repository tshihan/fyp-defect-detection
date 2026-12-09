"""Audit: export the audit tables as CSV / JSON files.

Writes data/audit_exports/<timestamp>/:
  detection_log.csv          one row per detected box (run, model, class, confidence, pixel box, review status)
  bounding_boxes.json        the same boxes grouped per image, in pixel xyxy and normalised YOLO xywh
  run_summary.csv            one row per inspection run
  annotator_audit_trail.csv  one row per reviewed image (reviewer, mode, time, boxes kept/removed/added)
  model_versions.csv         every model version with its test scores
  retraining_runs.csv        every retraining / control run with old -> new scores and the checks

Usage (from the repo root, either virtualenv):
  python -m backend.audit.export_audit [--output DIR]
"""
import argparse
import csv
import io
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from backend.audit.audit_data import load_audit_trail, load_detection_log, load_model_history
from backend.dataset_config import AUDIT_EXPORTS_DIR as EXPORTS_DIR


def _flat(value):
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value


def csv_text(rows):
    """CSV text for a list of dicts (nested values as JSON)."""
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k: _flat(v) for k, v in r.items()} for r in rows)
    return buf.getvalue()


def boxes_json(detections):
    """Detections grouped per run and image, with pixel and YOLO-normalised coordinates."""
    grouped = defaultdict(lambda: {"boxes": []})
    for d in detections:
        key = (d["run"], d["image"])
        img = grouped[key]
        img.update(run=d["run"], domain=d["domain"], model=d["model"], image=d["image"],
                   image_width=d["image_width"], image_height=d["image_height"],
                   review_status=d["review_status"], review_result=d["review_result"])
        box = {"class": d["class"], "confidence": d["confidence"],
               "xyxy": [d["x1"], d["y1"], d["x2"], d["y2"]]}
        if d["image_width"] and d["image_height"]:
            w, h = d["image_width"], d["image_height"]
            box["yolo_xywhn"] = [round((d["x1"] + d["x2"]) / 2 / w, 6), round((d["y1"] + d["y2"]) / 2 / h, 6),
                                 round((d["x2"] - d["x1"]) / w, 6), round((d["y2"] - d["y1"]) / h, 6)]
        img["boxes"].append(box)
    return json.dumps(list(grouped.values()), indent=2)


def export_all(out_dir=None):
    out_dir = Path(out_dir) if out_dir else EXPORTS_DIR / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    runs, detections, _ = load_detection_log()
    versions, model_runs = load_model_history()
    files = {
        "detection_log.csv": csv_text(detections),
        "bounding_boxes.json": boxes_json(detections),
        "run_summary.csv": csv_text(runs),
        "annotator_audit_trail.csv": csv_text(load_audit_trail()),
        "model_versions.csv": csv_text(versions),
        "retraining_runs.csv": csv_text(model_runs),
    }
    for name, text in files.items():
        (out_dir / name).write_text(text)
    return out_dir, files


def main():
    parser = argparse.ArgumentParser(description="Export the audit tables as CSV/JSON.")
    parser.add_argument("--output", default=None, help="Output folder (default data/audit_exports/<timestamp>)")
    out_dir, files = export_all(parser.parse_args().output)
    for name, text in files.items():
        print(f"  {name:28s} {len(text.splitlines()):6d} lines")
    print(f"Exported → {out_dir}")


if __name__ == "__main__":
    main()
