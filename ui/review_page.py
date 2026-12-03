"""Review & Retrain page (Module 2): build the review queue, track Label Studio progress and collect
corrections, then retrain and compare against the current model."""
import json
import re
from datetime import datetime
from pathlib import Path

import streamlit as st

from retrain import (  # (ultralytics is only imported when training)
    MAX_CLASS_AP50_DROP,
    MAX_MAP50_DROP,
    MIN_CLASS_BOXES,
    latest_control,
    load_registry,
    new_corrections,
    plan_dataset,
)
from select_for_review import (
    DEFAULT_ACCEPT_MIN,
    DEFAULT_REVIEW_MIN,
    DEFAULT_SPOT_CHECK,
    build_queue_file,
    run_warnings,
    select_for_review,
)
from ui.common import (
    CORRECTIONS_DIR,
    LS_PROJECTS,
    OUTPUT_DIR,
    ROOT,
    fmt_change,
    job_exit,
    job_read,
    job_running,
    job_start,
    job_stop,
    job_tail,
    page_header,
    review_progress,
    run_ls_script,
    runs_for_domain,
)

PAGE_SIZE = 12


def _script_result(result, ok_text, fail_text):
    """Outcome of a Label Studio script: one clear line, with the script's output tucked away."""
    ok, log = result
    (st.success if ok else st.error)(ok_text if ok else fail_text)
    with st.expander("Script output", expanded=not ok):
        st.code(log or "(no output)", language=None)


def _sent_status(run_dir, domain):
    """What already happened to this run's review queue: when it was sent, how many corrections came
    back from it, and which promoted model was trained on them. None if it was never sent."""
    queue_path = run_dir / "review_queue.json"
    if not queue_path.exists():
        return None
    queue_file = json.loads(queue_path.read_text())

    collected, exports = set(), set()  # images, not rows: collecting twice repeats the same images
    for manifest_path in CORRECTIONS_DIR.glob(f"*/{domain}/manifest.json"):
        rows = [r for r in json.loads(manifest_path.read_text()) if r.get("source_run") == run_dir.name]
        if rows:
            collected |= {r["filename"] for r in rows}
            exports.add(manifest_path.parent.parent.name)

    trained_into = next(
        (run["promoted_as"] for run in load_registry()[domain]["runs"]
         if run.get("promoted") and exports & set(run.get("data", {}).get("corrections_exports", []))),
        None,
    )
    return {
        "sent_at": datetime.fromisoformat(queue_file["created_at"]),
        "queued": queue_file["summary"]["queued"],
        "collected": len(collected),
        "trained_into": trained_into,
    }


def _sent_panel(status, run_dir):
    """Shown instead of the queue for a run that was already sent. Returns True to show the queue anyway."""
    resend_key = f"rq_resend_{run_dir.name}"
    if st.session_state.get(resend_key):
        return True

    with st.container(border=True):
        st.markdown("#### :material/task_alt: Already sent for review")
        steps = [f":green-badge[:material/send: Sent {status['queued']} images · "
                 f"{status['sent_at']:%d %b %Y, %H:%M}]"]
        if status["collected"]:
            steps.append(f":green-badge[:material/rate_review: {status['collected']} corrections collected]")
        else:
            steps.append(":orange-badge[:material/hourglass_top: Corrections not collected yet]")
        if status["trained_into"]:
            steps.append(f":green-badge[:material/model_training: Used to train {status['trained_into']}]")
        st.markdown(" → ".join(steps))
        st.caption(
            "This run's flagged images are already in Label Studio, so there is nothing to send. "
            + ("Track the review in **Review progress**." if not status["collected"] else
               "To review newer images, run a new inspection on the Inspect page and pick that run above.")
        )
        if st.button("Send again", icon=":material/replay:", key=f"rq_resend_btn_{run_dir.name}",
                     help="Rebuild the queue for this run and send it to Label Studio a second time. "
                          "Images already there would be duplicated."):
            st.session_state[resend_key] = True
            st.rerun()

    if st.session_state.rq_send_log:
        _script_result(st.session_state.rq_send_log,
                       "Sent. Open Label Studio to start reviewing.",
                       "Sending failed. See the script output below.")
    return False


