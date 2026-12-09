"""Retrain section of the Review & Retrain page, written for QA engineers rather than ML people: which
model is in use, whether a retrain is worth running now, the running job, and past runs in plain language.
How good the model is lives on Audit → AI quality, which this section links to."""
import html
from datetime import datetime
import streamlit as st

from backend.services.retrain import box_counts as _box_counts  # the logic below is shared with the FastAPI app
from backend.services.retrain import plain_checks as _plain_checks
from backend.services.retrain import readiness as _readiness
from backend.services.retrain import ver as _ver
from backend.services.text import duration as _duration
from backend.services.text import tradeoff as _tradeoff
from backend.services.text import when as _when
from retrain import (  # (ultralytics is only imported when training)
    MIN_CLASS_BOXES,
    latest_control,
    load_registry,
    new_corrections,
    plan_dataset,
)
from ui.common import (
    LS_DOMAINS,
    job_dismiss,
    job_epoch,
    job_exit,
    job_read,
    job_running,
    job_start,
    job_stop,
    job_tail,
)

DEFAULT_EPOCHS = 30
PRIMARY, RED, MUTED = "#2f5f8f", "#b3261e", "rgba(128,132,149,.95)"
LINE = "rgba(128,132,149,.25)"

# Filled check icons with the text indented beside them, the Audit link in the accent colour, and the
# history as a timeline: each run's container draws its dot (::before) and the rail down to the next
# dot (::after), and
# its "Show safety checks" expander is restyled as a plain link with a soft panel.
CSS = f"""<style>
[class*="st-key-rt_check"] [data-testid="stMarkdownContainer"] p {{ margin-bottom: 0; }}
[class*="st-key-rt_check"] {{ margin-bottom: 0.5rem; }}
[class*="st-key-rt_check"] [data-testid="stButton"] {{ margin-top: 0.3rem; }}
.st-key-rt_audit_link {{ margin-bottom: 1.5rem; }}
.st-key-rt_audit_link a p {{ color: {PRIMARY}; font-weight: 600; }}
[class*="st-key-rt_run_"] {{ position: relative; margin-left: 6px; padding: 0 0 1.6rem 26px; }}
[class*="st-key-rt_run_"]::before {{
    content: ""; position: absolute; z-index: 1; left: -6px; top: 4px; width: 12px; height: 12px;
    border-radius: 50%; background: {MUTED};
}}
[class*="st-key-rt_run_"]::after {{
    content: ""; position: absolute; left: -1px; top: 10px; bottom: -10px; width: 2px; background: {LINE};
}}
[class*="st-key-rt_run_"][class*="_last"]::after {{ display: none; }}
[class*="st-key-rt_run_"][class*="_promoted"]::before {{ background: {PRIMARY}; }}
[class*="st-key-rt_run_"][class*="_rejected"]::before {{ background: {RED}; }}
[class*="st-key-rt_run_"] [data-testid="stExpander"] details {{ border: none; }}
[class*="st-key-rt_run_"] [data-testid="stExpander"] summary {{
    padding: 0; width: fit-content; color: {PRIMARY}; background: transparent;
}}
[class*="st-key-rt_run_"] [data-testid="stExpander"] summary p {{ font-size: 14px; }}
[class*="st-key-rt_run_"] [data-testid="stExpanderDetails"] {{
    margin-top: 0.6rem; padding: 14px 16px; border-radius: 8px; background: rgba(128,132,149,.08);
    max-width: 720px;
}}
</style>"""


# Status icon → (white glyph, circle colour); None = empty outlined circle. Drawn by hand because
# Streamlit's bundled Material Symbols font has no FILL axis.
_ICONS = {
    "check_circle": ("check", "#158237"),
    "cancel": ("close", RED),
    "warning": ("priority_high", "#b06d00"),
    "radio_button_unchecked": None,
}


