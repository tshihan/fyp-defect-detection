import os
import sys
import json
import time
import shutil
import tempfile
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import cv2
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
_OUTPUT_DIR = _MODULE1 / "output_images"
_REPORTS_DIR = _MODULE1 / "reports"
_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"}

_LS_PYTHON = _ROOT / ".venv-labelstudio" / "bin" / "python"
_LS_ENV = _MODULE2 / ".env"
_CORRECTIONS_DIR = _MODULE2 / "corrections"
_LS_PROJECTS = {"PCB": "PCB Defect Review", "Steel Surface": "Steel Defect Review"}
_LS_DOMAINS = {"PCB": "pcb", "Steel Surface": "steel"}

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


def _runs_for_model(model_name):
    """Module 1 runs (newest first) made with this model that carry the Module 2 fields."""
    runs = []
    for run_dir in sorted(_OUTPUT_DIR.iterdir(), reverse=True):
        results_path = run_dir / "results.json"
        if not results_path.exists():
            continue
        with open(results_path) as f:
            results = json.load(f)
        if results and results[0].get("model") == model_name:
            runs.append((run_dir, results))
    return runs


# ═══════════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown("## ⚙️ Pipeline Settings")
    st.divider()

    model_choice = st.selectbox(
        "Detection Model",
        list(_MODELS.keys()),
        help="PCB → pcb_best.pt · Steel Surface → steel_best.pt",
    )

    conf_threshold = st.slider(
        "Confidence Threshold",
        min_value=0.05,
        max_value=1.00,
        value=0.50,
        step=0.05,
        format="%.2f",
        help="Detections below this score are suppressed.",
    )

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
    st.markdown("**Input Dataset**")
    st.caption(f"`input_images/{model_choice.lower().replace(' ', '_')}/`")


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
        "Run YOLO inference on the built-in dataset or your own uploaded images. "
        "Results are saved to `module1/output_images/`."
    )

    uploaded_files = st.file_uploader(
        "Upload custom images (leave empty to use built-in dataset)",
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
        if uploaded_files:
            tmp_dir = Path(tempfile.mkdtemp())
            for uf in uploaded_files:
                (tmp_dir / uf.name).write_bytes(uf.read())
            input_dir = tmp_dir
        else:
            input_dir = _INPUT_DIRS[model_choice]

        with st.spinner(f"Running {model_choice} inference…"):
            results = predict_batch(
                str(_MODELS[model_choice]),
                str(input_dir),
                conf_threshold,
                str(_OUTPUT_DIR),
            )

        if uploaded_files:
            shutil.rmtree(tmp_dir, ignore_errors=True)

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
                        use_container_width=True,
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
        input_dir = _INPUT_DIRS[model_choice]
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
        input_dir = _INPUT_DIRS[model_choice]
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

tab4, tab5 = st.tabs(["📋 Review Queue", "✅ Review Progress & Corrections"])


# ── Tab 4: Review Queue ────────────────────────────────────────────────────────
with tab4:
    st.markdown("#### Build the Review Queue")
    st.caption(
        "Pick a Module 1 run, choose which confidence counts as doubtful, then send the "
        "flagged images to Label Studio with the model's boxes pre-drawn for correction."
    )

    runs = _runs_for_model(_MODELS[model_choice].name)
    if not runs:
        st.info(
            f"No {model_choice} runs found. Go to **Predict Batch Images** above, set the "
            f"sidebar Confidence Threshold to **{DEFAULT_REVIEW_MIN:.2f}**, and run inference "
            "on the built-in dataset."
        )
    else:
        run_dir, results = runs[st.selectbox(
            "Module 1 run",
            range(len(runs)),
            format_func=lambda i: (
                f"{runs[i][0].name} · {len(runs[i][1])} images · "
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
                    f"{len(missing)} original image(s) no longer exist (uploaded images are "
                    "deleted after inference) and will be skipped. Use the built-in dataset."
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
                                st.image(output_paths[item["filename"]], use_container_width=True)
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
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.caption("No reviewed images in this export.")


st.divider()

st.markdown(
    '<span class="badge badge-gray">MODULE 3 — REPORT GENERATION</span>',
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="coming-soon-box">'
    "🚧 <strong>Coming Soon</strong> — Automated audit reports, detection logs, "
    "bounding box exports, and model performance summaries."
    "</div>",
    unsafe_allow_html=True,
)

st.divider()
st.caption(
    "🔍 Industrial Defect Detection & HITL Pipeline · Final Year Project · "
    "Automated Annotation and Continuous Learning"
)