def _queue_tab(ctx):
    st.markdown("## Build the review queue")
    st.caption(
        "Pick an inspection run and the confidence range that counts as doubtful. Flagged images go to "
        "Label Studio with the model's boxes pre-drawn, so a reviewer only has to correct them."
    )

    runs = runs_for_domain(ctx.domain)
    if not runs:
        st.info(
            f"No {ctx.label} inspection runs yet. On the **Inspect** page, set the sidebar confidence "
            f"threshold to **{DEFAULT_REVIEW_MIN:.2f}** and run a batch inspection (e.g. on the "
            "production pool folder)."
        )
        return

    run_dir, results = runs[st.selectbox(
        "Inspection run",
        range(len(runs)),
        format_func=lambda i: (
            f"{runs[i][0].name} · {Path(runs[i][1][0].get('image_path', '?')).parent.name} · "
            f"{len(runs[i][1])} images · threshold {runs[i][1][0].get('conf_threshold', '?')}"
        ),
        key="rq_run",
    )]

    status = _sent_status(run_dir, ctx.domain)
    if status and not _sent_panel(status, run_dir):
        return

    review_min, accept_min = st.slider(
        "Doubtful confidence range",
        min_value=0.05,
        max_value=1.00,
        value=(DEFAULT_REVIEW_MIN, DEFAULT_ACCEPT_MIN),
        step=0.05,
        format="%.2f",
        help="Boxes in this range send their image to review. Below it: ignored as noise. "
             "Above it: trusted.",
        key="rq_band",
    )
    with st.expander("Advanced: spot check and manual flags"):
        a1, a2 = st.columns([2, 1], gap="medium")
        with a1:
            spot_check = st.slider(
                "Random spot check",
                min_value=0, max_value=30, value=int(DEFAULT_SPOT_CHECK * 100), step=1, format="%d%%",
                help="Share of auto-accepted images reviewed anyway, to catch missed defects.",
                key="rq_spot",
            ) / 100
        with a2:
            seed = int(st.number_input("Random seed", value=42, step=1, key="rq_seed",
                                       help="Fixes which images the spot check picks, so the queue is repeatable."))
        manual = st.multiselect(
            "Always send these images",
            [r["filename"] for r in results],
            key=f"rq_manual_{run_dir.name}",
        )

    if review_min >= accept_min:
        st.error("The lower end of the doubtful range must be below the upper end.")
        return
    for warning in run_warnings(results, review_min, manual):
        st.warning(warning)
    missing = [r["filename"] for r in results if r.get("image_path") and not Path(r["image_path"]).exists()]
    if missing:
        st.warning(
            f"{len(missing)} original image(s) no longer exist (moved or deleted, or uploaded before uploads "
            "were kept) and will be skipped. Re-run the inspection."
        )

    queue, accepted = select_for_review(results, review_min, accept_min, spot_check, manual, seed)

    # Which flagged images the user unticked; kept in session state so it survives paging
    excluded_key = f"rq_excluded_{run_dir.name}"
    excluded = st.session_state.setdefault(excluded_key, set())
    to_send = [q for q in queue if q["filename"] not in excluded]

    m1, m2, m3, m4 = st.columns(4, gap="small")
    m1.metric("Flagged for review", f"{len(queue)} / {len(results)}")
    m2.metric("Low confidence", sum("low_confidence" in q["reasons"] for q in queue))
    m3.metric("Spot check", sum("spot_check" in q["reasons"] for q in queue))
    m4.metric("Auto-accepted", len(accepted))

    b1, b2 = st.columns([1, 1], gap="small")
    with b1:
        send_clicked = st.button(
            f"Send {len(to_send)} image(s) to Label Studio",
            type="primary",
            icon=":material/send:",
            disabled=not ctx.ls_online or not to_send,
            help=None if ctx.ls_online else "Label Studio is offline. Start it with ./start_all.sh.",
            key="rq_send_btn",
        )
    with b2:
        st.link_button("Open Label Studio", ctx.ls_cfg["LS_URL"], icon=":material/open_in_new:",
                       key="rq_open_ls_1")

    if send_clicked:
        queue_path = run_dir / "review_queue.json"
        queue_file = build_queue_file(
            run_dir / "results.json", len(results), to_send, accepted,
            review_min, accept_min, spot_check, seed, [q["filename"] for q in queue if q["filename"] in excluded],
        )
        with open(queue_path, "w") as f:
            json.dump(queue_file, f, indent=2)
        with st.spinner("Sending to Label Studio…"):
            st.session_state.rq_send_log = run_ls_script(
                "module2/export_to_labelstudio.py", "--queue", str(queue_path)
            )
        if st.session_state.rq_send_log[0]:
            st.session_state.pop(f"rq_resend_{run_dir.name}", None)
        elif not status:
            queue_path.unlink(missing_ok=True)  # nothing reached Label Studio: don't mark the run as sent
    if st.session_state.rq_send_log:
        _script_result(st.session_state.rq_send_log,
                       "Sent. Open Label Studio to start reviewing.",
                       "Sending failed. See the script output below.")

    if not queue:
        return

    st.divider()
    pages = (len(queue) + PAGE_SIZE - 1) // PAGE_SIZE
    h1, h2 = st.columns([3, 1], gap="small")
    with h1:
        n_unticked = len(excluded & {q["filename"] for q in queue})
        st.markdown("**Flagged images** · untick any you don't want to send"
                    + (f" ({n_unticked} unticked)" if n_unticked else ""))
    with h2:
        page = st.number_input(f"Page (of {pages})", min_value=1, max_value=max(pages, 1), value=1,
                               key=f"rq_page_{run_dir.name}") if pages > 1 else 1

    def _toggle(filename, widget_key):
        if st.session_state[widget_key]:
            excluded.discard(filename)
        else:
            excluded.add(filename)

    output_paths = {r["filename"]: r["output_path"] for r in results}
    shown = queue[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
    cols_n = 4
    for i in range(0, len(shown), cols_n):
        for col, item in zip(st.columns(cols_n, gap="small"), shown[i : i + cols_n]):
            with col:
                if Path(output_paths[item["filename"]]).exists():
                    st.image(output_paths[item["filename"]], width="stretch")
                min_conf = f"{item['min_confidence']:.2f}" if item["min_confidence"] is not None else "—"
                widget_key = f"rq_send_{run_dir.name}_{item['filename']}"
                st.checkbox(
                    f"{item['filename'][:22]} · min {min_conf}",
                    value=item["filename"] not in excluded,
                    help=item["filename"],
                    key=widget_key,
                    on_change=_toggle,
                    args=(item["filename"], widget_key),
                )
                st.caption(", ".join(r.replace("_", " ") for r in item["reasons"]))


CORRECTION_PAGE_SIZE = 8


def _short_name(filename):
    """crazing_116_jpg.rf.b2e1….jpg -> crazing_116 (drop the Roboflow export hash)."""
    return re.sub(r"_(jpg|jpeg|png|bmp)\.rf\.[0-9a-f]+$", "", Path(filename).stem, flags=re.I)


@st.cache_data(show_spinner=False)
def _draw_corrected(image_path, label_path, class_names):
    """The reviewer's final boxes (YOLO label file) drawn in the same style and class colours as the
    model's annotated output, so before and after are directly comparable."""
    import cv2
    from ultralytics.utils.plotting import Annotator, colors

    img = cv2.imread(image_path)
    if img is None:
        return None
    h, w = img.shape[:2]
    ann = Annotator(img, line_width=None, example=str(class_names))
    if Path(label_path).exists():
        for line in Path(label_path).read_text().splitlines():
            parts = line.split()
            if len(parts) != 5:
                continue
            cls, cx, cy, bw, bh = int(parts[0]), *map(float, parts[1:])
            box = [(cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h]
            name = class_names[cls] if cls < len(class_names) else str(cls)
            ann.box_label(box, name, color=colors(cls, True))
    return cv2.cvtColor(ann.result(), cv2.COLOR_BGR2RGB)


def _correction_card(m, export_dir, class_names):
    stem = Path(m["filename"]).stem
    before = OUTPUT_DIR / m["source_run"] / f"{stem}_detected.jpg"
    after = _draw_corrected(str(export_dir / "images" / m["filename"]),
                            str(export_dir / "labels" / f"{stem}.txt"), class_names)
    with st.container(border=True):
        c1, c2 = st.columns(2, gap="small")
        with c1:
            if before.exists():
                st.image(str(before), width="stretch")
            else:
                st.caption("Model output not found")
            st.caption(f"Model · {m['predicted_boxes']} box(es)")
        with c2:
            if after is not None:
                st.image(after, width="stretch")
            else:
                st.caption("Image not found")
            st.caption(f"Reviewer · {m['final_boxes']} box(es)")

        if m["unchanged"]:
            badge = ":green-badge[:material/check: Accepted as-is]"
            change = f"{m['predicted_boxes']} box(es) confirmed"
        else:
            badge = ":orange-badge[:material/edit: Corrected]"
            change = (f"{m['predicted_boxes']} → {m['final_boxes']} boxes · "
                      f"kept {m['boxes_kept']} of {m['predicted_boxes']}")
        st.markdown(f"{badge} {change}")
        raw = m["review_reasons"]
        raw = raw if isinstance(raw, list) else str(raw).split(",")
        reasons = ", ".join(r.strip().replace("_", " ") for r in raw if r.strip())
        st.caption(f"**{_short_name(m['filename'])}** · {reasons or 'no reason recorded'}",
                   help=m["filename"])


def _latest_corrections(ctx):
    """Latest corrections export for this model: what the reviewer changed, image by image."""
    exports = sorted(CORRECTIONS_DIR.glob(f"*/{ctx.domain}/manifest.json"), reverse=True)
    if not exports:
        return
    export_dir = exports[0].parent
    manifest = json.loads(exports[0].read_text())
    classes_txt = export_dir / "classes.txt"
    class_names = tuple(classes_txt.read_text().split()) if classes_txt.exists() else ()

    st.divider()
    st.markdown("### Latest corrections")
    if not manifest:
        st.caption(f"No reviewed images in `{export_dir.relative_to(ROOT)}`.")
        return

    corrected = sum(not m["unchanged"] for m in manifest)
    reviewers = sorted({m["reviewer"] for m in manifest})
    collected = export_dir.parent.name
    try:
        collected = datetime.strptime(collected, "%Y-%m-%d_%H%M%S").strftime("%d %b %Y, %H:%M")
    except ValueError:
        pass
    st.caption(f"Collected {collected} · reviewed by {', '.join(reviewers)} · "
               f"`{export_dir.relative_to(ROOT)}`")

    m1, m2, m3, m4 = st.columns(4, gap="small")
    m1.metric("Images reviewed", len(manifest))
    m2.metric("Corrected", corrected)
    m3.metric("Accepted as-is", len(manifest) - corrected)
    m4.metric("Boxes (model → final)",
              f"{sum(m['predicted_boxes'] for m in manifest)} → {sum(m['final_boxes'] for m in manifest)}",
              help="Total boxes the model drew vs. total boxes after review, across all images.")

    f1, f2 = st.columns([3, 1], gap="small")
    with f1:
        show = st.segmented_control(
            "Show", ["All", "Corrected", "Accepted as-is"], default="All",
            key=f"rc_filter_{ctx.domain}", label_visibility="collapsed",
        ) or "All"
    items = [m for m in manifest
             if show == "All" or (show == "Corrected") == (not m["unchanged"])]
    pages = max((len(items) + CORRECTION_PAGE_SIZE - 1) // CORRECTION_PAGE_SIZE, 1)
    with f2:
        page = st.number_input(f"Page (of {pages})", min_value=1, max_value=pages, value=1,
                               key=f"rc_page_{ctx.domain}_{show}") if pages > 1 else 1

    if not items:
        st.caption(f"No {show.lower()} images in this export.")
    shown = items[(page - 1) * CORRECTION_PAGE_SIZE : page * CORRECTION_PAGE_SIZE]
    for i in range(0, len(shown), 2):
        for col, m in zip(st.columns(2, gap="small"), shown[i : i + 2]):
            with col:
                _correction_card(m, export_dir, class_names)

    with st.expander("Full correction log"):
        st.dataframe(
            [{
                "Image": m["filename"],
                "Reviewer": m["reviewer"],
                "Reviewed at": m["reviewed_at"],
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


def _progress_tab(ctx):
    st.markdown("## Review progress and corrections")
    st.caption(
        "How many flagged images have been reviewed in Label Studio. Collect the submitted corrections "
        "to turn them into training data in `module2/corrections/`."
    )

    project_title = LS_PROJECTS[ctx.label]
    progress = review_progress(ctx.ls_cfg, project_title, ctx.domain) if ctx.ls_online else None

    if ctx.ls_online and progress is None:
        st.info(
            f"Project '{project_title}' not found. Create it with "
            "`.venv-labelstudio/bin/python module2/setup_labelstudio_projects.py`."
        )
    elif progress:
        queued, reviewed, skipped, not_collected = progress
        m1, m2, m3, m4 = st.columns(4, gap="small")
        m1.metric("In review queue", queued)
        m2.metric("Reviewed", reviewed)
        m3.metric("Skipped", skipped)
        m4.metric("Remaining", queued - reviewed - skipped)
        if queued:
            st.progress((reviewed + skipped) / queued)

        b1, b2 = st.columns([1, 1], gap="small")
        with b1:
            collect_clicked = st.button(
                f"Collect {not_collected} new correction(s)",
                type="primary",
                icon=":material/download:",
                disabled=not not_collected,
                help=None if not_collected else "Every reviewed image is already collected. Review more "
                                                "images in Label Studio first.",
                key="rq_collect_btn",
            )
            if reviewed > not_collected:
                st.caption(f"{reviewed - not_collected} reviewed image(s) already collected into "
                           "`module2/corrections/`.")
        with b2:
            st.link_button("Open Label Studio", ctx.ls_cfg["LS_URL"], icon=":material/open_in_new:",
                           key="rq_open_ls_2")

        if collect_clicked:
            with st.spinner("Collecting corrections…"):
                st.session_state.rq_collect_log = run_ls_script(
                    "module2/import_corrections.py", "--domain", ctx.domain
                )
        if st.session_state.rq_collect_log:
            _script_result(st.session_state.rq_collect_log, "Corrections collected.",
                           "Collecting failed. See the script output below.")

    _latest_corrections(ctx)


def _retrain_tab(ctx):
    rt_domain = ctx.domain
    st.markdown("## Retrain the model")
    st.caption(
        "Fine-tune the current model on its training set plus the collected corrections, test the old and "
        "new model on the same fixed test split, and keep the new one only if it passes every check. "
        "Runs `module2/retrain.py` in the background (~1 h for 30 epochs)."
    )

    rt_entry = load_registry()[rt_domain]
    rt_current = rt_entry["current"]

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
        d1.metric("Usable corrections", rt_plan["corrections_used"],
                  delta=f"{rt_new} new", delta_color="normal" if rt_new else "off",
                  help=f"All corrections are used in every retrain. 'New' = not yet in {rt_current}.")
        d2.metric("Skipped (leakage)", n_skipped)
        d3.metric("Train images", rt_plan["train_images"])
        d4.metric("Val images", rt_plan["val_images"], help=f"Production pool of {rt_plan['pool_size']} held out")
        d5.metric("Test images (fixed)", rt_plan["test_images"])
        if not rt_plan["pool_size"]:
            st.info("No production pool yet. Run `.venv/bin/python module2/make_production_pool.py`.")
        if n_skipped:
            with st.expander(f"{n_skipped} correction(s) skipped: these images are in the test or validation "
                             "split and would inflate the scores", icon=":material/warning:"):
                for split, files in skipped.items():
                    if files:
                        st.markdown(f"**{split.replace('_', ' ')}:** " + ", ".join(f"`{f}`" for f in files))
        if not rt_plan["corrections_used"]:
            st.caption("No usable corrections yet. Inspect the production pool folder "
                       f"(`{rt_domain}_pool`), review the flagged images, then collect corrections.")
        elif not rt_new:
            st.caption(f"All {rt_plan['corrections_used']} corrections are already in `{rt_current}`. "
                       "Retraining on the same data would not add anything, so collect new corrections "
                       "first. They stay in the training data for every future retrain.")

    rt_job = job_read()
    rt_busy = bool(rt_job) and job_running(rt_job)
    rt_control = latest_control(rt_entry, rt_current)

    st.markdown("**Run**")
    r1, r2, r3 = st.columns([1, 1.3, 1.6], gap="small")
    with r1:
        rt_epochs = int(st.number_input("Epochs", min_value=1, max_value=300, value=30, step=5, key="rt_epochs"))
    with r2:
        st.write("")
        rt_control_clicked = st.button(
            "Run control (no corrections)", icon=":material/science:",
            disabled=rt_busy or not rt_plan, key="rt_control_btn",
            help="Same training without corrections, to measure what extra training alone does. Never promoted.",
        )
    with r3:
        st.write("")
        rt_retrain_clicked = st.button(
            f"Retrain with {rt_new} new correction(s)",
            type="primary",
            icon=":material/model_training:",
            disabled=rt_busy or not rt_plan or not rt_new,
            help=f"Trains on all {rt_plan['corrections_used'] if rt_plan else 0} correction(s), "
                 f"{rt_new} of which are new since {rt_current}.",
            key="rt_retrain_btn",
        )
    if rt_control:
        same = rt_control["hyperparameters"]["epochs"] == rt_epochs
        st.caption(f"Control for `{rt_current}`: `{rt_control['run']}` "
                   f"({rt_control['hyperparameters']['epochs']} epochs)"
                   + ("" if same else ". Different epochs from the run you are about to start."))
    else:
        st.caption(f"No control run yet for `{rt_current}`. Run it first, with the same epochs, so "
                   "the retrain result can be compared against extra training alone.")

    if rt_control_clicked or rt_retrain_clicked:
        job_start(rt_domain, "control" if rt_control_clicked else "retrain", rt_epochs)
        st.session_state.rt_was_running = True
        st.rerun()

    # Job status (auto-refreshes every 5 s while a run is going)
    @st.fragment(run_every=5 if rt_busy else None)
    def _retrain_status():
        job = job_read()
        if not job:
            return
        running = job_running(job)
        if not running and st.session_state.get("rt_was_running"):
            st.session_state.rt_was_running = False
            st.rerun(scope="app")  # refresh versions/history once the run ends
        label = f"{job['kind']} run · {job['domain']} · {job['epochs']} epochs · started {job['started']}"
        if running:
            st.session_state.rt_was_running = True
            st.info(f"Running: {label}", icon=":material/hourglass_top:")
            st.code(job_tail(job) or "starting…", language=None)
            if st.button("Stop", icon=":material/stop:", key="rt_stop_btn"):
                job_stop(job)
                st.rerun(scope="app")
        else:
            status = job_exit(job)
            if status == "0":
                st.success(f"Finished: {label}")
            elif status == "stopped":
                st.warning(f"Stopped: {label}")
            else:
                st.error(f"Failed (exit {status}): {label}")
            with st.expander("Log (last lines)", expanded=status not in ("0", "stopped")):
                st.code(job_tail(job, 30), language=None)

    _retrain_status()

    rt_runs = list(reversed(rt_entry["runs"]))
    if rt_runs:
        st.divider()
        st.markdown("**Run history**")
        st.dataframe(
            [{
                "Run": r["run"],
                "Type": r.get("kind", "retrain"),
                "Base model": r["base_model"],
                "Epochs": r["hyperparameters"]["epochs"],
                "Corrections": r["data"]["corrections_used"],
                "Test mAP50-95": fmt_change(r["test_metrics_base"], r["test_metrics_new"], "mAP50_95"),
                "Test mAP50": fmt_change(r["test_metrics_base"], r["test_metrics_new"], "mAP50"),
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
            st.markdown(f"{'✅' if c['passed'] else '❌'} **{c['check']}**: {c['detail']}")
        ctrl = next((r for r in rt_entry["runs"] if r["run"] == run.get("compared_control_run")), None)
        if ctrl:
            cm, nm = ctrl["test_metrics_new"], run["test_metrics_new"]
            st.markdown(f"**vs control** `{ctrl['run']}` (same training, no corrections): "
                        f"mAP50-95 {fmt_change(cm, nm, 'mAP50_95')}, mAP50 {fmt_change(cm, nm, 'mAP50')}")
        st.caption(
            f"Promotion rule: mAP50-95 must not drop · mAP50 may drop at most {MAX_MAP50_DROP} · "
            f"no class AP50 may drop more than {MAX_CLASS_AP50_DROP} (classes with ≥{MIN_CLASS_BOXES} "
            "test boxes). All scores are on the fixed test split."
        )


def render(ctx):
    page_header("Review & Retrain", ctx,
                "Send doubtful detections to human review, collect the corrections, and retrain.")
    if not ctx.ls_online:
        st.warning(
            "Label Studio is not running, so images can't be sent or collected. Start everything with "
            "`./start_all.sh` (or `./module2/start_labelstudio.sh`), then refresh this page.",
            icon=":material/cloud_off:",
        )
    queue, progress, retrain = st.tabs(["Review queue", "Review progress", "Retrain"])
    with queue:
        _queue_tab(ctx)
    with progress:
        _progress_tab(ctx)
    with retrain:
        _retrain_tab(ctx)