def _icon_html(icon):
    base = "display:inline-flex;width:22px;height:22px;border-radius:50%;box-sizing:border-box;margin-top:1px"
    if _ICONS[icon] is None:
        return f'<span style="{base};border:2px solid {MUTED}"></span>'
    glyph, color = _ICONS[icon]
    return (f'<span style="{base};background:{color};color:#fff;align-items:center;justify-content:center;'
            f"font-family:'Material Symbols Rounded';font-size:16px;font-weight:700\">{glyph}</span>")


def _check(key, icon, title, detail):
    """Filled status icon with the title and explanation indented beside it. Returns the text column,
    so a caller can add a link under the explanation."""
    with st.container(horizontal=True, gap="small", key=key):
        st.html(_icon_html(icon), width="content")
        text = st.container(gap=None)
        text.markdown(f"**{title}**  \n:gray[{detail}]")
    return text


# ── 1. The model in use ────────────────────────────────────────────────────────
def _model_in_use(entry, audit_page):
    cur = entry["current"]
    version = next(v for v in entry["versions"] if v["file"] == cur)
    producer = next((r for r in entry["runs"] if r.get("promoted_as") == cur), None)

    st.html(f'<div style="font-size:1.9rem;font-weight:700;line-height:1.25">Model {_ver(entry, cur)} in use</div>')
    if producer:
        n = producer["data"]["corrections_used"]
        made = datetime.fromisoformat(version.get("created_at") or producer["started_at"])
        line = (f"Retrained with {n} reviewer-corrected image{'s' * (n != 1)} on {made:%-d %b %Y} and "
                "passed every safety check.")
    else:
        line = "The original model. It has not been retrained yet."
    st.markdown(f":gray[{line}]")
    if audit_page is not None:
        with st.container(key="rt_audit_link"):
            st.page_link(audit_page, label="How good is it? See Audit → AI quality", icon=":material/fact_check:")


# ── 3. Ready to retrain? / training in progress / last result ─────────────────
def _ready_card(ctx, entry, plan, plan_error, goto):
    domain, cur = ctx.domain, entry["current"]
    rt_new = new_corrections(plan, entry) if plan else 0
    control = latest_control(entry, cur)
    epochs = int(st.session_state.get("rt_epochs", DEFAULT_EPOCHS))
    title, items, step = _readiness(entry, plan, plan_error, rt_new, control, epochs)

    st.markdown("## Ready to retrain?")
    with st.container(border=True):
        left, right = st.columns([1.5, 1], gap="large", vertical_alignment="center")
        with left:
            st.markdown(f"#### {title}")
            for i, (icon, t, d) in enumerate(items):
                text = _check(f"rt_check_{i}", icon, t, d)
                if i == 0 and step == "review" and plan and plan["pool_size"]:
                    text.button("Collect corrections", type="tertiary", icon=":material/arrow_forward:",
                              on_click=goto, args=("Review progress",), key="rt_goto_progress",
                              help="Corrections submitted in Label Studio are collected on the Review "
                                   "progress tab.")
            if plan and any(plan["corrections_skipped"].values()):
                with st.expander("Left-out corrections"):
                    for split, files in plan["corrections_skipped"].items():
                        if files:
                            st.markdown(f"**{split.replace('_', ' ')}:** " + ", ".join(f"`{f}`" for f in files))

        with right:
            buttons = {
                "review": dict(label="Go to Review queue", icon=":material/rate_review:", key="rt_goto_queue",
                               on_click=goto, args=("Review queue",)),
                "retrain": dict(label="Retrain model", icon=":material/model_training:", key="rt_retrain_btn",
                                disabled=not plan or not rt_new,
                                help=(f"Trains on all {plan['corrections_used']} correction(s), {rt_new} of "
                                      f"which are new since {cur}." if plan and rt_new else
                                      "Needs new corrections first.")),
                "compare": dict(label="Run comparison", icon=":material/science:", key="rt_control_btn",
                                disabled=not plan,
                                help="Same training without corrections, to measure what extra training "
                                     "alone does. Never put into use."),
            }
            clicked = {}
            for name in [step] + [n for n in ("review", "retrain", "compare") if n != step]:
                clicked[name] = st.button(type="primary" if name == step else "secondary", width="stretch",
                                          **buttons[name])

            last = entry["runs"][-1] if entry["runs"] else None
            note = "Runs in the background, so you can leave this page."
            if last:
                note += f" Last run took {last['train_minutes']} min" + (
                    f" on {last['machine']}." if last.get("machine") else ".")
            st.caption(note, text_alignment="center")
            with st.expander("Advanced"):
                st.number_input("Epochs", min_value=1, max_value=300, value=DEFAULT_EPOCHS, step=5,
                                key="rt_epochs", help="Used by both the retrain and the comparison run.")

    if clicked["retrain"] or clicked["compare"]:
        job_start(domain, "retrain" if clicked["retrain"] else "control", epochs)
        st.rerun()


