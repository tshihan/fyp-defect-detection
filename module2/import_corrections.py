import argparse
import json
import os
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dataset_config import collected_reviews
from setup_labelstudio_projects import MODULE2_DIR, PROJECTS, REPO_ROOT, load_env

CORRECTIONS_DIR = MODULE2_DIR / "corrections"


def class_names(label_config_path):
    """Class order from the label config, which mirrors the YOLO model's class indices (see §2.4)."""
    root = ET.parse(label_config_path).getroot()
    return [label.get("value") for label in root.iter("Label")]


def image_path_from_url(url):
    """Reverse of export_to_labelstudio.to_local_file_url: /data/local-files/?d=<rel> → absolute path."""
    rel = parse_qs(urlparse(url).query)["d"][0]
    return REPO_ROOT / rel


def _as_dict(obj):
    return obj if isinstance(obj, dict) else obj.model_dump()


def _box_key(value):
    return (value["rectanglelabels"][0], *(round(value[k], 2) for k in ("x", "y", "width", "height")))


def to_yolo_lines(result, class_index):
    """Label Studio rectangles (percent, top-left xywh) → YOLO lines (normalised centre xywh)."""
    lines = []
    for region in result:
        if region.get("type") != "rectanglelabels":
            continue
        v = region["value"]
        if v.get("rotation", 0):
            raise ValueError("rotated boxes cannot be exported to YOLO")
        w, h = v["width"] / 100, v["height"] / 100
        xc, yc = v["x"] / 100 + w / 2, v["y"] / 100 + h / 2
        cls = class_index[v["rectanglelabels"][0]]
        lines.append(f"{cls} {xc:.6f} {yc:.6f} {w:.6f} {h:.6f}")
    return lines


def latest_submitted_annotation(task):
    """Most recent annotation that was submitted (not skipped), or None."""
    submitted = [_as_dict(a) for a in (task.annotations or [])]
    submitted = [a for a in submitted if not a.get("was_cancelled")]
    return max(submitted, key=lambda a: str(a.get("updated_at") or a.get("created_at")), default=None)


def export_domain(client, domain, out_root, review_mode="Label Studio review", include_collected=False):
    spec = PROJECTS[domain]
    names = class_names(spec["label_config"])
    class_index = {name: i for i, name in enumerate(names)}

    project = next((p for p in client.projects.list() if p.title == spec["title"]), None)
    if project is None:
        raise SystemExit(f"Project '{spec['title']}' not found — run module2/setup_labelstudio_projects.py first.")

    reviewers = {u.id: u.email for u in client.users.list()}
    out_dir = out_root / domain
    # Reviews saved by an earlier export are skipped, so collecting twice doesn't duplicate them
    collected = {} if include_collected else collected_reviews(domain)

    manifest, skipped = [], {"no_submission": 0, "practice_task": 0, "already_collected": 0}
    for task in client.tasks.list(project=project.id, fields="all"):
        data = task.data or {}
        if "review_reasons" not in data:
            skipped["practice_task"] += 1
            continue
        annotation = latest_submitted_annotation(task)
        if annotation is None:
            skipped["no_submission"] += 1
            continue
        reviewed_at = str(annotation.get("updated_at") or annotation.get("created_at"))
        if reviewed_at in collected.get(task.id, ()):
            skipped["already_collected"] += 1
            continue

        src = image_path_from_url(data["image"])
        (out_dir / "images").mkdir(parents=True, exist_ok=True)
        (out_dir / "labels").mkdir(parents=True, exist_ok=True)
        lines = to_yolo_lines(annotation["result"], class_index)
        shutil.copy2(src, out_dir / "images" / src.name)
        # An empty label file is valid YOLO: the reviewer confirmed the image has no defects
        (out_dir / "labels" / f"{src.stem}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))

        predicted = [_as_dict(p) for p in (task.predictions or [])]
        predicted_boxes = {_box_key(r["value"]) for p in predicted[:1] for r in p["result"]}
        final_boxes = {_box_key(r["value"]) for r in annotation["result"] if r.get("type") == "rectanglelabels"}
        manifest.append({
            "task_id": task.id,
            "filename": src.name,
            "source_image": str(src),
            "source_run": data.get("source_run"),
            "model": data.get("model"),
            "review_reasons": data.get("review_reasons"),
            "reviewer": reviewers.get(annotation.get("completed_by"), annotation.get("completed_by")),
            "reviewed_at": reviewed_at,
            "predicted_boxes": len(predicted_boxes),
            "final_boxes": len(final_boxes),
            "boxes_kept": len(predicted_boxes & final_boxes),
            "boxes_removed_or_changed": len(predicted_boxes - final_boxes),
            "boxes_added_or_changed": len(final_boxes - predicted_boxes),
            "unchanged": predicted_boxes == final_boxes,
            "review_mode": review_mode,
        })

    if not manifest:
        print(f"  [{domain}] nothing new to collect ({skipped['already_collected']} review(s) already "
              f"collected, {skipped['no_submission']} not yet reviewed)")
        return manifest

    (out_dir / "classes.txt").write_text("\n".join(names) + "\n")
    with open(out_dir / "manifest.json", "w") as f:
        json.dump(manifest, f, indent=2)

    n_changed = sum(not m["unchanged"] for m in manifest)
    print(f"  [{domain}] {len(manifest)} reviewed image(s) exported ({n_changed} corrected, "
          f"{len(manifest) - n_changed} accepted as-is) → {out_dir}")
    print(f"           skipped: {skipped['no_submission']} not yet reviewed (or skipped by reviewer), "
          f"{skipped['practice_task']} practice task(s), {skipped['already_collected']} already collected")
    return manifest


def main():
    parser = argparse.ArgumentParser(description="Export reviewed Label Studio tasks as a YOLO corrections dataset.")
    parser.add_argument("--domain", choices=[*PROJECTS, "all"], default="all", help="Which project to export")
    parser.add_argument("--review-mode", default="Label Studio review",
                        help="How the reviews were made, recorded in the audit trail "
                             "(e.g. \"simulated (dataset ground-truth labels)\")")
    parser.add_argument("--output", default=None,
                        help="Output folder (default: module2/corrections/<timestamp>)")
    parser.add_argument("--include-collected", action="store_true",
                        help="Also export reviews an earlier export already saved")
    args = parser.parse_args()

    load_env(MODULE2_DIR / ".env")
    from label_studio_sdk import LabelStudio
    client = LabelStudio(base_url=os.environ["LS_URL"], api_key=os.environ["LS_API_TOKEN"])

    out_root = Path(args.output) if args.output else CORRECTIONS_DIR / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    domains = list(PROJECTS) if args.domain == "all" else [args.domain]
    for domain in domains:
        export_domain(client, domain, out_root, args.review_mode, args.include_collected)
    if out_root.exists():
        print(f"\nCorrections saved → {out_root}\n")


if __name__ == "__main__":
    main()
