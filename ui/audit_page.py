"""Audit page (Module 3): model quality, the inspection history, the human review record and reports."""
import io
import zipfile
from pathlib import Path

import streamlit as st

from audit_data import load_audit_trail, load_detection_log
from export_audit import boxes_json, csv_text, export_all
from generate_audit_report import REPORTS_DIR, generate_audit_report
from ui import history_tab, quality_tab, record_tab
from ui.common import ROOT, page_header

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
        record_tab.render(ctx, trail)
    with reports:
        _reports_tab()
