"""Streamlit entry point: page setup, the shared sidebar, and three pages grouped by job.

    Inspect           — Module 1: run the detector, see pass/defect, inspection report, conveyor demo
    Review & Retrain  — Module 2: review queue, Label Studio progress, retraining
    Audit             — Module 3: model quality, inspection history, review record, reports
"""
import streamlit as st

from ui import audit_page, inspect_page, review_page
from ui.common import CSS, sidebar

st.set_page_config(
    page_title="Defect Detection Pipeline",
    page_icon=":material/frame_inspect:",
    layout="wide",
    initial_sidebar_state="auto",
)
st.markdown(CSS, unsafe_allow_html=True)

for _key in ("batch_results", "pipeline_results", "pipeline_report_path", "rq_send_log", "rq_collect_log"):
    st.session_state.setdefault(_key, None)

ctx = sidebar()

# The two pages link to each other; the lambdas look the other page up when they run
review = st.Page(lambda: review_page.render(ctx, audit), title="Review & Retrain", icon=":material/rate_review:",
                 url_path="review")
audit = st.Page(lambda: audit_page.render(ctx, review), title="Audit", icon=":material/fact_check:",
                url_path="audit")
page = st.navigation(
    [
        st.Page(lambda: inspect_page.render(ctx), title="Inspect", icon=":material/frame_inspect:",
                url_path="inspect", default=True),
        review,
        audit,
    ],
    position="top",
)
page.run()

st.divider()
st.caption("Industrial Defect Detection & HITL Pipeline · Final Year Project · "
           "Automated Annotation and Continuous Learning")
