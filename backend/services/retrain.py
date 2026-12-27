"""Retrain section, written for QA engineers rather than ML people: which model is in use, whether a
retrain is worth running now, the running job, and past runs in plain language."""
from datetime import datetime
from functools import lru_cache

from backend import retrain_job
from backend.dataset_config import DATASETS
from backend.review.retrain import (
    MAX_CLASS_AP50_DROP,
    MAX_MAP50_DROP,
    MIN_CLASS_BOXES,
    latest_control,
    load_registry,
    new_corrections,
    plan_dataset,
    test_box_counts,
)
from backend.services.text import and_join, duration, pair, pretty, tradeoff, when

DEFAULT_EPOCHS = 30


@lru_cache(maxsize=8)
def box_counts(domain: str) -> dict:
    return test_box_counts(domain)


def ver(entry: dict, file: str) -> str:
    v = next((v for v in entry["versions"] if v["file"] == file), None)
    return f"v{v['version']}" if v else file


def plain_checks(run: dict, counts: dict) -> list[tuple[bool, str, str]]:
    """The run's three safety checks as (passed, title, detail) in plain language. Pass/fail is
    the stored result; only the wording is rebuilt from the stored scores."""
    stored = run.get("promotion_checks", [])
    if len(stored) != 3:
        return [(c["passed"], c["check"], c["detail"]) for c in stored]
    base, new = run["test_metrics_base"], run["test_metrics_new"]
    (p_overall, p_lenient, p_class) = (c["passed"] for c in stored)
    o0, o1, l0, l1 = base["mAP50_95"], new["mAP50_95"], base["mAP50"], new["mAP50"]

    checks = [
        (p_overall, "Overall score did not drop" if p_overall else "Overall score dropped",
         f"Went from {pair(o0, o1)}."),
        (p_lenient,
         f"Lenient score stayed within {MAX_MAP50_DROP}" if p_lenient
         else f"Lenient score dropped more than {MAX_MAP50_DROP}",
         f"Went from {pair(l0, l1)}" + (f", a drop of {l0 - l1:.4f}." if l1 < l0 else ".")),
    ]

    b_cls, n_cls = base["per_class_AP50"], new["per_class_AP50"]
    judged = [c for c, n in counts.items() if n >= MIN_CLASS_BOXES]
    unjudged = [pretty(c).lower() for c, n in counts.items() if n < MIN_CLASS_BOXES]
    worse = [c for c in judged if n_cls.get(c, 0) < b_cls.get(c, 0) - MAX_CLASS_AP50_DROP]
    if p_class:
        detail = f"Checked {len(judged)} types."
    elif worse:
        detail = "; ".join(f"{pretty(c)} dropped from {b_cls.get(c, 0):.3f} to {n_cls.get(c, 0):.3f}"
                           for c in worse) + f", more than the {MAX_CLASS_AP50_DROP} allowed."
    else:  # test labels changed since the run: fall back to what was recorded
        detail = stored[2]["detail"]
    if unjudged:
        detail += f" {and_join(unjudged).capitalize()} {'has' if len(unjudged) == 1 else 'have'} " \
                  "too few test examples to judge."
    checks.append((p_class,
                   "No defect type got noticeably worse" if p_class
                   else f"{and_join([pretty(c) for c in worse]) if worse else 'A defect type'} got noticeably worse",
                   detail))
    return checks


