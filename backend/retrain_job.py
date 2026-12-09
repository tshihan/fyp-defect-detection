"""The retraining job (Phase 6). Training takes about an hour, so review/retrain.py runs as a detached
background process. Its state lives in data/retrain_runs/job.json plus a log file, so it survives page
refreshes and backend restarts. It is started with sys.executable, so the backend must run from .venv."""
import json
import os
import re
import shlex
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from backend import settings
from backend.dataset_config import RETRAIN_RUNS_DIR

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_EPOCH = re.compile(r"^\s*(\d+)/(\d+)\s+[\d.]+G\s", re.M)  # Ultralytics progress line: "  13/30   8.38G ..."


def read():
    try:
        return json.loads(settings.RETRAIN_JOB.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def log_text(job) -> str:
    try:
        return Path(job["log"]).read_text(errors="replace")
    except FileNotFoundError:
        return ""


def exit_status(job):
    """Exit status written by the job's wrapper shell ('0', '1', 'stopped'), or None if not finished."""
    m = re.search(r"__EXIT__ (\S+)", log_text(job))
    return m.group(1) if m else None


def is_running(job) -> bool:
    if exit_status(job) is not None:
        return False
    try:
        done, _ = os.waitpid(job["pid"], os.WNOHANG)  # reaps it if it is our child
        return done == 0
    except ChildProcessError:  # started by an earlier process: just probe the pid
        try:
            os.kill(job["pid"], 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True


def start(domain: str, kind: str, epochs: int) -> dict:
    RETRAIN_RUNS_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now()
    log = RETRAIN_RUNS_DIR / f"{domain}_{kind}_{started:%Y-%m-%d_%H%M%S}.log"
    cmd = [sys.executable, "-u", "-m", "backend.review.retrain", "--domain", domain, "--epochs", str(epochs)]
    if kind == "control":
        cmd.append("--control")
    script = f'{shlex.join(cmd)} > {shlex.quote(str(log))} 2>&1; echo "__EXIT__ $?" >> {shlex.quote(str(log))}'
    proc = subprocess.Popen(["/bin/sh", "-c", script], cwd=settings.ROOT, start_new_session=True)
    job = {"pid": proc.pid, "domain": domain, "kind": kind, "epochs": epochs,
           "log": str(log), "started": started.isoformat(timespec="seconds")}
    settings.RETRAIN_JOB.write_text(json.dumps(job, indent=2))
    return job


def stop(job) -> None:
    try:
        os.killpg(job["pid"], signal.SIGTERM)
    except ProcessLookupError:
        pass
    with open(job["log"], "a") as f:
        f.write("\n__EXIT__ stopped\n")


def epoch(job):
    """(current, total) epoch from the log, or None before training starts or if it can't be parsed."""
    found = _EPOCH.findall(_ANSI.sub("", log_text(job)[-30000:]).replace("\r", "\n"))
    return (int(found[-1][0]), int(found[-1][1])) if found else None


def dismiss(job) -> None:
    """Hide a finished job's result card (kept in job.json so it stays hidden after a restart)."""
    settings.RETRAIN_JOB.write_text(json.dumps({**job, "dismissed": True}, indent=2))


def tail(job, n: int = 14) -> str:
    text = _ANSI.sub("", log_text(job)[-30000:])
    lines = [ln.rstrip() for ln in re.split(r"[\r\n]+", text) if ln.strip() and not ln.startswith("__EXIT__")]
    return "\n".join(lines[-n:])
