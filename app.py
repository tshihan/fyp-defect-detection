import os
import re
import sys
import json
import time
import io
import shlex
import signal
import zipfile
import subprocess
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import altair as alt
import cv2
import pandas as pd
import streamlit as st
from PIL import Image
from ultralytics import YOLO

# ── Module 1 path setup ────────────────────────────────────────────────────────
_ROOT = Path(__file__).parent
_MODULE1 = _ROOT / "module1"
sys.path.insert(0, str(_MODULE1))

from predict_batch_images import predict_batch  # noqa: E402
from generate_report import generate_report      # noqa: E402

# ── Module 2 path setup ────────────────────────────────────────────────────────
# select_for_review is stdlib-only, so it runs here; the Label Studio scripts need the
# SDK in .venv-labelstudio and are run as subprocesses instead.
_MODULE2 = _ROOT / "module2"
sys.path.insert(0, str(_MODULE2))

from select_for_review import (  # noqa: E402
    DEFAULT_ACCEPT_MIN,
    DEFAULT_REVIEW_MIN,
    DEFAULT_SPOT_CHECK,
    build_queue_file,
    run_warnings,
    select_for_review,
)
from dataset_config import REGISTRY_PATH, RETRAIN_RUNS_DIR  # noqa: E402

# ── Module 3 path setup ────────────────────────────────────────────────────────
sys.path.insert(0, str(_ROOT / "module3"))
from audit_data import (  # noqa: E402
    latest_comparison,
    load_audit_trail,
    load_detection_log,
    load_model_history,
)
from export_audit import boxes_json, csv_text, export_all  # noqa: E402
from generate_audit_report import REPORTS_DIR, generate_audit_report  # noqa: E402
from retrain import (  # noqa: E402  (ultralytics is only imported when training)
    MAX_CLASS_AP50_DROP,
    MAX_MAP50_DROP,
    MIN_CLASS_BOXES,
    latest_control,
    load_registry,
    new_corrections,
    plan_dataset,
)

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Defect Detection Pipeline",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── CSS ────────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <style>
        .badge {
            display: inline-block;
            padding: 2px 10px;
            border-radius: 20px;
            font-size: 0.75rem;
            font-weight: 600;
            margin-bottom: 0.6rem;
        }
        .badge-blue  { background:#dbeafe; color:#1d4ed8; }
        .badge-gray  { background:#f3f4f6; color:#6b7280; }

        div[data-testid="metric-container"] {
            background: #ffffff;
            border: 1px solid #dde3ec;
            border-radius: 10px;
            padding: 0.8rem 1rem;
        }
        .block-container { padding-top: 1.8rem !important; }
        .status-pill {
            display: inline-block;
            border-radius: 20px;
            padding: 3px 12px;
            font-size: 0.78rem;
            font-weight: 600;
            margin-bottom: 6px;
        }
        .pill-green { background:#dcfce7; color:#15803d; }
        .pill-blue  { background:#dbeafe; color:#1d4ed8; }
        .pill-gray  { background:#f3f4f6; color:#6b7280; }
        .coming-soon-box {
            background: #f9fafb;
            border: 2px dashed #d1d5db;
            border-radius: 10px;
            padding: 2rem;
            text-align: center;
            color: #9ca3af;
            margin-bottom: 1.2rem;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Constants ──────────────────────────────────────────────────────────────────
_MODELS = {
    "PCB": _MODULE1 / "models" / "pcb_best.pt",
    "Steel Surface": _MODULE1 / "models" / "steel_best.pt",
}
_INPUT_DIRS = {
    "PCB": _MODULE1 / "input_images" / "pcb",
    "Steel Surface": _MODULE1 / "input_images" / "steel",
}
_INPUT_ROOT = _MODULE1 / "input_images"
# Uploaded images are kept here (inside the repo) so Label Studio can still serve them for review
_UPLOADS_DIR = _INPUT_ROOT / "uploads"
_OUTPUT_DIR = _MODULE1 / "output_images"
_REPORTS_DIR = _MODULE1 / "reports"
_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"}

_LS_PYTHON = _ROOT / ".venv-labelstudio" / "bin" / "python"
_LS_ENV = _MODULE2 / ".env"
_CORRECTIONS_DIR = _MODULE2 / "corrections"
_LS_PROJECTS = {"PCB": "PCB Defect Review", "Steel Surface": "Steel Defect Review"}
_LS_DOMAINS = {"PCB": "pcb", "Steel Surface": "steel"}

# Phase 6: the current model per domain comes from module1/models/registry.json (written by
# module2/retrain.py when a retrained model is promoted); fall back to the v1 *_best.pt files.
_REGISTRY = json.loads(REGISTRY_PATH.read_text()) if REGISTRY_PATH.exists() else {}
_MODELS = {
    label: _MODULE1 / "models" / _REGISTRY.get(domain, {}).get("current", _MODELS[label].name)
    for label, domain in _LS_DOMAINS.items()
}
_RETRAIN_JOB = RETRAIN_RUNS_DIR / "job.json"

# ── Session state ──────────────────────────────────────────────────────────────
for _key in ("batch_results", "pipeline_results", "pipeline_report_path",
             "rq_send_log", "rq_collect_log"):
    if _key not in st.session_state:
        st.session_state[_key] = None


# ── Module 2 helpers ───────────────────────────────────────────────────────────
def _ls_config():
    """Label Studio URL + API token from module2/.env (created by start_labelstudio.sh).

    Environment variables take precedence, matching module2's load_env().
    """
    cfg = {"LS_URL": "http://localhost:8080"}
    if _LS_ENV.exists():
        for line in _LS_ENV.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                cfg[key.strip()] = value.strip()
    cfg.update({k: os.environ[k] for k in ("LS_URL", "LS_API_TOKEN") if k in os.environ})
    return cfg


def _ls_online(cfg):
    try:
        urllib.request.urlopen(cfg["LS_URL"] + "/health", timeout=2)
        return "LS_API_TOKEN" in cfg
    except (urllib.error.URLError, OSError):
        return False


def _ls_get(cfg, path):
    req = urllib.request.Request(
        cfg["LS_URL"] + path, headers={"Authorization": f"Token {cfg['LS_API_TOKEN']}"}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def _review_progress(cfg, project_title):
    """(queued, reviewed, skipped) counts for review tasks in a project, or None if it doesn't exist."""
    projects = _ls_get(cfg, "/api/projects/?page_size=100")["results"]
    project = next((p for p in projects if p["title"] == project_title), None)
    if project is None:
        return None
    tasks = _ls_get(cfg, f"/api/tasks/?project={project['id']}&page_size=10000")["tasks"]
    review = [t for t in tasks if "review_reasons" in (t.get("data") or {})]
    reviewed = sum(t["total_annotations"] > 0 for t in review)
    skipped = sum(t["total_annotations"] == 0 and t["cancelled_annotations"] > 0 for t in review)
    return len(review), reviewed, skipped


def _run_ls_script(*args):
    """Run a module2 Label Studio script in .venv-labelstudio; returns (ok, combined output)."""
    if not _LS_PYTHON.exists():
        return False, "Label Studio environment not found (.venv-labelstudio). See documentation_fyp2.md §2.2."
    proc = subprocess.run(
        [str(_LS_PYTHON), *args], cwd=_ROOT, capture_output=True, text=True, timeout=600
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


def _runs_for_domain(domain):
    """Module 1 runs (newest first) made with any version of this domain's model
    (pcb_best.pt, pcb_v2.pt, …) — same name rule export_to_labelstudio uses."""
    runs = []
    for run_dir in sorted(_OUTPUT_DIR.iterdir(), reverse=True):
        results_path = run_dir / "results.json"
        if not results_path.exists():
            continue
        with open(results_path) as f:
            results = json.load(f)
        if results and domain in (results[0].get("model") or "").lower():
            runs.append((run_dir, results))
    return runs


def _count_images(folder):
    return sum(p.suffix.lower() in _IMAGE_EXT for p in folder.iterdir())


def _input_folders(model_choice):
    """Folders in module1/input_images/ for this model: e.g. pcb/, pcb_pool/, pcb_<anything>/."""
    domain = _LS_DOMAINS[model_choice]
    folders = sorted(
        p for p in _INPUT_ROOT.iterdir()
        if p.is_dir() and (p.name == domain or p.name.startswith(domain + "_"))
    ) if _INPUT_ROOT.exists() else []
    return folders or [_INPUT_DIRS[model_choice]]


def _save_uploads(uploaded_files, model_choice):
    """Write uploaded images to input_images/uploads/<domain>_<timestamp>/ and return that folder."""
    folder = _UPLOADS_DIR / f"{_LS_DOMAINS[model_choice]}_{datetime.now():%Y-%m-%d_%H%M%S}"
    folder.mkdir(parents=True, exist_ok=True)
    for uf in uploaded_files:
        (folder / Path(uf.name).name).write_bytes(uf.getvalue())
    return folder


# ── Retraining job (Phase 6) ───────────────────────────────────────────────────
# Training takes ~1 h, so retrain.py runs as a detached background process. Its state lives in
# module2/retrain_runs/job.json + a log file, so it survives page refreshes and app restarts.
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _job_read():
    try:
        return json.loads(_RETRAIN_JOB.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _job_log(job):
    try:
        return Path(job["log"]).read_text(errors="replace")
    except FileNotFoundError:
        return ""


def _job_exit(job):
    """Exit status written by the job's wrapper shell ('0', '1', 'stopped'), or None if not finished."""
    m = re.search(r"__EXIT__ (\S+)", _job_log(job))
    return m.group(1) if m else None


def _job_running(job):
    if _job_exit(job) is not None:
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


def _job_start(domain, kind, epochs):
    RETRAIN_RUNS_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now()
    log = RETRAIN_RUNS_DIR / f"{domain}_{kind}_{started:%Y-%m-%d_%H%M%S}.log"
    cmd = [sys.executable, "-u", "module2/retrain.py", "--domain", domain, "--epochs", str(epochs)]
    if kind == "control":
        cmd.append("--control")
    script = f'{shlex.join(cmd)} > {shlex.quote(str(log))} 2>&1; echo "__EXIT__ $?" >> {shlex.quote(str(log))}'
    proc = subprocess.Popen(["/bin/sh", "-c", script], cwd=_ROOT, start_new_session=True)
    _RETRAIN_JOB.write_text(json.dumps({
        "pid": proc.pid, "domain": domain, "kind": kind, "epochs": epochs,
        "log": str(log), "started": started.isoformat(timespec="seconds"),
    }, indent=2))


def _job_stop(job):
    try:
        os.killpg(job["pid"], signal.SIGTERM)
    except ProcessLookupError:
        pass
    with open(job["log"], "a") as f:
        f.write("\n__EXIT__ stopped\n")


def _job_tail(job, n=14):
    text = _ANSI.sub("", _job_log(job)[-30000:])
    lines = [ln.rstrip() for ln in re.split(r"[\r\n]+", text)
             if ln.strip() and not ln.startswith("__EXIT__")]
    return "\n".join(lines[-n:])


def _fmt_change(base, new, key):
    return f"{base[key]:.3f} → {new[key]:.3f} ({new[key] - base[key]:+.3f})"


# ═══════════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown("## ⚙️ Pipeline Settings")
    st.divider()

    model_choice = st.selectbox(
        "Detection Model",
        list(_MODELS.keys()),
        help=" · ".join(f"{k} → {v.name}" for k, v in _MODELS.items())
             + " (the current version from module1/models/registry.json)",
    )

    _folders = {p.name: p for p in _input_folders(model_choice)}
    input_folder = _folders[st.selectbox(
        "Input Folder",
        list(_folders),
        format_func=lambda n: f"{n}  ({_count_images(_folders[n]) if _folders[n].exists() else 0} images)",
        help="Folders in module1/input_images/ for this model, e.g. the sample images "
             "or the production pool (*_pool) used for retraining.",
    )]

    # Speed + suggested threshold of the current model (module1/benchmark_model.py → registry.json)
    _bench = next((v.get("benchmark") for v in _REGISTRY.get(_LS_DOMAINS[model_choice], {}).get("versions", [])
                   if v["file"] == _MODELS[model_choice].name), None)
    _suggested = _bench["threshold"]["conf_slider"] if _bench else 0.50

    conf_threshold = st.slider(
        "Confidence Threshold",
        min_value=0.05,
        max_value=1.00,
        value=_suggested,  # a different default per model → the slider resets when the model changes
        step=0.05,
        format="%.2f",
        help="Detections below this score are suppressed.",
    )
    if _bench:
        st.caption(f"Suggested: **{_suggested:.2f}** — best balance between catching defects and "
                   "avoiding false alarms on validation images.")

    st.divider()
    st.markdown("**System Status**")
    st.markdown(
        f'<span class="status-pill pill-green">🟢 Model Ready · {model_choice}</span>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<span class="status-pill pill-blue">🔵 Module 1 Active</span>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<span class="status-pill pill-green">🟢 Label Studio Online</span>'
        if _ls_online(_ls_config()) else
        '<span class="status-pill pill-gray">⚪ Label Studio Offline</span>',
        unsafe_allow_html=True,
    )

    st.divider()
    st.markdown("**Loaded Weights**")
    st.caption(f"`{_MODELS[model_choice].name}`")
    if _bench and _bench.get("pipeline"):
        _pipe, _lat = _bench["pipeline"], _bench["latency"]
        _verdict = ("✅ within" if _pipe["passed"] else "❌ over") if _pipe["complete"] else "⚠️ incomplete vs"
        st.caption(
            f"⚡ ~{_pipe['total_median_ms'] / 1000:.2f} s per image end-to-end · {_verdict} "
            f"{_pipe['total_budget_s']:.0f} s budget",
            help="Raw image → Label Studio confirmation, median of "
                 f"{_pipe['images']} test images on {_lat['machine']} ({_bench['measured_at'][:10]}):\n\n"
                 + "\n".join(
                     f"- {s['stage']}: {s['median_ms']:.1f} ms"
                     + (f" (budget {s['budget_s']} s)" if s["budget_s"] else "")
                     if s["measured"] else f"- {s['stage']}: not measured"
                     for s in _pipe["stages"])
                 + f"\n\nPDF report for {_pipe['pdf_report_images']} images: {_pipe['pdf_report_s']} s. "
                 "Measured with module1/benchmark_model.py.",
        )
    st.markdown("**Input Dataset**")
    st.caption(f"`input_images/{input_folder.name}/`")


# ═══════════════════════════════════════════════════════════════════════════════
# HEADER
# ═══════════════════════════════════════════════════════════════════════════════
st.markdown("# 🔍 Industrial Defect Detection Pipeline")
st.markdown(
    f"**Module 1 — Batch Inference & Conveyor Simulation** · "
    f"Model: `{_MODELS[model_choice].name}` · Threshold: `{conf_threshold:.0%}`"
)
st.divider()


# ═══════════════════════════════════════════════════════════════════════════════
# MODULE 1
# ═══════════════════════════════════════════════════════════════════════════════
st.markdown(
    '<span class="badge badge-blue">MODULE 1 — INFERENCE PIPELINE</span>',
    unsafe_allow_html=True,
)

tab1, tab2, tab3 = st.tabs([
    "📦 Predict Batch Images",
    "🏭 Simulate Conveyor",
    "🔗 Run Inference Pipeline",
])


# ── Tab 1: Batch Predict ───────────────────────────────────────────────────────
with tab1:
    st.markdown("#### Batch Image Prediction")
    st.caption(
        "Run YOLO inference on the selected input folder or your own uploaded images "
        "(uploads are kept in `module1/input_images/uploads/` so they can be reviewed). "
        "Results are saved to `module1/output_images/`."
    )

    uploaded_files = st.file_uploader(
        "Upload custom images (leave empty to use the selected input folder)",
        type=["jpg", "jpeg", "png", "bmp", "tiff"],
        accept_multiple_files=True,
        key="batch_uploader",
    )

    # Show thumbnails for uploaded files (Streamlit's file_uploader shows a generic
    # icon for files; display the actual images here so it's clear what was uploaded)
    if uploaded_files:
        preview_cols = 8
        cols = st.columns(preview_cols, gap="small")
        for i, uf in enumerate(uploaded_files):
            try:
                # UploadedFile behaves like a file-like object; open with PIL
                img = Image.open(uf)
                cols[i % preview_cols].image(img, caption=uf.name, width=120)
            except Exception:
                # Fall back to name if the preview fails for any reason
                cols[i % preview_cols].write(uf.name)
            finally:
                # Reset stream position so the file can be read again later
                try:
                    uf.seek(0)
                except Exception:
                    pass

    run_batch = st.button("▶ Run Batch Inference", type="primary", key="run_batch")

    if run_batch:
        input_dir = _save_uploads(uploaded_files, model_choice) if uploaded_files else input_folder

        with st.spinner(f"Running {model_choice} inference…"):
            results = predict_batch(
                str(_MODELS[model_choice]),
                str(input_dir),
                conf_threshold,
                str(_OUTPUT_DIR),
            )

        if results:
            st.session_state.batch_results = results
        else:
            st.error("No images found in the selected input folder.")

    if st.session_state.batch_results:
        results = st.session_state.batch_results
        total_defects = sum(len(r["detections"]) for r in results)
        total_time = sum(r["processing_time_s"] for r in results)
        all_confs = [d["confidence"] for r in results for d in r["detections"]]
        mean_conf = sum(all_confs) / len(all_confs) if all_confs else 0.0

        m1, m2, m3, m4 = st.columns(4, gap="small")
        with m1:
            st.metric("Images Processed", len(results))
        with m2:
            st.metric("Total Defects Found", total_defects)
        with m3:
            st.metric("Processing Time", f"{total_time:.2f} s")
        with m4:
            st.metric("Mean Confidence", f"{mean_conf:.1%}" if all_confs else "—")

        st.markdown("---")
        st.markdown("**Annotated Results**")

        COLS = 3
        for i in range(0, len(results), COLS):
            batch = results[i : i + COLS]
            cols = st.columns(COLS, gap="small")
            for col, r in zip(cols, batch):
                with col:
                    img = Image.open(r["output_path"])
                    n = len(r["detections"])
                    status = "🔴 DEFECT" if n else "🟢 PASS"
                    classes = ", ".join(sorted({d["class"] for d in r["detections"]})) or "—"
                    st.image(
                        img,
                        caption=f"{r['filename'][:28]} · {status} · {n} · {classes}",
                        width="stretch",
                    )

        with st.expander("Raw results JSON"):
            st.json(results)


# ── Tab 2: Conveyor Simulation ─────────────────────────────────────────────────
with tab2:
    st.markdown("#### Conveyor Belt Simulation")
    st.caption(
        "Streams images through the detector one by one, mimicking a real-time conveyor "
        "inspection line. Inference runs live on each frame."
    )

    fps = st.slider(
        "Inspection Speed (images / sec)",
        min_value=0.5,
        max_value=5.0,
        value=1.0,
        step=0.5,
        key="conveyor_fps",
    )

    run_conveyor = st.button("▶ Start Conveyor", type="primary", key="run_conveyor")

    if run_conveyor:
        input_dir = input_folder
        image_paths = sorted(
            p for p in input_dir.iterdir() if p.suffix.lower() in _IMAGE_EXT
        )

        if not image_paths:
            st.error("No images found in the input folder.")
        else:
            model = YOLO(str(_MODELS[model_choice]))
            delay = 1.0 / fps
            is_pcb = "pcb" in _MODELS[model_choice].stem.lower()

            header_slot = st.empty()
            img_slot = st.empty()
            status_slot = st.empty()
            prog = st.progress(0)

            pass_count = fail_count = 0

            for idx, img_path in enumerate(image_paths):
                img_bgr = cv2.imread(str(img_path))
                img_for_model = (
                    cv2.cvtColor(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
                    if is_pcb else img_bgr
                )

                result = model.predict(
                    img_for_model, conf=conf_threshold, save=False, verbose=False
                )[0]
                annotated = cv2.cvtColor(result.plot(img=img_bgr), cv2.COLOR_BGR2RGB)

                n = len(result.boxes)
                if n:
                    fail_count += 1
                else:
                    pass_count += 1

                header_slot.markdown(
                    f"**[{idx+1}/{len(image_paths)}]** `{img_path.name}` · "
                    f"🟢 PASS: {pass_count} · 🔴 FAIL: {fail_count}"
                )

                if n:
                    classes = ", ".join(
                        sorted({result.names[int(b.cls)] for b in result.boxes})
                    )
                    status_slot.error(
                        f"🔴 DEFECT DETECTED — {n} instance(s) · Classes: {classes}"
                    )
                else:
                    status_slot.success("🟢 PASS — No defects detected")

                img_slot.image(annotated, caption=img_path.name, width=500)
                prog.progress((idx + 1) / len(image_paths))
                time.sleep(delay)

            header_slot.markdown(
                f"**Simulation complete** · {len(image_paths)} images processed · "
                f"🟢 PASS: {pass_count} · 🔴 FAIL: {fail_count}"
            )
            status_slot.empty()


# ── Tab 3: Inference Pipeline ──────────────────────────────────────────────────
with tab3:
    st.markdown("#### End-to-End Inference Pipeline")
    st.caption(
        "Runs batch inference on the full dataset, then generates a structured PDF audit "
        "report. The report is also available to download directly from this page."
    )

    run_pipeline = st.button("▶ Run Full Pipeline", type="primary", key="run_pipeline")

    if run_pipeline:
        input_dir = input_folder
        model_path = _MODELS[model_choice]

        with st.spinner("Step 1 / 2 — Running batch inference…"):
            results = predict_batch(
                str(model_path), str(input_dir), conf_threshold, str(_OUTPUT_DIR)
            )

        if not results:
            st.error("No images processed. Check the input folder.")
        else:
            st.success(f"Inference complete — {len(results)} images processed.")

            with st.spinner("Step 2 / 2 — Generating PDF report…"):
                report_path = generate_report(
                    results, str(input_dir), str(_REPORTS_DIR), model_path.stem
                )

            st.session_state.pipeline_results = results
            st.session_state.pipeline_report_path = report_path

    if st.session_state.pipeline_results:
        results = st.session_state.pipeline_results
        total_defects = sum(len(r["detections"]) for r in results)
        total_time = sum(r["processing_time_s"] for r in results)
        all_confs = [d["confidence"] for r in results for d in r["detections"]]
        mean_conf = sum(all_confs) / len(all_confs) if all_confs else 0.0

        m1, m2, m3, m4 = st.columns(4, gap="small")
        with m1:
            st.metric("Images Processed", len(results))
        with m2:
            st.metric("Total Defects Found", total_defects)
        with m3:
            st.metric("Processing Time", f"{total_time:.2f} s")
        with m4:
            st.metric("Mean Confidence", f"{mean_conf:.1%}" if all_confs else "—")

        if st.session_state.pipeline_report_path:
            report_path = Path(st.session_state.pipeline_report_path)
            st.info(f"PDF report saved → `{report_path.name}`")
            with open(report_path, "rb") as f:
                st.download_button(
                    "📄 Download PDF Report",
                    f.read(),
                    file_name=report_path.name,
                    mime="application/pdf",
                    type="primary",
                )

        with st.expander("Raw results JSON"):
            st.json(results)


st.divider()


# ═══════════════════════════════════════════════════════════════════════════════
# MODULE 2
# ═══════════════════════════════════════════════════════════════════════════════
st.markdown(
    '<span class="badge badge-blue">MODULE 2 — HUMAN-IN-THE-LOOP CORRECTION</span>',
    unsafe_allow_html=True,
)

ls_cfg = _ls_config()
ls_online = _ls_online(ls_cfg)
if not ls_online:
    st.warning(
        "Label Studio is not running. Start everything with `./start_all.sh` "
        "(or `./module2/start_labelstudio.sh`), then refresh this page."
    )

tab4, tab5, tab6 = st.tabs(
    ["📋 Review Queue", "✅ Review Progress & Corrections", "🔁 Retrain Model"]
)


# ── Tab 4: Review Queue ────────────────────────────────────────────────────────
with tab4:
    st.markdown("#### Build the Review Queue")
    st.caption(
        "Pick a Module 1 run, choose which confidence counts as doubtful, then send the "
        "flagged images to Label Studio with the model's boxes pre-drawn for correction."
    )

    runs = _runs_for_domain(_LS_DOMAINS[model_choice])
    if not runs:
        st.info(
            f"No {model_choice} runs found. Go to **Predict Batch Images** above, set the "
            f"sidebar Confidence Threshold to **{DEFAULT_REVIEW_MIN:.2f}**, and run inference "
            "on an input folder (e.g. the production pool) or uploaded images."
        )
    else:
        run_dir, results = runs[st.selectbox(
            "Module 1 run",
            range(len(runs)),
            format_func=lambda i: (
                f"{runs[i][0].name} · "
                f"{Path(runs[i][1][0].get('image_path', '?')).parent.name} · "
                f"{len(runs[i][1])} images · "
                f"conf ≥ {runs[i][1][0].get('conf_threshold', '?')}"
            ),
            key="rq_run",
        )]

        c1, c2, c3 = st.columns([2, 1, 1], gap="medium")
        with c1:
            review_min, accept_min = st.slider(
                "Doubtful confidence range",
                min_value=0.05,
                max_value=1.00,
                value=(DEFAULT_REVIEW_MIN, DEFAULT_ACCEPT_MIN),
                step=0.05,
                format="%.2f",
                help="Boxes in this range send their image to review. Below it: ignored as "
                     "noise. Above it: trusted.",
                key="rq_band",
            )
        with c2:
            spot_check = st.slider(
                "Random spot check",
                min_value=0,
                max_value=30,
                value=int(DEFAULT_SPOT_CHECK * 100),
                step=1,
                format="%d%%",
                help="Share of auto-accepted images reviewed anyway, to catch missed defects.",
                key="rq_spot",
            ) / 100
        with c3:
            seed = int(st.number_input("Random seed", value=42, step=1, key="rq_seed"))

        manual = st.multiselect(
            "Always send these images (manual flag)",
            [r["filename"] for r in results],
            key=f"rq_manual_{run_dir.name}",
        )

        if review_min >= accept_min:
            st.error("The lower end of the doubtful range must be below the upper end.")
        else:
            for warning in run_warnings(results, review_min, manual):
                st.warning(warning)
            missing = [r["filename"] for r in results
                       if r.get("image_path") and not Path(r["image_path"]).exists()]
            if missing:
                st.warning(
                    f"{len(missing)} original image(s) no longer exist (moved or deleted, or "
                    "uploaded before uploads were kept) and will be skipped. Re-run inference."
                )

            queue, accepted = select_for_review(
                results, review_min, accept_min, spot_check, manual, seed
            )

            m1, m2, m3, m4 = st.columns(4, gap="small")
            with m1:
                st.metric("Flagged for Review", f"{len(queue)} / {len(results)}")
            with m2:
                st.metric("Low Confidence", sum("low_confidence" in q["reasons"] for q in queue))
            with m3:
                st.metric("Spot Check", sum("spot_check" in q["reasons"] for q in queue))
            with m4:
                st.metric("Auto-accepted", len(accepted))

            if queue:
                st.markdown("---")
                st.markdown("**Flagged Images** — untick any you don't want to send")
                output_paths = {r["filename"]: r["output_path"] for r in results}
                send = {}
                COLS = 4
                for i in range(0, len(queue), COLS):
                    cols = st.columns(COLS, gap="small")
                    for col, item in zip(cols, queue[i : i + COLS]):
                        with col:
                            if Path(output_paths[item["filename"]]).exists():
                                st.image(output_paths[item["filename"]], width="stretch")
                            min_conf = (f"{item['min_confidence']:.2f}"
                                        if item["min_confidence"] is not None else "—")
                            send[item["filename"]] = st.checkbox(
                                f"{item['filename'][:22]} · min {min_conf}",
                                value=True,
                                help=", ".join(item["reasons"]),
                                key=f"rq_send_{run_dir.name}_{item['filename']}",
                            )
                            st.caption(", ".join(item["reasons"]))

                to_send = [q for q in queue if send[q["filename"]]]
                excluded = [q["filename"] for q in queue if not send[q["filename"]]]

                b1, b2 = st.columns([1, 1], gap="small")
                with b1:
                    send_clicked = st.button(
                        f"📤 Send {len(to_send)} image(s) to Label Studio",
                        type="primary",
                        disabled=not ls_online or not to_send,
                        key="rq_send_btn",
                    )
                with b2:
                    st.link_button("Open Label Studio ↗", ls_cfg["LS_URL"], key="rq_open_ls_1")

                if send_clicked:
                    queue_path = run_dir / "review_queue.json"
                    queue_file = build_queue_file(
                        run_dir / "results.json", len(results), to_send, accepted,
                        review_min, accept_min, spot_check, seed, excluded,
                    )
                    with open(queue_path, "w") as f:
                        json.dump(queue_file, f, indent=2)
                    with st.spinner("Sending to Label Studio…"):
                        ok, log = _run_ls_script(
                            "module2/export_to_labelstudio.py", "--queue", str(queue_path)
                        )
                    st.session_state.rq_send_log = (ok, log)

                if st.session_state.rq_send_log:
                    ok, log = st.session_state.rq_send_log
                    (st.success if ok else st.error)(
                        "Sent — open Label Studio to start reviewing." if ok else "Export failed."
                    )
                    st.code(log, language=None)


# ── Tab 5: Review Progress & Corrections ───────────────────────────────────────
with tab5:
    st.markdown("#### Review Progress & Corrections")
    st.caption(
        "Track how many flagged images have been reviewed in Label Studio, then collect the "
        "submitted corrections as a YOLO dataset in `module2/corrections/`."
    )

    project_title = _LS_PROJECTS[model_choice]
    progress = _review_progress(ls_cfg, project_title) if ls_online else None

    if ls_online and progress is None:
        st.info(
            f"Project '{project_title}' not found. Create it with "
            "`.venv-labelstudio/bin/python module2/setup_labelstudio_projects.py`."
        )
    elif progress:
        queued, reviewed, skipped = progress
        m1, m2, m3, m4 = st.columns(4, gap="small")
        with m1:
            st.metric("In Review Queue", queued)
        with m2:
            st.metric("Reviewed", reviewed)
        with m3:
            st.metric("Skipped", skipped)
        with m4:
            st.metric("Remaining", queued - reviewed - skipped)
        if queued:
            st.progress((reviewed + skipped) / queued)

        b1, b2 = st.columns([1, 1], gap="small")
        with b1:
            collect_clicked = st.button(
                f"📥 Collect {reviewed} Correction(s)",
                type="primary",
                disabled=not reviewed,
                key="rq_collect_btn",
            )
        with b2:
            st.link_button("Open Label Studio ↗", ls_cfg["LS_URL"], key="rq_open_ls_2")

        if collect_clicked:
            with st.spinner("Collecting corrections…"):
                ok, log = _run_ls_script(
                    "module2/import_corrections.py", "--domain", _LS_DOMAINS[model_choice]
                )
            st.session_state.rq_collect_log = (ok, log)

        if st.session_state.rq_collect_log:
            ok, log = st.session_state.rq_collect_log
            (st.success if ok else st.error)("Corrections collected." if ok else "Collection failed.")
            st.code(log, language=None)

    # Latest corrections export for this model
    exports = sorted(_CORRECTIONS_DIR.glob(f"*/{_LS_DOMAINS[model_choice]}/manifest.json"), reverse=True)
    if exports:
        with open(exports[0]) as f:
            manifest = json.load(f)
        st.markdown("---")
        st.markdown(f"**Latest corrections** · `{exports[0].parent.relative_to(_ROOT)}`")
        if manifest:
            corrected = sum(not m["unchanged"] for m in manifest)
            st.caption(f"{len(manifest)} image(s) · {corrected} corrected · "
                       f"{len(manifest) - corrected} accepted as-is")
            st.dataframe(
                [{
                    "Image": m["filename"],
                    "Reviewer": m["reviewer"],
                    "Model boxes": m["predicted_boxes"],
                    "Final boxes": m["final_boxes"],
                    "Kept": m["boxes_kept"],
                    "Removed / changed": m["boxes_removed_or_changed"],
                    "Added / changed": m["boxes_added_or_changed"],
                    "Reasons": m["review_reasons"],
                } for m in manifest],
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption("No reviewed images in this export.")


# ── Tab 6: Retrain Model ───────────────────────────────────────────────────────
with tab6:
    rt_domain = _LS_DOMAINS[model_choice]
    st.markdown("#### Retrain Model")
    st.caption(
        "Fine-tune the current model on its training set plus the collected corrections, test the "
        "old and new model on the same fixed test split, and keep the new one only if it passes "
        "every check. Runs `module2/retrain.py` in the background (~1 h for 30 epochs)."
    )

    rt_entry = load_registry()[rt_domain]
    rt_current = rt_entry["current"]

    # Model versions
    st.markdown("**Model versions**")
    st.dataframe(
        [{
            "Version": f"v{v['version']}",
            "File": v["file"],
            "Current": "✅" if v["file"] == rt_current else "",
            "Test mAP50-95": (v.get("test_metrics") or {}).get("mAP50_95"),
            "Test mAP50": (v.get("test_metrics") or {}).get("mAP50"),
            "Precision": (v.get("test_metrics") or {}).get("precision"),
            "Recall": (v.get("test_metrics") or {}).get("recall"),
            "Source": v["source"],
        } for v in rt_entry["versions"]],
        width="stretch",
        hide_index=True,
    )
    if any(v.get("test_metrics") is None for v in rt_entry["versions"]):
        st.caption("v1 test scores are measured on this Mac during the first control or retrain run.")

    # Training data for the next run
    st.markdown("**Training data for the next run**")
    try:
        rt_plan, _, _ = plan_dataset(rt_domain)
    except SystemExit as e:
        rt_plan = None
        st.warning(str(e))

    rt_new = 0
    if rt_plan:
        rt_new = new_corrections(rt_plan, rt_entry)
        skipped = rt_plan["corrections_skipped"]
        n_skipped = sum(len(v) for v in skipped.values())
        d1, d2, d3, d4, d5 = st.columns(5, gap="small")
        with d1:
            st.metric("Usable corrections", rt_plan["corrections_used"],
                      delta=f"{rt_new} new", delta_color="normal" if rt_new else "off",
                      help=f"All corrections are used in every retrain. 'New' = not yet in {rt_current}.")
        with d2:
            st.metric("Skipped (leakage)", n_skipped)
        with d3:
            st.metric("Train images", rt_plan["train_images"])
        with d4:
            st.metric("Val images", rt_plan["val_images"],
                      help=f"Production pool of {rt_plan['pool_size']} held out")
        with d5:
            st.metric("Test images (fixed)", rt_plan["test_images"])
        if not rt_plan["pool_size"]:
            st.info("No production pool yet — run `.venv/bin/python module2/make_production_pool.py`.")
        if n_skipped:
            with st.expander(f"⚠️ {n_skipped} correction(s) skipped — these images are in the "
                             "test or validation split and would inflate the scores"):
                for split, files in skipped.items():
                    if files:
                        st.markdown(f"**{split.replace('_', ' ')}:** " + ", ".join(f"`{f}`" for f in files))
        if not rt_plan["corrections_used"]:
            st.caption("No usable corrections yet. Run Module 1 on the production pool folder "
                       f"(`{rt_domain}_pool`), review the flagged images, then collect corrections.")
        elif not rt_new:
            st.caption(f"All {rt_plan['corrections_used']} corrections are already in `{rt_current}`. "
                       "Retraining on the same data would not add anything — collect new corrections "
                       "first. They stay in the training data for every future retrain.")

    # Start a run
    rt_job = _job_read()
    rt_busy = bool(rt_job) and _job_running(rt_job)
    rt_control = latest_control(rt_entry, rt_current)

    st.markdown("**Run**")
    r1, r2, r3 = st.columns([1, 1.3, 1.6], gap="small")
    with r1:
        rt_epochs = int(st.number_input("Epochs", min_value=1, max_value=300, value=30, step=5,
                                        key="rt_epochs"))
    with r2:
        st.write("")
        rt_control_clicked = st.button(
            "🧪 Run Control (no corrections)", disabled=rt_busy or not rt_plan, key="rt_control_btn",
            help="Same training without corrections, to measure what extra training alone does. "
                 "Never promoted.",
        )
    with r3:
        st.write("")
        rt_retrain_clicked = st.button(
            f"🔁 Retrain with {rt_new} New Correction(s)",
            type="primary",
            disabled=rt_busy or not rt_plan or not rt_new,
            help=f"Trains on all {rt_plan['corrections_used'] if rt_plan else 0} correction(s), "
                 f"{rt_new} of which are new since {rt_current}.",
            key="rt_retrain_btn",
        )
    if rt_control:
        same = rt_control["hyperparameters"]["epochs"] == rt_epochs
        st.caption(f"Control for `{rt_current}`: `{rt_control['run']}` "
                   f"({rt_control['hyperparameters']['epochs']} epochs)"
                   + ("" if same else " — ⚠️ different epochs from the run you are about to start"))
    else:
        st.caption(f"No control run yet for `{rt_current}`. Run it first, with the same epochs, so "
                   "the retrain result can be compared against extra training alone.")

    if rt_control_clicked or rt_retrain_clicked:
        _job_start(rt_domain, "control" if rt_control_clicked else "retrain", rt_epochs)
        st.session_state.rt_was_running = True
        st.rerun()

    # Job status (auto-refreshes every 5 s while a run is going)
    @st.fragment(run_every=5 if rt_busy else None)
    def _retrain_status():
        job = _job_read()
        if not job:
            return
        running = _job_running(job)
        if not running and st.session_state.get("rt_was_running"):
            st.session_state.rt_was_running = False
            st.rerun(scope="app")  # refresh versions/history once the run ends
        label = f"{job['kind']} run · {job['domain']} · {job['epochs']} epochs · started {job['started']}"
        if running:
            st.session_state.rt_was_running = True
            st.info(f"⏳ Running: {label}")
            st.code(_job_tail(job) or "starting…", language=None)
            if st.button("⏹ Stop", key="rt_stop_btn"):
                _job_stop(job)
                st.rerun(scope="app")
        else:
            status = _job_exit(job)
            if status == "0":
                st.success(f"Finished: {label}")
            elif status == "stopped":
                st.warning(f"Stopped: {label}")
            else:
                st.error(f"Failed (exit {status}): {label}")
            with st.expander("Log (last lines)", expanded=status not in ("0", "stopped")):
                st.code(_job_tail(job, 30), language=None)

    _retrain_status()

    # Run history
    rt_runs = list(reversed(rt_entry["runs"]))
    if rt_runs:
        st.markdown("---")
        st.markdown("**Run history**")
        st.dataframe(
            [{
                "Run": r["run"],
                "Type": r.get("kind", "retrain"),
                "Base model": r["base_model"],
                "Epochs": r["hyperparameters"]["epochs"],
                "Corrections": r["data"]["corrections_used"],
                "Test mAP50-95": _fmt_change(r["test_metrics_base"], r["test_metrics_new"], "mAP50_95"),
                "Test mAP50": _fmt_change(r["test_metrics_base"], r["test_metrics_new"], "mAP50"),
                "Result": ("control" if r.get("kind") == "control"
                           else f"✅ promoted → {r['promoted_as']}" if r["promoted"] else "❌ rejected"),
                "Minutes": r["train_minutes"],
            } for r in rt_runs],
            width="stretch",
            hide_index=True,
        )

        rt_pick = st.selectbox("Run details", range(len(rt_runs)),
                               format_func=lambda i: rt_runs[i]["run"], key="rt_detail")
        run = rt_runs[rt_pick]
        for c in run.get("promotion_checks", []):
            st.markdown(f"{'✅' if c['passed'] else '❌'} **{c['check']}** — {c['detail']}")
        ctrl = next((r for r in rt_entry["runs"] if r["run"] == run.get("compared_control_run")), None)
        if ctrl:
            cm, nm = ctrl["test_metrics_new"], run["test_metrics_new"]
            st.markdown(f"**vs control** `{ctrl['run']}` (same training, no corrections): "
                        f"mAP50-95 {_fmt_change(cm, nm, 'mAP50_95')}, mAP50 {_fmt_change(cm, nm, 'mAP50')}")
        st.caption(
            f"Promotion rule: mAP50-95 must not drop · mAP50 may drop at most {MAX_MAP50_DROP} · "
            f"no class AP50 may drop more than {MAX_CLASS_AP50_DROP} (classes with ≥{MIN_CLASS_BOXES} "
            "test boxes). All scores are on the fixed test split."
        )


st.divider()

st.markdown(
    '<span class="badge badge-blue">MODULE 3 — AUDIT & REPORT GENERATION</span>',
    unsafe_allow_html=True,
)

tab7, tab8, tab9, tab10 = st.tabs(
    ["📈 AI Quality", "🧾 Inspection History", "👤 Human Review Record", "📄 Reports"]
)

m3_domain = _LS_DOMAINS[model_choice]
m3_runs, m3_detections, m3_images = load_detection_log()
m3_trail = load_audit_trail()
m3_versions, m3_model_runs = load_model_history()

# Validated categorical palette (light / dark steps of the same three hues)
_M3_DARK = (st.context.theme.type == "dark") if hasattr(st.context, "theme") else False
_M3_SERIES = ["v1 (base)", "Control (no corrections)", "New model (with corrections)"]
_M3_COLORS = ["#3987e5", "#d95926", "#199e70"] if _M3_DARK else ["#2a78d6", "#eb6834", "#1baf7a"]
_M3_TEXT = "#c3c2b7" if _M3_DARK else "#6b6a64"


def _m3_grouped_bars(rows, x_title, y_title, labels=True):
    """rows: [{'x': category, 'series': name, 'value': float}] → grouped bar chart with tooltips."""
    df = pd.DataFrame(rows)
    order = [s for s in _M3_SERIES if s in set(df["series"])]
    base = alt.Chart(df).encode(
        x=alt.X("x:N", sort=None, title=x_title, axis=alt.Axis(labelAngle=0)),
        xOffset=alt.XOffset("series:N", sort=order),
        y=alt.Y("value:Q", title=y_title, scale=alt.Scale(domain=[0, 1.08])),
        color=alt.Color("series:N", sort=order,
                        scale=alt.Scale(domain=order, range=_M3_COLORS[:len(order)]),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=[alt.Tooltip("x:N", title=x_title or "Metric"), alt.Tooltip("series:N", title="Model"),
                 alt.Tooltip("value:Q", title="Score", format=".4f")],
    )
    chart = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, stroke=None)
    if labels:
        chart += base.mark_text(dy=-7, fontSize=10, color=_M3_TEXT).encode(
            text=alt.Text("value:Q", format=".3f"))
    return chart.properties(height=300)


# ── Tab 7: AI Quality ──────────────────────────────────────────────────────────
with tab7:
    st.markdown("#### AI Quality")
    st.caption(
        "Scores of every model version on the fixed test split, and the latest retraining compared "
        "with v1 and with the control run (same training without corrections). "
        f"Showing **{model_choice}** — switch in the sidebar."
    )
    dom_versions = [v for v in m3_versions if v["domain"] == m3_domain]
    comp = latest_comparison(m3_model_runs, m3_domain)
    if not dom_versions:
        st.info(f"No model versions recorded for {model_choice} yet — only the original "
                f"`{_MODELS[model_choice].name}`. Run a control and a retrain in **🔁 Retrain Model** first.")
    else:
        cur = next(v for v in dom_versions if v["current"])
        v1 = dom_versions[0]
        k1, k2, k3, k4 = st.columns(4, gap="small")
        with k1:
            st.metric("Current model", cur["file"], help=cur["source"])
        for col, (key, label) in zip((k2, k3, k4), (("mAP50_95", "Test mAP@50-95"), ("mAP50", "Test mAP@50"),
                                                     ("recall", "Test recall"))):
            with col:
                val = cur[key]
                st.metric(label, "—" if val is None else f"{val:.3f}",
                          delta=None if val is None or v1[key] is None or cur is v1
                          else f"{val - v1[key]:+.3f} vs v1")

        if comp:
            st.markdown(f"**Latest retraining** · `{comp['run']['run']}` · "
                        f"{'✅ promoted → ' + comp['run']['promoted_as'] if comp['run']['promoted'] else '❌ not promoted'}")
            metric_rows, class_rows = [], []
            for key, series in (("base", _M3_SERIES[0]), ("control", _M3_SERIES[1]), ("new", _M3_SERIES[2])):
                if not comp[key]:
                    continue
                for m, label in (("mAP50_95", "mAP@50-95"), ("mAP50", "mAP@50"), ("precision", "Precision"),
                                 ("recall", "Recall")):
                    metric_rows.append({"x": label, "series": series, "value": comp[key][m]})
                for cls, ap in comp[key]["per_class_AP50"].items():
                    class_rows.append({"x": cls, "series": series, "value": ap})
            st.altair_chart(_m3_grouped_bars(metric_rows, None, "Score on fixed test split"), width="stretch")
            st.altair_chart(_m3_grouped_bars(class_rows, "Defect class", "AP@50", labels=False), width="stretch")

            table = []
            for m, label in (("mAP50_95", "mAP@50-95"), ("mAP50", "mAP@50"), ("precision", "Precision"),
                             ("recall", "Recall")):
                b, n = comp["base"][m], comp["new"][m]
                c = comp["control"][m] if comp["control"] else None
                table.append({"Metric": label, "v1 (base)": b, "Control": c, "New model": n,
                              "New − v1": round(n - b, 4), "New − control": None if c is None else round(n - c, 4)})
            st.dataframe(table, width="stretch", hide_index=True)
            if comp["control"]:
                gain_v1 = comp["new"]["mAP50_95"] - comp["base"]["mAP50_95"]
                gain_ctrl = comp["new"]["mAP50_95"] - comp["control"]["mAP50_95"]
                st.caption(
                    f"mAP@50-95: new model {gain_v1:+.4f} vs v1, {gain_ctrl:+.4f} vs control. "
                    + ("The corrections added more than extra training alone."
                       if gain_ctrl > 0 else
                       "Extra training alone scored at least as high, so this run does not show that the "
                       "corrections improved mAP@50-95.")
                    + f" Test split: {comp['run']['test_images']} images — differences of about ±0.01 may be chance."
                )
        st.markdown("**All versions**")
        st.dataframe(
            [{"Version": v["version"], "File": v["file"], "Current": "✅" if v["current"] else "",
              "mAP50-95": v["mAP50_95"], "mAP50": v["mAP50"], "Precision": v["precision"],
              "Recall": v["recall"], "ms/image": v["latency_ms"], "Suggested threshold": v["suggested_conf"],
              "Source": v["source"]} for v in dom_versions],
            width="stretch", hide_index=True,
        )


# ── Tab 8: Inspection History ──────────────────────────────────────────────────
with tab8:
    st.markdown("#### Inspection History")
    st.caption("Every box Module 1 has detected, across all runs, with its review status. "
               "Filter, then download as CSV or as bounding-box JSON (pixel xyxy + YOLO xywhn).")
    if not m3_detections:
        st.info("No Module 1 runs yet.")
    else:
        dl = pd.DataFrame(m3_detections)
        f1, f2, f3, f4 = st.columns([1, 2, 2, 1.2], gap="small")
        with f1:
            dl_domains = st.multiselect("Domain", sorted(dl["domain"].unique()), default=[m3_domain]
                                        if m3_domain in set(dl["domain"]) else None,
                                        key=f"dl_domain_{m3_domain}")  # resets when the sidebar model changes
        dl_f = dl[dl["domain"].isin(dl_domains)] if dl_domains else dl
        with f2:
            dl_runs = st.multiselect("Run", sorted(dl_f["run"].unique(), reverse=True), key="dl_run",
                                     placeholder="All runs")
        with f3:
            dl_classes = st.multiselect("Class", sorted(dl_f["class"].unique()), key="dl_class",
                                        placeholder="All classes")
        with f4:
            dl_conf = st.slider("Min confidence", 0.0, 1.0, 0.0, 0.05, key="dl_conf")
        if dl_runs:
            dl_f = dl_f[dl_f["run"].isin(dl_runs)]
        if dl_classes:
            dl_f = dl_f[dl_f["class"].isin(dl_classes)]
        dl_f = dl_f[dl_f["confidence"] >= dl_conf]

        g1, g2, g3, g4 = st.columns(4, gap="small")
        with g1:
            st.metric("Detections", len(dl_f))
        with g2:
            st.metric("Images", dl_f[["run", "image"]].drop_duplicates().shape[0])
        with g3:
            st.metric("Mean confidence", f"{dl_f['confidence'].mean():.1%}" if len(dl_f) else "—")
        with g4:
            st.metric("On flagged images", int(dl_f["review_status"].str.startswith("flagged").sum()))

        if len(dl_f):
            counts = dl_f.groupby("class").size().reset_index(name="detections").sort_values(
                "detections", ascending=False)
            st.altair_chart(
                alt.Chart(counts).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4,
                                           color=_M3_COLORS[0]).encode(
                    y=alt.Y("class:N", sort="-x", title=None),
                    x=alt.X("detections:Q", title="Detections"),
                    tooltip=["class", "detections"],
                ).properties(height=max(120, 28 * len(counts))),
                width="stretch",
            )
        st.dataframe(dl_f, width="stretch", hide_index=True, height=360)
        if dl_f["model_inferred"].any():
            st.caption("`model_inferred` = run made before Module 2 recorded the model; domain inferred "
                       "from the class names, model assumed to be v1.")
        d1, d2 = st.columns(2, gap="small")
        with d1:
            st.download_button("⬇️ Detection log (CSV)", csv_text(dl_f.to_dict("records")),
                               "detection_log.csv", "text/csv", key="dl_csv")
        with d2:
            st.download_button("⬇️ Bounding boxes (JSON)", boxes_json(dl_f.to_dict("records")),
                               "bounding_boxes.json", "application/json", key="dl_json")

        st.markdown("**Runs**")
        st.dataframe(
            [r for r in reversed(m3_runs) if not dl_domains or r["domain"] in dl_domains],
            width="stretch", hide_index=True,
        )


# ── Tab 9: Human Review Record ─────────────────────────────────────────────────
with tab9:
    st.markdown("#### Human Review Record")
    st.caption("Who reviewed which image, when, how, and what they changed — from every corrections "
               "export (`module2/corrections/*/<domain>/manifest.json`).")
    if not m3_trail:
        st.info("No reviews collected yet. Review images in Label Studio, then use **📥 Collect Corrections**.")
    else:
        at = pd.DataFrame(m3_trail)
        a1, a2 = st.columns(2, gap="small")
        with a1:
            at_domains = st.multiselect("Domain", sorted(at["domain"].unique()), key="at_domain",
                                        placeholder="All domains")
        with a2:
            at_reviewers = st.multiselect("Reviewer", sorted(at["reviewer"].dropna().unique()), key="at_reviewer",
                                          placeholder="All reviewers")
        if at_domains:
            at = at[at["domain"].isin(at_domains)]
        if at_reviewers:
            at = at[at["reviewer"].isin(at_reviewers)]

        h1, h2, h3, h4 = st.columns(4, gap="small")
        with h1:
            st.metric("Images reviewed", len(at))
        with h2:
            st.metric("Corrected", int((~at["unchanged"]).sum()), help="Reviewer changed at least one box")
        with h3:
            st.metric("Boxes removed / changed", int(at["boxes_removed_or_changed"].sum()))
        with h4:
            st.metric("Boxes added / changed", int(at["boxes_added_or_changed"].sum()))
        simulated = at[~at["review_mode"].str.startswith("Label Studio")]
        if len(simulated):
            st.warning(f"{len(simulated)} review(s) are **{simulated['review_mode'].iloc[0]}** — the dataset's "
                       "ground-truth labels were submitted in place of a human reviewer, so they are not human "
                       "judgements. A ground-truth box never matches a predicted box exactly, so these keep 0 boxes.")
        st.dataframe(at, width="stretch", hide_index=True, height=360)
        st.download_button("⬇️ Audit trail (CSV)", csv_text(at.to_dict("records")),
                           "annotator_audit_trail.csv", "text/csv", key="at_csv")


# ── Tab 10: Reports ────────────────────────────────────────────────────────────
with tab10:
    st.markdown("#### Reports")
    st.caption("A PDF covering model versions, retraining (with charts), the annotator audit trail and the "
               "detection log — plus every table as CSV/JSON.")
    if "m3_report" not in st.session_state:
        st.session_state.m3_report = None
    e1, e2 = st.columns(2, gap="small")
    with e1:
        if st.button("📄 Generate Audit Report (PDF)", type="primary", key="m3_gen_pdf"):
            with st.spinner("Building the report…"):
                st.session_state.m3_report = str(generate_audit_report())
    with e2:
        if st.button("🗂 Export All Tables (CSV / JSON)", key="m3_export"):
            out_dir, files = export_all()
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for name, text in files.items():
                    z.writestr(name, text)
            st.session_state.m3_export_data = (str(out_dir), buf.getvalue())

    if st.session_state.m3_report:
        p = Path(st.session_state.m3_report)
        st.success(f"Report saved → `{p.resolve().relative_to(_ROOT.resolve())}`")
        st.download_button("⬇️ Download PDF", p.read_bytes(), p.name, "application/pdf", key="m3_pdf_dl")
    if st.session_state.get("m3_export_data"):
        out_dir, data = st.session_state.m3_export_data
        st.success(f"Tables exported → `{Path(out_dir).resolve().relative_to(_ROOT.resolve())}`")
        st.download_button("⬇️ Download all tables (ZIP)", data, "audit_tables.zip", "application/zip",
                           key="m3_zip_dl")

    previous = sorted(REPORTS_DIR.glob("audit_report_*.pdf"), reverse=True) if REPORTS_DIR.exists() else []
    if previous:
        st.markdown("**Previous reports**")
        for i, p in enumerate(previous[:5]):
            c1, c2 = st.columns([3, 1], gap="small")
            c1.caption(f"`{p.name}` · {p.stat().st_size / 1024:.0f} KB")
            c2.download_button("Download", p.read_bytes(), p.name, "application/pdf", key=f"m3_prev_{i}")

st.divider()
st.caption(
    "🔍 Industrial Defect Detection & HITL Pipeline · Final Year Project · "
    "Automated Annotation and Continuous Learning"
)