def readiness(entry: dict, plan, plan_error, rt_new: int, control, epochs: int):
    """(card title, [(icon, title, detail)], next step: 'review' | 'compare' | 'retrain')."""
    v = ver(entry, entry["current"])
    items = []
    if plan is None:
        items.append(("cancel", "The training data can't be prepared", plan_error))
        title, step = "Not yet: the training data can't be prepared.", "review"
    elif not plan["pool_size"]:
        items.append(("cancel", "No production pool yet",
                      "Create it with `.venv/bin/python -m backend.review.make_production_pool`."))
        title, step = "Not yet: there is no production pool to review.", "review"
    elif not plan["corrections_used"]:
        items.append(("cancel", "No corrections collected yet",
                      "Review flagged images in Label Studio, then collect the corrections on the "
                      "Review progress tab."))
        title, step = "Not yet: there are no corrections to learn from.", "review"
    elif not rt_new:
        n = plan["corrections_used"]
        items.append(("cancel", f"No new corrections since {v}",
                      f"All {n} corrections collected so far are already in {v}. Retraining on the "
                      "same data would not change anything."))
        title, step = "Not yet: review more images first.", "review"
    else:
        n = plan["corrections_used"]
        items.append(("check_circle", f"{rt_new} new correction{'s' * (rt_new != 1)} since {v}",
                      f"The retrain learns from all {n} collected so far."))
        title, step = None, None

    if plan:
        n_skipped = sum(len(x) for x in plan["corrections_skipped"].values())
        if n_skipped:
            items.append(("warning", f"{n_skipped} correction{'s' * (n_skipped != 1)} left out",
                          "These images are test or validation images. Training on them would make the "
                          "scores look better than they are."))

    if not control:
        items.append(("radio_button_unchecked", f"No comparison run for {v} yet",
                      "Recommended. Shows whether a future improvement comes from the corrections or "
                      "just from training longer."))
    elif control["hyperparameters"]["epochs"] != epochs:
        items.append(("warning", f"Comparison run used {control['hyperparameters']['epochs']} epochs, not {epochs}",
                      "Set the same epochs under Advanced, or run a new comparison, so the two runs "
                      "can be compared fairly."))
    else:
        items.append(("check_circle", f"Comparison run done for {v}",
                      f"{when(control['started_at'])}, {epochs} epochs. The retrain will be compared "
                      "against it."))
    items.append(("check_circle", "Nothing else is training", "The training machine is free."))

    if step is None:
        if not control:
            title, step = "Almost: run a comparison first.", "compare"
        else:
            title, step = f"Ready: {rt_new} new correction{'s' * (rt_new != 1)} to learn from.", "retrain"
    return title, items, step


def model_in_use(entry: dict) -> dict:
    cur = entry["current"]
    version = next(v for v in entry["versions"] if v["file"] == cur)
    producer = next((r for r in entry["runs"] if r.get("promoted_as") == cur), None)
    if producer:
        n = producer["data"]["corrections_used"]
        made = datetime.fromisoformat(version.get("created_at") or producer["started_at"])
        line = (f"Retrained with {n} reviewer-corrected image{'s' * (n != 1)} on {made:%-d %b %Y} and "
                "passed every safety check.")
    else:
        line = "The original model. It has not been retrained yet."
    return {"version": ver(entry, cur), "file": cur, "line": line}


def readiness_view(domain: str, epochs: int = DEFAULT_EPOCHS) -> dict:
    entry = load_registry()[domain]
    try:
        plan, plan_error = plan_dataset(domain)[0], None
    except SystemExit as e:
        plan, plan_error = None, str(e)
    rt_new = new_corrections(plan, entry) if plan else 0
    cur = entry["current"]
    control = latest_control(entry, cur)
    title, items, step = readiness(entry, plan, plan_error, rt_new, control, epochs)
    last = entry["runs"][-1] if entry["runs"] else None
    note = "Runs in the background, so you can leave this page."
    if last:
        note += f" Last run took {last['train_minutes']} min" + (f" on {last['machine']}." if last.get("machine") else ".")
    can_retrain = bool(plan and rt_new)
    return {
        "model": model_in_use(entry),
        "title": title,
        "step": step,
        "items": [{"icon": i, "title": t, "detail": d} for i, t, d in items],
        "left_out": ({k: v for k, v in plan["corrections_skipped"].items() if v} if plan else {}),
        "pool_size": plan["pool_size"] if plan else 0,
        "corrections_used": plan["corrections_used"] if plan else 0,
        "new_corrections": rt_new,
        "can_retrain": can_retrain,
        "can_compare": plan is not None,
        "retrain_hint": (f"Trains on all {plan['corrections_used']} correction(s), {rt_new} of which are new "
                         f"since {cur}." if can_retrain else "Needs new corrections first."),
        "compare_hint": "Same training without corrections, to measure what extra training alone does. "
                        "Never put into use.",
        "note": note,
        "default_epochs": DEFAULT_EPOCHS,
        "epochs": epochs,
    }


# ── Running job ─────────────────────────────────────────────────────────────────
def kind_label(job: dict) -> str:
    return "Retrain" if job["kind"] == "retrain" else "Comparison run"


def product_label(job: dict) -> str:
    return DATASETS[job["domain"]]["label"] if job["domain"] in DATASETS else job["domain"]


