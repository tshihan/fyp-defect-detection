import argparse
import json
import os
import uuid
from collections import defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

from backend.dataset_config import ENV_FILE, REPO_ROOT, domain_of
from backend.review.setup_labelstudio_projects import PROJECTS, load_env

# Must match the tag names in labelstudio/*_label_config.xml
FROM_NAME, TO_NAME = "label", "image"


def domain_for_model(model_name):
    """Map a model filename to its Label Studio project domain."""
    domain = domain_of(model_name)
    return domain if domain in PROJECTS else None


def to_local_file_url(image_path):
    """Label Studio local-files URL; the path must sit under the repo (LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT)."""
    rel = Path(image_path).resolve().relative_to(REPO_ROOT)
    return f"/data/local-files/?d={quote(rel.as_posix(), safe='/')}"


def to_rectangle(det, width, height):
    """Convert one detection (pixel xyxy) into a Label Studio rectangle (percent xywh)."""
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
            skipped.append((item["filename"], "missing image_path/size — re-run the inspection"))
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


def ensure_images_accessible(client, project_id, tasks, base_url, token):
    """Link only the folders needed for these tasks and confirm Label Studio can read each image."""
    storages = client.import_storage.local
    roots = {Path(s.path).resolve() for s in storages.list(project=project_id) if s.path}
    for task in tasks:
        image_url = task["data"]["image"]
        image = REPO_ROOT / parse_qs(urlsplit(image_url).query)["d"][0]
        if not image.is_file():
            raise SystemExit(f"Original image is missing: {image.name}. Re-run the inspection.")
        folder = image.parent
        if not any(folder.is_relative_to(root) for root in roots):
            storages.create(project=project_id, title=f"Inspection images: {folder.name}",
                            path=str(folder), use_blob_urls=True)
            roots.add(folder)

        request = Request(base_url.rstrip("/") + image_url,
                          headers={"Authorization": f"Token {token}", "Range": "bytes=0-0"})
        try:
            with urlopen(request, timeout=10) as response:
                if not response.headers.get_content_type().startswith("image/") or not response.read(1):
                    raise SystemExit(f"Label Studio did not return an image for {image.name}.")
        except HTTPError as exc:
            raise SystemExit(f"Label Studio could not open {image.name} (HTTP {exc.code}).") from exc
        except URLError as exc:
            raise SystemExit(f"Label Studio could not open {image.name}: {exc.reason}.") from exc


def main():
    parser = argparse.ArgumentParser(description="Send a review_queue.json to Label Studio with model pre-annotations.")
    parser.add_argument("--queue", required=True, help="Path to review_queue.json from select_for_review.py")
    parser.add_argument("--result", type=Path, help="Write the import and duplicate counts as JSON")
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

    if skipped:
        raise SystemExit("Some selected images cannot be sent. Check the skipped images above.")

    from label_studio_sdk import LabelStudio

    load_env(ENV_FILE)
    base_url, token = os.environ["LS_URL"], os.environ["LS_API_TOKEN"]
    client = LabelStudio(base_url=base_url, api_key=token)
    projects = {p.title: p for p in client.projects.list()}

    sent = duplicates = 0
    for domain, tasks in tasks_by_domain.items():
        title = PROJECTS[domain]["title"]
        if title not in projects:
            raise SystemExit(f"Project '{title}' not found — run backend/review/setup_labelstudio_projects.py first.")
        project = projects[title]

        ensure_images_accessible(client, project.id, tasks, base_url, token)
        already = existing_review_images(client, project.id)
        new_tasks = [t for t in tasks if t["data"]["image"] not in already]
        skipped_count = len(tasks) - len(new_tasks)
        duplicates += skipped_count
        if skipped_count:
            print(f"  [{domain}] {skipped_count} image(s) already queued for review — skipped")

        added = 0
        if new_tasks:
            response = client.projects.import_tasks(id=project.id, request=new_tasks)
            added = response.task_count
            if added is None:
                imported = existing_review_images(client, project.id)
                added = sum(t["data"]["image"] in imported for t in new_tasks)
        sent += added
        print(f"  [{domain}] imported {added} task(s) → {title} ({base_url}/projects/{project.id})")

    if args.result:
        args.result.write_text(json.dumps({"sent": sent, "skipped": duplicates}))


if __name__ == "__main__":
    main()
