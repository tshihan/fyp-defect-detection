"""Audit page (Module 3): model quality, the inspection history, the human review record and reports."""
import io
import zipfile
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from audit_data import load_audit_trail, load_detection_log
from export_audit import boxes_json, csv_text, export_all
from generate_audit_report import REPORTS_DIR, generate_audit_report
from ui import quality_tab
from ui.common import ROOT, page_header

def _palette():
    dark = (st.context.theme.type == "dark") if hasattr(st.context, "theme") else False
    colors = ["#3987e5", "#d95926", "#199e70"] if dark else ["#2a78d6", "#eb6834", "#1baf7a"]
    return colors, "#c3c2b7" if dark else "#6b6a64"


def _history_tab(ctx, runs, detections):
    st.markdown("## Inspection history")
    st.caption("Every box the detector has found, across all runs, with its review status. "
               "Filter, then download as CSV or as bounding-box JSON (pixel xyxy + YOLO xywhn).")
    if not detections:
        st.info("No inspection runs yet. Run one on the **Inspect** page.")
        return
    colors, _ = _palette()
    dl = pd.DataFrame(detections)
    f1, f2, f3, f4 = st.columns([1, 2, 2, 1.2], gap="small")
    with f1:
        dl_domains = st.multiselect("Product", sorted(dl["domain"].unique()), default=[ctx.domain]
                                    if ctx.domain in set(dl["domain"]) else None,
                                    key=f"dl_domain_{ctx.domain}")  # resets when the sidebar product changes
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
    g1.metric("Detections", len(dl_f))
    g2.metric("Images", dl_f[["run", "image"]].drop_duplicates().shape[0])
    g3.metric("Mean confidence", f"{dl_f['confidence'].mean():.1%}" if len(dl_f) else "—")
    g4.metric("On flagged images", int(dl_f["review_status"].str.startswith("flagged").sum()))

    if len(dl_f):
        counts = dl_f.groupby("class").size().reset_index(name="detections").sort_values(
            "detections", ascending=False)
        st.altair_chart(
            alt.Chart(counts).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, color=colors[0]).encode(
                y=alt.Y("class:N", sort="-x", title=None),
                x=alt.X("detections:Q", title="Detections"),
                tooltip=["class", "detections"],
            ).properties(height=max(120, 28 * len(counts))),
            width="stretch",
        )
    st.dataframe(dl_f, width="stretch", hide_index=True, height=360)
    if dl_f["model_inferred"].any():
        st.caption("`model_inferred` = run made before Module 2 recorded the model; product inferred "
                   "from the class names, model assumed to be v1.")
    d1, d2 = st.columns(2, gap="small")
    with d1:
        st.download_button("Detection log (CSV)", csv_text(dl_f.to_dict("records")),
                           "detection_log.csv", "text/csv", icon=":material/download:", key="dl_csv")
    with d2:
        st.download_button("Bounding boxes (JSON)", boxes_json(dl_f.to_dict("records")),
                           "bounding_boxes.json", "application/json", icon=":material/download:", key="dl_json")

    st.markdown("**Runs**")
    st.dataframe(
        [r for r in reversed(runs) if not dl_domains or r["domain"] in dl_domains],
        width="stretch", hide_index=True,
    )


