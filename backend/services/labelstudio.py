"""Label Studio access: config, health check, review progress and the review scripts that talk to it.
The browser never calls Label Studio itself, so its API token stays on the server."""
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from backend import settings
from backend.dataset_config import DATASETS, collected_reviews

HEALTH_TTL_S = 10
_health_cache: dict[tuple, tuple[float, bool]] = {}
_health_lock = threading.Lock()


def config() -> dict:
    """Label Studio URL + API token from data/.env (created by scripts/start_labelstudio.sh).
    Environment variables take precedence, matching the review scripts' load_env()."""
    cfg = {"LS_URL": "http://localhost:8080"}
    if settings.LS_ENV.exists():
        for line in settings.LS_ENV.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                cfg[key.strip()] = value.strip()
    cfg.update({k: os.environ[k] for k in ("LS_URL", "LS_API_TOKEN") if k in os.environ})
    return cfg


def is_online(cfg: dict | None = None) -> bool:
    """Health check cached for 10 s so repeated polling doesn't ping Label Studio every time.
    Online also requires an API token, since nothing useful works without one."""
    cfg = cfg or config()
    key = (cfg["LS_URL"], "LS_API_TOKEN" in cfg)
    with _health_lock:
        hit = _health_cache.get(key)
        if hit and time.monotonic() - hit[0] < HEALTH_TTL_S:
            return hit[1]
    try:
        urllib.request.urlopen(cfg["LS_URL"] + "/health", timeout=2)
        online = key[1]
    except (urllib.error.URLError, OSError):
        online = False
    with _health_lock:
        _health_cache[key] = (time.monotonic(), online)
    return online


def status() -> dict:
    cfg = config()
    return {"online": is_online(cfg), "url": cfg["LS_URL"]}


def ls_get(cfg: dict, path: str):
    req = urllib.request.Request(cfg["LS_URL"] + path, headers={"Authorization": f"Token {cfg['LS_API_TOKEN']}"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def review_progress(cfg: dict, project_title: str, domain: str):
    """(queued, reviewed, skipped, not yet collected) counts for review tasks in a project, or None if
    it doesn't exist. A reviewed task counts as not yet collected if no corrections export has it, or
    if it was edited in Label Studio after it was last collected."""
    projects = ls_get(cfg, "/api/projects/?page_size=100")["results"]
    project = next((p for p in projects if p["title"] == project_title), None)
    if project is None:
        return None
    tasks = ls_get(cfg, f"/api/tasks/?project={project['id']}&page_size=10000")["tasks"]
    review = [t for t in tasks if "review_reasons" in (t.get("data") or {})]
    reviewed = [t for t in review if t["total_annotations"] > 0]
    skipped = sum(t["total_annotations"] == 0 and t["cancelled_annotations"] > 0 for t in review)

    collected = collected_reviews(domain)
    # The task list has no annotation timestamps; the task's own updated_at lands a few ms after
    # its annotation is saved, so allow a margin before calling it a later edit
    new = sum(
        t["id"] not in collected
        or _ts(t["updated_at"]) > max(map(_ts, collected[t["id"]])) + timedelta(seconds=5)
        for t in reviewed
    )
    return len(review), len(reviewed), skipped, new


def progress(domain: str) -> dict:
    """Review progress for the dashboard: counts, or why there are none."""
    cfg = config()
    title = DATASETS[domain]["ls_title"]
    base = {"online": False, "project_found": False, "project_title": title, "queued": 0, "reviewed": 0,
            "skipped": 0, "remaining": 0, "not_collected": 0, "already_collected": 0}
    if not is_online(cfg):
        return base
    try:
        result = review_progress(cfg, title, domain)
    except (urllib.error.URLError, OSError, KeyError, ValueError):
        return base
    base["online"] = True
    if result is None:
        return base
    queued, reviewed, skipped, new = result
    return {**base, "project_found": True, "queued": queued, "reviewed": reviewed, "skipped": skipped,
            "remaining": queued - reviewed - skipped, "not_collected": new,
            "already_collected": max(reviewed - new, 0)}


def run_script(module: str, *args: str) -> tuple[bool, str]:
    """Run a backend/review script (given as a module name) in .venv-labelstudio; returns (ok, combined output)."""
    if not settings.LS_PYTHON.exists():
        return False, "Label Studio environment not found (.venv-labelstudio). See documentation_fyp2.md §2.2."
    proc = subprocess.run(
        [str(settings.LS_PYTHON), "-m", module, *args], cwd=settings.ROOT, capture_output=True, text=True, timeout=600
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()