def _kind_label(job):
    return "Retrain" if job["kind"] == "retrain" else "Comparison run"


def _product(job):
    return next((label for label, d in LS_DOMAINS.items() if d == job["domain"]), job["domain"])


@st.fragment(run_every=5)
def _running_card():
    job = job_read()
    if not job or not job_running(job):
        st.rerun(scope="app")  # finished: redraw the page with the result and the new history
    st.markdown("## Training in progress")
    with st.container(border=True):
        started = datetime.fromisoformat(job["started"])
        elapsed = _duration((datetime.now() - started).total_seconds())
        st.markdown(f"**:material/hourglass_top: {_kind_label(job)} running** · {_product(job)}")
        epoch = job_epoch(job)
        if epoch:
            st.progress(min(epoch[0] / epoch[1], 1.0),
                        text=f"Epoch {epoch[0]} of {epoch[1]} · {elapsed} elapsed")
        else:
            st.caption(f"{elapsed} elapsed · started {started:%H:%M}. Scoring the current model first.")
        if st.button("Stop", icon=":material/stop:", key="rt_stop_btn"):
            job_stop(job)
            st.rerun(scope="app")
        with st.expander("Log (last lines)"):
            st.code(job_tail(job) or "starting…", language=None)


def _result_line(job):
    """One-line outcome of a finished job, plus whether it failed."""
    status = job_exit(job)
    kind = _kind_label(job)
    if status == "stopped":
        return f":orange[:material/stop_circle:] **{kind} stopped.** Nothing was saved.", False
    if status != "0":
        why = f"exit {status}" if status else "the process ended unexpectedly"
        return f":red[:material/cancel:] **{kind} failed** ({why}). See the log below.", True

    entry = load_registry()[job["domain"]]
    run = next((r for r in reversed(entry["runs"])
                if r.get("kind", "retrain") == job["kind"] and r["started_at"] >= job["started"]), None)
    if not run:
        return f":green[:material/check_circle:] **{kind} finished.**", False
    if job["kind"] == "control":
        return (f":green[:material/check_circle:] **Comparison run finished.** Its scores are in the "
                "training history below.", False)
    if run["promoted"]:
        return (f":green[:material/check_circle:] **Retrain finished** and passed every safety check. "
                f"{_ver(entry, run['promoted_as'])} is now in use.", False)
    failed = sum(not c["passed"] for c in run["promotion_checks"])
    return (f":orange[:material/do_not_disturb_on:] **Retrain finished but was not put into use**: it failed "
            f"{failed} of {len(run['promotion_checks'])} safety checks. "
            f"{_ver(entry, run['base_model'])} stays in use.", False)


def _result_card(job):
    line, failed = _result_line(job)
    st.markdown("## Last training run")
    with st.container(border=True):
        st.markdown(line)
        st.caption(f"{_product(job)} · {job['epochs']} epochs · started {_when(job['started'])}")
        with st.expander("Log (last lines)", expanded=failed):
            st.code(job_tail(job, 30) or "(empty log)", language=None)
        if st.button("Done", icon=":material/check:", key="rt_dismiss_btn"):
            job_dismiss(job)
            st.rerun()


