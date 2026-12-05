"""Shared setup for the Streamlit app: paths, Label Studio helpers, the retraining job, the sidebar
and the page header. The three pages (inspect, review, audit) import from here."""
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

from dataset_config import (  # importable via ui/__init__.py's path setup
    DATASETS,
    IMAGE_EXT,
    INPUT_IMAGES_DIR,
    REGISTRY_PATH,
    RETRAIN_RUNS_DIR,
    collected_reviews,
    current_model,
    domain_of,
    input_dir,
)

# ── Constants ──────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
MODULE1 = ROOT / "module1"
MODULE2 = ROOT / "module2"
# Everything per domain (UI label, Label Studio project, current model, input folder) comes from
# module2/dataset_config.py; these dicts are keyed by the sidebar label ("PCB", "Steel Surface").
LS_DOMAINS = {spec["label"]: domain for domain, spec in DATASETS.items()}
LS_PROJECTS = {spec["label"]: spec["ls_title"] for spec in DATASETS.values()}
# The current model is the promoted one in module1/models/registry.json, else the v1 *_best.pt
MODELS = {label: current_model(domain) for label, domain in LS_DOMAINS.items()}
INPUT_DIRS = {label: input_dir(domain) for label, domain in LS_DOMAINS.items()}
# Uploaded images are kept here (inside the repo) so Label Studio can still serve them for review
UPLOADS_DIR = INPUT_IMAGES_DIR / "uploads"
OUTPUT_DIR = MODULE1 / "output_images"
MODULE1_REPORTS_DIR = MODULE1 / "reports"

LS_PYTHON = ROOT / ".venv-labelstudio" / "bin" / "python"
LS_ENV = MODULE2 / ".env"
CORRECTIONS_DIR = MODULE2 / "corrections"

REGISTRY = json.loads(REGISTRY_PATH.read_text()) if REGISTRY_PATH.exists() else {}
RETRAIN_JOB = RETRAIN_RUNS_DIR / "job.json"

CSS = """
<style>
    .block-container { padding-top: 2.2rem !important; }
    [data-testid="stMain"] h2 { font-size: 1.35rem; padding-top: 0.4rem; }
    [data-testid="stMetric"] {
        border: 1px solid rgba(128, 128, 128, 0.25);
        border-radius: 8px;
        padding: 0.7rem 0.9rem;
    }
    [data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
    /* Review & Retrain sections: a segmented control (so buttons can switch section) drawn like st.tabs */
    .st-key-rr_section, .st-key-rr_section [data-testid="stButtonGroup"] { width: 100% !important; }
    .st-key-rr_section [data-testid="stButtonGroup"] { box-shadow: inset 0 -2px 0 rgba(49, 51, 63, 0.1); }
    .st-key-rr_section [data-baseweb="button-group"] { gap: 16px; flex-wrap: nowrap; border-radius: 0; }
    .st-key-rr_section button {
        background: transparent !important; border: none !important; border-radius: 0 !important;
        box-shadow: none !important; padding: 0 !important; margin: 0 !important;
        height: 40px; min-height: 40px; flex: 0 0 auto; color: inherit;
    }
    .st-key-rr_section button p { font-size: 14px; }
    .st-key-rr_section button:hover,
    .st-key-rr_section button[kind="segmented_controlActive"] { color: #2f5f8f !important; }
    .st-key-rr_section button[kind="segmented_controlActive"] { box-shadow: inset 0 -2px 0 #2f5f8f !important; }
</style>
"""


# ── Context shared by every page ───────────────────────────────────────────────
@dataclass
class Context:
    """What the sidebar selected; every page reads from this instead of the raw widgets."""
    label: str            # "PCB" / "Steel Surface"
    domain: str           # "pcb" / "steel"
    model_path: Path
    input_folder: Path
    conf_threshold: float
    ls_cfg: dict
    ls_online: bool


# ── Label Studio helpers ───────────────────────────────────────────────────────
def ls_config():
    """Label Studio URL + API token from module2/.env (created by start_labelstudio.sh).

    Environment variables take precedence, matching module2's load_env().
    """
    cfg = {"LS_URL": "http://localhost:8080"}
    if LS_ENV.exists():
        for line in LS_ENV.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                cfg[key.strip()] = value.strip()
    cfg.update({k: os.environ[k] for k in ("LS_URL", "LS_API_TOKEN") if k in os.environ})
    return cfg


@st.cache_data(ttl=10, show_spinner=False)
def ls_online(url, has_token):
    """Health check, cached for 10 s so widget changes don't ping Label Studio every time."""
    try:
        urllib.request.urlopen(url + "/health", timeout=2)
        return has_token
    except (urllib.error.URLError, OSError):
        return False


