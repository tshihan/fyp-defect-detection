"""Shared setup for the Streamlit app: paths, the sidebar and the page header. The logic behind it (Label Studio,
runs, the retraining job) lives in backend/services, which the FastAPI app uses too; the names below are
thin aliases so the three pages keep importing from here."""
from dataclasses import dataclass
from pathlib import Path

import streamlit as st

from backend import retrain_job
from backend.services import context as _context
from backend.services import inspect as _inspect
from backend.services import labelstudio as _ls
from dataset_config import (  # importable via ui/__init__.py's path setup
    DATASETS,
    INPUT_IMAGES_DIR,
    REGISTRY_PATH,
    RETRAIN_RUNS_DIR,
    current_model,
)
from retrain import load_registry

# ── Constants ──────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
MODULE1 = ROOT / "module1"
MODULE2 = ROOT / "module2"
# Everything per domain (UI label, Label Studio project, current model, input folder) comes from
# module2/dataset_config.py; these dicts are keyed by the sidebar label ("PCB", "Steel Surface").
LS_DOMAINS = {spec["label"]: domain for domain, spec in DATASETS.items()}
LS_PROJECTS = {spec["label"]: spec["ls_title"] for spec in DATASETS.values()}
# Uploaded images are kept here (inside the repo) so Label Studio can still serve them for review
UPLOADS_DIR = INPUT_IMAGES_DIR / "uploads"
OUTPUT_DIR = MODULE1 / "output_images"
MODULE1_REPORTS_DIR = MODULE1 / "reports"

LS_PYTHON = ROOT / ".venv-labelstudio" / "bin" / "python"
LS_ENV = MODULE2 / ".env"
CORRECTIONS_DIR = MODULE2 / "corrections"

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


# ── Logic shared with the FastAPI app (backend/services) ───────────────────────
ls_config = _ls.config
ls_get = _ls.ls_get
review_progress = _ls.review_progress
run_ls_script = _ls.run_script
runs_for_domain = _inspect.runs_for_domain
count_images = _context.count_images

job_read = retrain_job.read
job_log = retrain_job.log_text
job_exit = retrain_job.exit_status
job_running = retrain_job.is_running
job_start = retrain_job.start
job_stop = retrain_job.stop
job_epoch = retrain_job.epoch
job_dismiss = retrain_job.dismiss
job_tail = retrain_job.tail


def input_folders(label):
    """Folders in module1/input_images/ for this model: e.g. pcb/, pcb_pool/, pcb_<anything>/."""
    return [INPUT_IMAGES_DIR / f["name"] for f in _context.input_folders(LS_DOMAINS[label])]


def save_uploads(uploaded_files, label):
    """Write uploaded images to input_images/uploads/<domain>_<timestamp>/ and return that folder."""
    folder = _inspect.save_uploads(LS_DOMAINS[label], [(uf.name, uf.getvalue()) for uf in uploaded_files])
    return INPUT_IMAGES_DIR / folder


# ── Sidebar + page header ──────────────────────────────────────────────────────
def sidebar():
    """Settings shared by every page; returns the Context the pages read."""
    models = {label: current_model(domain) for label, domain in LS_DOMAINS.items()}
    registry = load_registry()
    with st.sidebar:
        st.markdown("## Settings")

        label = st.selectbox(
            "Product",
            list(models),
            help=" · ".join(f"{k} → {v.name}" for k, v in models.items())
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
        bench = next((v.get("benchmark") for v in registry.get(domain, {}).get("versions", [])
                      if v["file"] == models[label].name), None)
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
        st.caption(f"`{models[label].name}`")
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
        online = _ls.is_online(cfg)
        st.markdown("**Label Studio**")
        if online:
            st.badge("Online", icon=":material/check_circle:", color="green")
        else:
            st.badge("Offline", icon=":material/cloud_off:", color="orange")

    return Context(label, domain, models[label], folder, conf, cfg, online)


def page_header(title, ctx, subtitle):
    """Page title plus one line of context, so it's always clear what the page is working on."""
    st.title(title)
    st.markdown(
        f":blue-badge[{ctx.label}] :gray-badge[Model {ctx.model_path.name}] "
        f":gray-badge[Threshold {ctx.conf_threshold:.2f}]  \n{subtitle}"
    )
