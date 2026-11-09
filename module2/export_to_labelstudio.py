import argparse
import json
import os
import uuid
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from setup_labelstudio_projects import MODULE2_DIR, PROJECTS, REPO_ROOT, load_env

# Must match the tag names in labelstudio/*_label_config.xml
FROM_NAME, TO_NAME = "label", "image"


def domain_for_model(model_name):
    """Map a model filename to its project domain (same rule Module 1 uses for PCB preprocessing)."""
    stem = Path(model_name or "").stem.lower()
    return next((d for d in PROJECTS if d in stem), None)


def to_local_file_url(image_path):
    """Label Studio local-files URL; the path must sit under the repo (LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT)."""
    rel = Path(image_path).resolve().relative_to(REPO_ROOT)
    return f"/data/local-files/?d={quote(rel.as_posix(), safe='/')}"


def to_rectangle(det, width, height):
    """Convert one Module 1 detection (pixel xyxy) into a Label Studio rectangle (percent xywh)."""
    x1, y1, x2, y2 = det["bbox_xyxy"]
    return {
        "id": uuid.uuid4().hex[:10],
        "from_name": FROM_NAME,
        "to_name": TO_NAME,
        "type": "rectanglelabels",
        "original_width": width,
        "original_height": height,
        "image_rotation": 0,
        "value": {
            "x": x1 / width * 100,
            "y": y1 / height * 100,
            "width": (x2 - x1) / width * 100,
            "height": (y2 - y1) / height * 100,
            "rotation": 0,
            "rectanglelabels": [det["class"]],
        },
        "score": det["confidence"],
    }


def build_task(item, source_run):
    """One Label Studio task per flagged image, with all model boxes attached as a prediction."""
    width, height = item["image_width"], item["image_height"]
    return {
        "data": {
            "image": to_local_file_url(item["image_path"]),
            "filename": item["filename"],
            "review_reasons": ", ".join(item["reasons"]),
            "min_confidence": item["min_confidence"],
            "num_detections": len(item["detections"]),
            "model": item["model"],
            "source_run": source_run,
        },
        "predictions": [{
            "model_version": item["model"],
            "score": item["min_confidence"] if item["min_confidence"] is not None else 0.0,
            "result": [to_rectangle(d, width, height) for d in item["detections"]],
        }],
    }


def group_tasks_by_domain(queue, source_run):
    tasks, skipped = defaultdict(list), []
    for item in queue:
        if not item.get("image_path") or not item.get("image_width"):
            skipped.append((item["filename"], "missing image_path/size — re-run Module 1"))
            continue
        domain = domain_for_model(item.get("model"))
        if domain is None:
            skipped.append((item["filename"], f"no project for model '{item.get('model')}'"))
            continue
        try:
            tasks[domain].append(build_task(item, source_run))
        except ValueError:
            skipped.append((item["filename"], "image is outside the repo, Label Studio cannot serve it"))
    return tasks, skipped


def existing_review_images(client, project_id):
    """Image URLs already queued for review in this project (practice tasks without review data are ignored)."""
    return {
        t.data["image"]
        for t in client.tasks.list(project=project_id)
        if "review_reasons" in (t.data or {})
    }


def main():
    parser = argparse.ArgumentParser(description="Send a review_queue.json to Label Studio with model pre-annotations.")
    parser.add_argument("--queue", required=True, help="Path to review_queue.json from select_for_review.py")
    parser.add_argument("--dry-run", action="store_true",
                        help="Write the Label Studio tasks to <queue>_tasks_<domain>.json instead of uploading")
    args = parser.parse_args()

    queue_path = Path(args.queue)
    with open(queue_path) as f:
        review_queue = json.load(f)

    source_run = Path(review_queue["source_results"]).parent.name
    tasks_by_domain, skipped = group_tasks_by_domain(review_queue["queue"], source_run)

    for filename, reason in skipped:
        print(f"  skipped  : {filename} ({reason})")

    if args.dry_run:
        for domain, tasks in tasks_by_domain.items():
            out_path = queue_path.with_name(f"{queue_path.stem}_tasks_{domain}.json")
            with open(out_path, "w") as f:
                json.dump(tasks, f, indent=2)
            print(f"  [{domain}] {len(tasks)} task(s) written → {out_path}")
        return

    from label_studio_sdk import LabelStudio

    load_env(MODULE2_DIR / ".env")
    client = LabelStudio(base_url=os.environ["LS_URL"], api_key=os.environ["LS_API_TOKEN"])
    projects = {p.title: p for p in client.projects.list()}

    for domain, tasks in tasks_by_domain.items():
        title = PROJECTS[domain]["title"]
        if title not in projects:
            raise SystemExit(f"Project '{title}' not found — run module2/setup_labelstudio_projects.py first.")
        project = projects[title]

        already = existing_review_images(client, project.id)
        new_tasks = [t for t in tasks if t["data"]["image"] not in already]
        if len(new_tasks) < len(tasks):
            print(f"  [{domain}] {len(tasks) - len(new_tasks)} image(s) already queued for review — skipped")

        if new_tasks:
            client.projects.import_tasks(id=project.id, request=new_tasks)
        n_boxes = sum(len(t["predictions"][0]["result"]) for t in new_tasks)
        print(f"  [{domain}] imported {len(new_tasks)} task(s), {n_boxes} pre-annotated box(es) → "
              f"{title} ({os.environ['LS_URL']}/projects/{project.id})")


if __name__ == "__main__":
    main()
