"""Audit page (Module 3): model quality, the inspection history, the human review record and reports."""
import io
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st

from audit_data import load_audit_trail, load_detection_log
from export_audit import boxes_json, csv_text, export_all
from generate_audit_report import REPORTS_DIR, generate_audit_report
from ui import history_tab, quality_tab
from ui.common import ROOT, page_header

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


def render(ctx, review=None):
    page_header("Audit", ctx, "Model quality, every inspection and human review on record, and audit reports.")
    runs, detections, images = load_detection_log()
    trail = load_audit_trail()

    quality, history, record, reports = st.tabs(
        ["AI quality", "Inspection history", "Human review record", "Reports"])
    with quality:
        quality_tab.render(ctx)
    with history:
        history_tab.render(ctx, runs, detections, images, review)
    with record:
        _review_record_tab(trail)
    with reports:
        _reports_tab()