def result_line(job: dict) -> tuple[str, str, bool]:
    """(tone, one-line outcome of a finished job, whether it failed). tone: green | orange | red."""
    status = retrain_job.exit_status(job)
    kind = kind_label(job)
    if status == "stopped":
        return "orange", f"{kind} stopped. Nothing was saved.", False
    if status != "0":
        why = f"exit {status}" if status else "the process ended unexpectedly"
        return "red", f"{kind} failed ({why}). See the log below.", True

    entry = load_registry()[job["domain"]]
    run = next((r for r in reversed(entry["runs"])
                if r.get("kind", "retrain") == job["kind"] and r["started_at"] >= job["started"]), None)
    if not run:
        return "green", f"{kind} finished.", False
    if job["kind"] == "control":
        return "green", "Comparison run finished. Its scores are in the training history below.", False
    if run["promoted"]:
        if run.get("benchmark_error"):
            return "orange", f"{ver(entry, run['promoted_as'])} is now in use. Benchmark failed. See the log below.", False
        return "green", (f"Retrain finished and passed every safety check. "
                         f"{ver(entry, run['promoted_as'])} is now in use."), False
    failed = sum(not c["passed"] for c in run["promotion_checks"])
    return "orange", (f"Retrain finished but was not put into use: it failed {failed} of "
                      f"{len(run['promotion_checks'])} safety checks. {ver(entry, run['base_model'])} stays in use."), False


def job_view() -> dict:
    """State of the background job: none | running | finished (not yet dismissed) | dismissed."""
    job = retrain_job.read()
    if not job:
        return {"state": "none"}
    base = {"domain": job["domain"], "product": product_label(job), "kind": job["kind"],
            "kind_label": kind_label(job), "epochs": job["epochs"], "started": job["started"]}
    if retrain_job.is_running(job):
        started = datetime.fromisoformat(job["started"])
        ep = retrain_job.epoch(job)
        return {**base, "state": "running", "elapsed": duration((datetime.now() - started).total_seconds()),
                "epoch": ep[0] if ep else None, "epochs_total": ep[1] if ep else None,
                "log": retrain_job.tail(job) or "starting…"}
    if job.get("dismissed"):
        return {**base, "state": "dismissed"}
    tone, line, failed = result_line(job)
    return {**base, "state": "finished", "tone": tone, "line": line, "failed": failed,
            "log": retrain_job.tail(job, 30) or "(empty log)"}


def active_domain() -> str | None:
    """Domain being retrained right now, if any (drives the 'inspection may be slow' banner)."""
    job = retrain_job.read()
    return job["domain"] if job and retrain_job.is_running(job) else None


# ── Training history ────────────────────────────────────────────────────────────
def history(domain: str) -> list[dict]:
    entry = load_registry()[domain]
    counts = box_counts(domain)
    out = []
    runs = list(reversed(entry["runs"]))
    for i, run in enumerate(runs):
        checks = plain_checks(run, counts)
        failed = [c for c in checks if not c[0]]
        base_ver = ver(entry, run["base_model"])
        n = run["data"]["corrections_used"]
        base, new = run["test_metrics_base"], run["test_metrics_new"]

        if run.get("kind") == "control":
            kind = "control"
            title = "Comparison run without corrections"
            worse = failed[-1][1].replace(" noticeably", "") if failed else ""
            summary = (f"Same training as {'above' if i else 'a retrain'} but with no reviewer corrections, "
                       "to see what extra training alone does. Comparison runs are never put into use. "
                       + (f"This one would have failed: {worse[0].lower() + worse[1:]}."
                          if failed else "This one would have passed every check."))
        elif run["promoted"]:
            kind = "promoted"
            title = f"Retrained with {n} corrections and put into use as {ver(entry, run['promoted_as'])}"
            summary = (f"Passed all {len(checks)} safety checks. Compared with {base_ver} it "
                       f"{tradeoff(base, new, numbers=True)}.")
            if run.get("benchmark_error"):
                summary += " The automatic benchmark failed."
        else:
            kind = "rejected"
            title = f"Retrained with {n} corrections, not put into use"
            summary = (f"Failed {len(failed)} of {len(checks)} safety checks, so {base_ver} stayed in use. "
                       + " ".join(f"{c[1]}." for c in failed))

        ctrl = next((r for r in entry["runs"] if r["run"] == run.get("compared_control_run")), None)
        control_note = None
        if ctrl and run.get("kind") != "control":
            control_note = (f"Against the comparison run (same training, no corrections) the overall score "
                            f"went from {ctrl['test_metrics_new']['mAP50_95']:.3f} to {new['mAP50_95']:.3f}.")
        meta = f"{run['hyperparameters']['epochs']} epochs · {run['train_minutes']} min"
        if run.get("machine"):
            meta += f" · {run['machine']}"
        out.append({
            "run": run["run"], "kind": kind, "when": when(run["started_at"]), "title": title,
            "summary": summary, "control_note": control_note, "meta": meta,
            "min_class_boxes": MIN_CLASS_BOXES,
            "checks": [{"passed": p, "title": t, "detail": d} for p, t, d in checks],
        })
    return out