# ── 4. Training history ────────────────────────────────────────────────────────
def _history(entry, domain):
    st.markdown("## Training history")
    runs = list(reversed(entry["runs"]))
    if not runs:
        st.html(f'<div style="border:1px dashed {LINE};border-radius:10px;padding:28px;text-align:center;'
                f'color:{MUTED};font-size:14px">This model has not been retrained yet.</div>')
        return

    box_counts = _box_counts(domain)
    timeline = st.container(gap=None)  # no gap, so each rail segment reaches the next dot
    for i, run in enumerate(runs):
        checks = _plain_checks(run, box_counts)
        failed = [c for c in checks if not c[0]]
        base_ver = _ver(entry, run["base_model"])
        n = run["data"]["corrections_used"]
        base, new = run["test_metrics_base"], run["test_metrics_new"]

        if run.get("kind") == "control":
            dot = MUTED
            title = "Comparison run without corrections"
            worse = failed[-1][1].replace(" noticeably", "") if failed else ""
            summary = (f"Same training as {'above' if i else 'a retrain'} but with no reviewer corrections, "
                       "to see what extra training alone does. Comparison runs are never put into use. "
                       + (f"This one would have failed: {worse[0].lower() + worse[1:]}."
                          if failed else "This one would have passed every check."))
        elif run["promoted"]:
            dot = PRIMARY
            title = f"Retrained with {n} corrections and put into use as {_ver(entry, run['promoted_as'])}"
            summary = (f"Passed all {len(checks)} safety checks. Compared with {base_ver} it "
                       f"{_tradeoff(base, new, numbers=True)}.")
        else:
            dot = RED
            title = f"Retrained with {n} corrections, not put into use"
            summary = (f"Failed {len(failed)} of {len(checks)} safety checks, so {base_ver} stayed in use. "
                       + " ".join(f"{c[1]}." for c in failed))

        kind = "control" if run.get("kind") == "control" else "promoted" if run["promoted"] else "rejected"
        last = "_last" if i == len(runs) - 1 else ""
        with timeline.container(key=f"rt_run_{i}_{kind}{last}", gap="small"):
            st.html(
                f'<div style="display:flex;flex-direction:column;gap:6px">'
                f'<span style="font-size:13px;color:{MUTED}">{_when(run["started_at"])}</span>'
                f'<span style="font-size:17px;font-weight:600">{html.escape(title)}</span>'
                f'<span style="font-size:15px;opacity:.8;max-width:720px">{html.escape(summary)}</span>'
                f'</div>'
            )
            with st.expander("Show safety checks"):
                for j, (passed, t, d) in enumerate(checks):
                    _check(f"rt_check_run{i}_{j}", "check_circle" if passed else "cancel", t, d)
                ctrl = next((r for r in entry["runs"] if r["run"] == run.get("compared_control_run")), None)
                if ctrl and run.get("kind") != "control":
                    cm = ctrl["test_metrics_new"]
                    st.markdown(f":gray[Against the comparison run (same training, no corrections) the "
                                f"overall score went from {cm['mAP50_95']:.3f} to {new['mAP50_95']:.3f}.]")
                meta = f"{run['hyperparameters']['epochs']} epochs · {run['train_minutes']} min"
                if run.get("machine"):
                    meta += f" · {run['machine']}"
                st.caption(f"`{run['run']}` · {meta}  \nOverall score is mAP50-95, lenient score is mAP50. "
                           f"Defect types with fewer than {MIN_CLASS_BOXES} test examples are not judged.")


# ── Entry point ────────────────────────────────────────────────────────────────
def render(ctx, goto, audit_page=None):
    """goto(section) switches the page's sub-section (used as a button on_click); audit_page is the
    Audit st.Page, linked to for the model's scores."""
    entry = load_registry()[ctx.domain]
    try:
        plan, plan_error = plan_dataset(ctx.domain)[0], None
    except SystemExit as e:
        plan, plan_error = None, str(e)

    st.html(CSS)
    _model_in_use(entry, audit_page)

    job = job_read()
    if job and job_running(job):
        _running_card()
    elif job and not job.get("dismissed"):
        _result_card(job)
    else:
        _ready_card(ctx, entry, plan, plan_error, goto)

    _history(entry, ctx.domain)