def ls_get(cfg, path):
    req = urllib.request.Request(
        cfg["LS_URL"] + path, headers={"Authorization": f"Token {cfg['LS_API_TOKEN']}"}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def _ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def review_progress(cfg, project_title, domain):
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


def run_ls_script(*args):
    """Run a module2 Label Studio script in .venv-labelstudio; returns (ok, combined output)."""
    if not LS_PYTHON.exists():
        return False, "Label Studio environment not found (.venv-labelstudio). See documentation_fyp2.md §2.2."
    proc = subprocess.run(
        [str(LS_PYTHON), *args], cwd=ROOT, capture_output=True, text=True, timeout=600
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


# ── Module 1 run / folder helpers ──────────────────────────────────────────────
def runs_for_domain(domain):
    """Module 1 runs (newest first) made with any version of this domain's model
    (pcb_best.pt, pcb_v2.pt, …)."""
    runs = []
    for run_dir in sorted(OUTPUT_DIR.iterdir(), reverse=True):
        results_path = run_dir / "results.json"
        if not results_path.exists():
            continue
        with open(results_path) as f:
            results = json.load(f)
        if results and domain_of(results[0].get("model")) == domain:
            runs.append((run_dir, results))
    return runs


def count_images(folder):
    return sum(p.suffix.lower() in IMAGE_EXT for p in folder.iterdir())


def input_folders(label):
    """Folders in module1/input_images/ for this model: e.g. pcb/, pcb_pool/, pcb_<anything>/."""
    domain = LS_DOMAINS[label]
    folders = sorted(
        p for p in INPUT_IMAGES_DIR.iterdir()
        if p.is_dir() and (p.name == domain or p.name.startswith(domain + "_"))
    ) if INPUT_IMAGES_DIR.exists() else []
    return folders or [INPUT_DIRS[label]]


def save_uploads(uploaded_files, label):
    """Write uploaded images to input_images/uploads/<domain>_<timestamp>/ and return that folder."""
    folder = UPLOADS_DIR / f"{LS_DOMAINS[label]}_{datetime.now():%Y-%m-%d_%H%M%S}"
    folder.mkdir(parents=True, exist_ok=True)
    for uf in uploaded_files:
        (folder / Path(uf.name).name).write_bytes(uf.getvalue())
    return folder


# ── Retraining job (Phase 6) ───────────────────────────────────────────────────
# Training takes ~1 h, so retrain.py runs as a detached background process. Its state lives in
# module2/retrain_runs/job.json + a log file, so it survives page refreshes and app restarts.
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def job_read():
    try:
        return json.loads(RETRAIN_JOB.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def job_log(job):
    try:
        return Path(job["log"]).read_text(errors="replace")
    except FileNotFoundError:
        return ""


def job_exit(job):
    """Exit status written by the job's wrapper shell ('0', '1', 'stopped'), or None if not finished."""
    m = re.search(r"__EXIT__ (\S+)", job_log(job))
    return m.group(1) if m else None


def job_running(job):
    if job_exit(job) is not None:
        return False
    try:
        done, _ = os.waitpid(job["pid"], os.WNOHANG)  # reaps it if it is our child
        return done == 0
    except ChildProcessError:  # started by an earlier app process — just probe the pid
        try:
            os.kill(job["pid"], 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True


def job_start(domain, kind, epochs):
    RETRAIN_RUNS_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now()
    log = RETRAIN_RUNS_DIR / f"{domain}_{kind}_{started:%Y-%m-%d_%H%M%S}.log"
    cmd = [sys.executable, "-u", "module2/retrain.py", "--domain", domain, "--epochs", str(epochs)]
    if kind == "control":
        cmd.append("--control")
    script = f'{shlex.join(cmd)} > {shlex.quote(str(log))} 2>&1; echo "__EXIT__ $?" >> {shlex.quote(str(log))}'
    proc = subprocess.Popen(["/bin/sh", "-c", script], cwd=ROOT, start_new_session=True)
    RETRAIN_JOB.write_text(json.dumps({
        "pid": proc.pid, "domain": domain, "kind": kind, "epochs": epochs,
        "log": str(log), "started": started.isoformat(timespec="seconds"),
    }, indent=2))


def job_stop(job):
    try:
        os.killpg(job["pid"], signal.SIGTERM)
    except ProcessLookupError:
        pass
    with open(job["log"], "a") as f:
        f.write("\n__EXIT__ stopped\n")


_EPOCH = re.compile(r"^\s*(\d+)/(\d+)\s+[\d.]+G\s", re.M)  # Ultralytics progress line: "  13/30   8.38G ..."


def job_epoch(job):
    """(current, total) epoch from the log, or None before training starts or if it can't be parsed."""
    found = _EPOCH.findall(_ANSI.sub("", job_log(job)[-30000:]).replace("\r", "\n"))
    return (int(found[-1][0]), int(found[-1][1])) if found else None


def job_dismiss(job):
    """Hide a finished job's result card (kept in job.json so it stays hidden after a restart)."""
    RETRAIN_JOB.write_text(json.dumps({**job, "dismissed": True}, indent=2))


def job_tail(job, n=14):
    text = _ANSI.sub("", job_log(job)[-30000:])
    lines = [ln.rstrip() for ln in re.split(r"[\r\n]+", text)
             if ln.strip() and not ln.startswith("__EXIT__")]
    return "\n".join(lines[-n:])


# ── Sidebar + page header ──────────────────────────────────────────────────────
def sidebar():
    """Settings shared by every page; returns the Context the pages read."""
    with st.sidebar:
        st.markdown("## Settings")

        label = st.selectbox(
            "Product",
            list(MODELS.keys()),
            help=" · ".join(f"{k} → {v.name}" for k, v in MODELS.items())
                 + " (the current version from module1/models/registry.json). "
                   "Every page shows this product's model, runs and reports.",
            key="product",
        )
        domain = LS_DOMAINS[label]

        folders = {p.name: p for p in input_folders(label)}
        folder = folders[st.selectbox(
            "Input folder",
            list(folders),
            format_func=lambda n: f"{n}  ({count_images(folders[n]) if folders[n].exists() else 0} images)",
            help="Folders in module1/input_images/ for this product, e.g. the sample images "
                 "or the production pool (*_pool) used for retraining.",
            key=f"input_folder_{domain}",
        )]

        # Speed + suggested threshold of the current model (module1/benchmark_model.py → registry.json)
        bench = next((v.get("benchmark") for v in REGISTRY.get(domain, {}).get("versions", [])
                      if v["file"] == MODELS[label].name), None)
        suggested = bench["threshold"]["conf_slider"] if bench else 0.50

        conf = st.slider(
            "Confidence threshold",
            min_value=0.05,
            max_value=1.00,
            value=suggested,  # a different default per model → the slider resets when the model changes
            step=0.05,
            format="%.2f",
            help="Detections below this score are hidden. For runs you plan to send to review, "
                 "use 0.25 so doubtful boxes are kept.",
        )
        if bench:
            st.caption(f"Suggested: **{suggested:.2f}**, the best balance between catching defects and "
                       "avoiding false alarms on validation images.")

        st.divider()
        st.markdown("**Model**")
        st.caption(f"`{MODELS[label].name}`")
        if bench and bench.get("pipeline"):
            pipe, lat = bench["pipeline"], bench["latency"]
            verdict = ("within" if pipe["passed"] else "over") if pipe["complete"] else "incomplete vs"
            st.caption(
                f"~{pipe['total_median_ms'] / 1000:.2f} s per image end-to-end, {verdict} the "
                f"{pipe['total_budget_s']:.0f} s budget",
                help="Raw image → Label Studio confirmation, median of "
                     f"{pipe['images']} test images on {lat['machine']} ({bench['measured_at'][:10]}):\n\n"
                     + "\n".join(
                         f"- {s['stage']}: {s['median_ms']:.1f} ms"
                         + (f" (budget {s['budget_s']} s)" if s["budget_s"] else "")
                         if s["measured"] else f"- {s['stage']}: not measured"
                         for s in pipe["stages"])
                     + f"\n\nPDF report for {pipe['pdf_report_images']} images: {pipe['pdf_report_s']} s. "
                     "Measured with module1/benchmark_model.py.",
            )

        cfg = ls_config()
        online = ls_online(cfg["LS_URL"], "LS_API_TOKEN" in cfg)
        st.markdown("**Label Studio**")
        if online:
            st.badge("Online", icon=":material/check_circle:", color="green")
        else:
            st.badge("Offline", icon=":material/cloud_off:", color="orange")

    return Context(label, domain, MODELS[label], folder, conf, cfg, online)


def page_header(title, ctx, subtitle):
    """Page title plus one line of context, so it's always clear what the page is working on."""
    st.title(title)
    st.markdown(
        f":blue-badge[{ctx.label}] :gray-badge[Model {ctx.model_path.name}] "
        f":gray-badge[Threshold {ctx.conf_threshold:.2f}]  \n{subtitle}"
    )