def _review_record_tab(trail):
    st.markdown("## Human review record")
    st.caption("Who reviewed which image, when, how, and what they changed, from every corrections "
               "export (`module2/corrections/*/<domain>/manifest.json`).")
    if not trail:
        st.info("No reviews collected yet. Review images in Label Studio, then collect them on the "
                "**Review & Retrain** page.")
        return
    at = pd.DataFrame(trail)
    a1, a2 = st.columns(2, gap="small")
    with a1:
        at_domains = st.multiselect("Product", sorted(at["domain"].unique()), key="at_domain",
                                    placeholder="All products")
    with a2:
        at_reviewers = st.multiselect("Reviewer", sorted(at["reviewer"].dropna().unique()), key="at_reviewer",
                                      placeholder="All reviewers")
    if at_domains:
        at = at[at["domain"].isin(at_domains)]
    if at_reviewers:
        at = at[at["reviewer"].isin(at_reviewers)]

    h1, h2, h3, h4 = st.columns(4, gap="small")
    h1.metric("Images reviewed", len(at))
    h2.metric("Corrected", int((~at["unchanged"]).sum()), help="Reviewer changed at least one box")
    h3.metric("Boxes removed / changed", int(at["boxes_removed_or_changed"].sum()))
    h4.metric("Boxes added / changed", int(at["boxes_added_or_changed"].sum()))
    simulated = at[~at["review_mode"].str.startswith("Label Studio")]
    if len(simulated):
        st.warning(f"{len(simulated)} review(s) are **{simulated['review_mode'].iloc[0]}**: the dataset's "
                   "ground-truth labels were submitted in place of a human reviewer, so they are not human "
                   "judgements. A ground-truth box never matches a predicted box exactly, so these keep 0 boxes.")
    st.dataframe(at, width="stretch", hide_index=True, height=360)
    st.download_button("Audit trail (CSV)", csv_text(at.to_dict("records")),
                       "annotator_audit_trail.csv", "text/csv", icon=":material/download:", key="at_csv")


def _reports_tab():
    st.markdown("## Reports")
    st.caption("A PDF audit report covering model versions, retraining (with charts), the annotator audit "
               "trail and the detection log, plus every table as CSV/JSON.")
    if "m3_report" not in st.session_state:
        st.session_state.m3_report = None
    e1, e2 = st.columns(2, gap="small")
    with e1:
        if st.button("Generate audit report (PDF)", type="primary", icon=":material/picture_as_pdf:",
                     key="m3_gen_pdf"):
            with st.spinner("Building the report…"):
                st.session_state.m3_report = str(generate_audit_report())
    with e2:
        if st.button("Export all tables (CSV / JSON)", icon=":material/table_view:", key="m3_export"):
            out_dir, files = export_all()
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for name, text in files.items():
                    z.writestr(name, text)
            st.session_state.m3_export_data = (str(out_dir), buf.getvalue())

    if st.session_state.m3_report:
        p = Path(st.session_state.m3_report)
        st.success(f"Report saved to `{p.resolve().relative_to(ROOT)}`")
        st.download_button("Download PDF", p.read_bytes(), p.name, "application/pdf",
                           icon=":material/download:", key="m3_pdf_dl")
    if st.session_state.get("m3_export_data"):
        out_dir, data = st.session_state.m3_export_data
        st.success(f"Tables exported to `{Path(out_dir).resolve().relative_to(ROOT)}`")
        st.download_button("Download all tables (ZIP)", data, "audit_tables.zip", "application/zip",
                           icon=":material/download:", key="m3_zip_dl")

    previous = sorted(REPORTS_DIR.glob("audit_report_*.pdf"), reverse=True) if REPORTS_DIR.exists() else []
    if previous:
        st.markdown("**Previous reports**")
        for i, p in enumerate(previous[:5]):
            c1, c2 = st.columns([3, 1], gap="small")
            c1.caption(f"`{p.name}` · {p.stat().st_size / 1024:.0f} KB")
            c2.download_button("Download", p.read_bytes(), p.name, "application/pdf", key=f"m3_prev_{i}")


def render(ctx):
    page_header("Audit", ctx, "Model quality, every inspection and human review on record, and audit reports.")
    runs, detections, _images = load_detection_log()
    trail = load_audit_trail()

    quality, history, record, reports = st.tabs(
        ["AI quality", "Inspection history", "Human review record", "Reports"])
    with quality:
        quality_tab.render(ctx)
    with history:
        _history_tab(ctx, runs, detections)
    with record:
        _review_record_tab(trail)
    with reports:
        _reports_tab()
