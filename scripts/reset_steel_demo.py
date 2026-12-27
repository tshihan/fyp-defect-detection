"""Preview or reset local Steel demo data after the 18 November checkpoint."""

import argparse
import json
import os
import re
from pathlib import Path
from shutil import move
from tempfile import mkdtemp
from urllib.parse import parse_qs, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
CUTOFF = "2026-11-18"
KEPT_IDS = set(range(1, 79))
PROJECT = "Steel Defect Review"


def config() -> tuple[str, str]:
    env_file = ROOT / "data/.env"
    values = {}
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    url = os.getenv("LS_URL", values.get("LS_URL", "http://localhost:8080"))
    token = os.getenv("LS_API_TOKEN", values.get("LS_API_TOKEN"))
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("This reset only supports a local Label Studio instance.")
    if not token:
        raise SystemExit("Set LS_API_TOKEN or configure it in data/.env.")
    return url, token


def read(client: httpx.Client, route: str, **params) -> dict:
    return client.get(route, params=params).raise_for_status().json()


def list_tasks(client: httpx.Client, project_id: int) -> list[dict]:
    first = read(client, "/api/tasks/", project=project_id, page=1, page_size=100)
    tasks = first["tasks"]
    page_size = len(tasks)
    total = first["total"]
    if page_size and total > page_size:
        for page in range(2, (total + page_size - 1) // page_size + 1):
            tasks.extend(read(client, "/api/tasks/", project=project_id, page=page, page_size=100)["tasks"])
    if len({task["id"] for task in tasks}) != total:
        raise SystemExit("Label Studio's task list changed during the preview. Run the command again.")
    return tasks


def upload_path(task: dict) -> Path | None:
    image = urlsplit((task.get("data") or {}).get("image") or "")
    if image.path != "/data/local-files/":
        return None
    relative = parse_qs(image.query).get("d", [None])[0]
    return (ROOT / relative).resolve() if relative else None


def folders_for_reset(removed_tasks: list[dict], kept_tasks: list[dict]) -> list[Path]:
    linked_runs = {(task.get("data") or {}).get("source_run") for task in removed_tasks}
    kept_runs = {(task.get("data") or {}).get("source_run") for task in kept_tasks}
    kept_images = {path for task in kept_tasks if (path := upload_path(task))}
    candidates = []
    for run in sorted((ROOT / "data/output_images").glob("*")):
        if not run.is_dir() or run.is_symlink():
            continue
        results = run / "results.json"
        rows = json.loads(results.read_text()) if results.is_file() else []
        stamp = run.name[:10]
        is_steel = any("steel" in (row.get("model") or "").lower() for row in rows)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp) and stamp > CUTOFF and run.name not in kept_runs and (
            is_steel or run.name in linked_runs
        ):
            candidates.append(run)
        else:
            kept_images.update((ROOT / row["image_path"]).resolve() for row in rows if row.get("image_path"))

    for folder in sorted((ROOT / "data/input_images/uploads").glob("steel_*")):
        if not folder.is_dir() or folder.is_symlink():
            continue
        stamp = folder.name.removeprefix("steel_")[:10]
        if (re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp) and stamp > CUTOFF
                and not any(image.is_relative_to(folder) for image in kept_images)):
            candidates.append(folder)
    return candidates


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Permanently delete listed tasks and move listed folders aside")
    args = parser.parse_args()
    url, token = config()
    with httpx.Client(base_url=url, headers={"Authorization": f"Token {token}"}, timeout=15, trust_env=False) as client:
        listing = read(client, "/api/projects/", page_size=100)
        projects = listing["results"]
        if listing.get("next"):
            raise SystemExit("The local Label Studio project list exceeds one page. The reset has made no changes.")
        matches = [p for p in projects if p["title"] == PROJECT]
        if len(matches) != 1:
            raise SystemExit(f"Expected exactly one local project named {PROJECT!r}.")
        project_id = matches[0]["id"]
        by_project = {p["id"]: list_tasks(client, p["id"]) for p in projects}
        tasks = by_project[project_id]
        if not KEPT_IDS.issubset({task["id"] for task in tasks}):
            raise SystemExit("The Steel project does not contain all original task IDs 1–78. The reset has made no changes.")
        removed = sorted((task for task in tasks if task["id"] not in KEPT_IDS), key=lambda task: task["id"])
        kept = [task for pid, group in by_project.items() for task in group if pid != project_id or task["id"] in KEPT_IDS]
        folders = folders_for_reset(removed, kept)
        print(f"Preserving tasks 1–78 in {PROJECT} and inspection output through {CUTOFF}.")
        print(f"Label Studio tasks to delete: {len(removed)}")
        for task in removed:
            filename = (task.get("data") or {}).get("filename", "unnamed image")
            print(f"  #{task['id']} · {filename} · {task.get('total_annotations', 0)} submitted annotations")
        print(f"Steel folders to remove from the app: {len(folders)}")
        for folder in folders:
            print(f"  {folder.relative_to(ROOT)}")
        if not args.apply:
            print("Preview only. Add --apply to perform this reset.")
            return

        for task in removed:
            client.delete(f"/api/tasks/{task['id']}/").raise_for_status()
            print(f"Deleted Label Studio task #{task['id']}.")
        remaining = {task["id"] for task in list_tasks(client, project_id)}
        if remaining != KEPT_IDS:
            raise SystemExit("Steel tasks changed during the reset. Review the task list before moving folders.")
        if folders:
            backup_root = ROOT / "data/reset_backups"
            backup_root.mkdir(exist_ok=True)
            backup = Path(mkdtemp(prefix="steel-", dir=backup_root))
            for folder in folders:
                target = backup / folder.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                move(folder, target)
            print(f"Removed folders can be recovered from {backup.relative_to(ROOT)}.")


if __name__ == "__main__":
    try:
        main()
    except (httpx.HTTPError, OSError, ValueError) as exc:
        raise SystemExit(f"Reset stopped: {exc}") from exc
