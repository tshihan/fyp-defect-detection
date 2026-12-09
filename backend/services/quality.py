"""AI quality, written for QA engineers: which model is in use, three plain answers about the latest
retrain (compared with the version it replaced), what changed on the line, how well each defect type is
found, and every version. The raw scores ride along so the page can show them on request."""
from backend.review.retrain import MAX_CLASS_AP50_DROP, MIN_CLASS_BOXES, load_registry
from backend.services.retrain import box_counts
from backend.services.text import and_join, day, pretty, signed

SAME = 0.01  # overall-score differences smaller than this can happen by chance on the test split

# AP50 rating floor -> label
_RATINGS = [(0.85, "Good"), (0.60, "Fair"), (0.00, "Weak")]
_ORDER = {"Weak": 0, "Fair": 1, "Good": 2}


def rating(ap: float) -> str:
    return next(label for floor, label in _RATINGS if ap >= floor)


def _ver(entry: dict, file: str) -> dict | None:
    return next((v for v in entry["versions"] if v["file"] == file), None)


def _answer(question: str, color: str, text: str, why: str, raw: str) -> dict:
    return {"question": question, "color": color, "answer": text, "why": why, "raw": raw}


def overall_answer(question: str, base: dict, new: dict, old_label: str) -> dict:
    d = new["mAP50_95"] - base["mAP50_95"]
    raw = f"mAP50-95 {base['mAP50_95']:.3f} → {new['mAP50_95']:.3f} ({signed(d)})"
    if d > SAME:
        return _answer(question, "green", "Yes", f"Its overall score is clearly higher than {old_label}'s.", raw)
    if d < -SAME:
        return _answer(question, "red", "Worse", f"Its overall score is clearly lower than {old_label}'s.", raw)
    side = "higher" if d > 0 else "lower" if d < 0 else "the same"
    return _answer(question, "gray", "About the same",
                   f"Its overall score is only slightly {side}, small enough to be chance." if d
                   else "Its overall score is the same.", raw)


def control_for(entry: dict, run: dict) -> dict | None:
    """The comparison run recorded for this retrain, counted only if it trained the same way."""
    ctrl = next((r for r in entry["runs"] if r["run"] == run.get("compared_control_run")), None)
    if ctrl and ctrl["base_model"] == run["base_model"] and \
            ctrl["hyperparameters"]["epochs"] == run["hyperparameters"]["epochs"]:
        return ctrl
    return None


def corrections_answer(question: str, entry: dict, run: dict) -> dict:
    ctrl = control_for(entry, run)
    if not ctrl:
        return _answer(question, "gray", "Not tested",
                       "There is no comparison run with the same starting model and epochs, so the effect of "
                       "the corrections can't be separated from extra training. Start one on "
                       "Review & Retrain → Retrain.", "no matching comparison run")
    c, n = ctrl["test_metrics_new"]["mAP50_95"], run["test_metrics_new"]["mAP50_95"]
    d = n - c
    raw = f"vs comparison run {c:.3f} → {n:.3f} ({signed(d)})"
    if d > SAME:
        return _answer(question, "green", "Yes",
                       "It scored clearly higher than training the same way without corrections.", raw)
    if d < -SAME:
        return _answer(question, "red", "No", "Training the same way without corrections scored clearly higher.", raw)
    return _answer(question, "orange", "Not shown yet",
                   f"Training the same way without corrections scored a little {'higher' if d < 0 else 'lower'}. "
                   "More corrections are needed to see their effect.", raw)


def worse_types_answer(question: str, run: dict, base: dict, new: dict, counts: dict) -> dict:
    judged = [k for k in new["per_class_AP50"] if counts.get(k, 0) >= MIN_CLASS_BOXES]
    drops = {k: new["per_class_AP50"][k] - base["per_class_AP50"][k] for k in judged}
    check = next((c for c in run.get("promotion_checks", []) if "class AP50" in c["check"]), None)
    worst = min(drops, key=drops.get) if drops else None
    raw = (f"max judged AP50 drop {signed(drops[worst])} ({pretty(worst).lower()}), "
           f"limit −{MAX_CLASS_AP50_DROP:.2f}" if worst else "no defect type has enough test examples")
    if check and not check["passed"]:
        bad = [pretty(k) for k in judged if drops[k] < -MAX_CLASS_AP50_DROP] or ["At least one type"]
        return _answer(question, "red", "Yes", f"{and_join(bad)} got noticeably worse.", raw)
    return _answer(question, "green", "No",
                   f"None of the {len(judged)} types with enough test examples dropped noticeably.", raw)


def _per100(x: float) -> int:
    return round(x * 100)


def line_card(label: str, help_: str, before: int, after: int, unit: str, more_is_better: bool, noun: str,
              old_label: str, raw: str) -> dict:
    d = after - before
    good = (d > 0) == more_is_better
    if d:
        verdict, tone = f"{abs(d)} {'more' if d > 0 else 'fewer'} {noun} · {'better' if good else 'worse'}", \
            "good" if good else "bad"
    else:
        verdict, tone = f"Same as {old_label}", "same"
    return {"label": label, "help": help_, "before": before, "after": after, "unit": unit,
            "verdict": verdict, "tone": tone, "raw": raw}


def class_rows(new: dict, base: dict | None, counts: dict) -> list[dict]:
    rows = []
    for k, ap in new["per_class_AP50"].items():
        label = rating(ap)
        few = counts.get(k, 0) < MIN_CLASS_BOXES
        d = None if base is None else ap - base["per_class_AP50"][k]
        if d is None:
            change, tone = "", "same"
        elif few:
            change, tone = "Not judged", "same"
        elif d >= MAX_CLASS_AP50_DROP:
            change, tone = "Better", "good"
        elif d <= -MAX_CLASS_AP50_DROP:
            change, tone = "Worse", "bad"
        else:
            change, tone = "About the same", "same"
        rows.append({
            "name": pretty(k), "rating": label, "ap50": round(ap, 4), "change": change, "tone": tone,
            "raw": f"AP50 {ap:.3f}" + ("" if d is None else f" ({signed(d)})"),
            "note": "Too few test examples to judge" if few else "",
            "note_raw": f"Too few test examples to judge ({counts.get(k, 0)} boxes)" if few else "",
        })
    rows.sort(key=lambda r: (_ORDER[r["rating"]], r["ap50"]))
    return rows


def _summary(run: dict | None, metrics: dict | None) -> str:
    lead = ""
    if run:
        n = run["data"]["corrections_used"]
        lead = f"Trained with {n} reviewer correction{'s' if n != 1 else ''}."
    if metrics:
        return (f"{lead} Catches {_per100(metrics['recall'])} of 100 defects, "
                f"{_per100(1 - metrics['precision'])} false alarms per 100 alerts.").strip()
    return f"{lead} Not scored on the test split yet.".strip()


def versions(entry: dict) -> list[dict]:
    out = []
    for v in reversed(entry["versions"]):
        run = next((r for r in entry["runs"] if r.get("promoted_as") == v["file"]), None)
        bench = v.get("benchmark") or {}
        lat, thr = bench.get("latency") or {}, bench.get("threshold") or {}
        facts = []
        if lat.get("median_ms") is not None:
            facts.append(f"Checks one image in {lat['median_ms'] / 1000:.2f} s"
                         + (f" on {lat['machine']}" if lat.get("machine") else ""))
        if thr.get("conf_slider") is not None:
            facts.append(f"Recommended confidence threshold {thr['conf_slider']:.2f}")
        out.append({
            "version": v["version"], "file": v["file"], "current": v["file"] == entry["current"],
            "when": f"since {day(v['created_at'])}" if v.get("created_at") else "original model",
            "summary": _summary(run, v.get("test_metrics")), "facts": facts,
        })
    return out


def view(domain: str) -> dict:
    entry = load_registry()[domain]
    cur = _ver(entry, entry["current"])
    run = next((r for r in entry["runs"] if r.get("promoted_as") == cur["file"]), None)
    counts = box_counts(domain)

    out = {
        "domain": domain,
        "file": cur["file"],
        "version": cur["version"],
        "since": f"in use since {day(cur['created_at'])}" if cur.get("created_at") else "the original model",
        "retrained": run is not None,
        "later_not_promoted": None,
        "answers": [], "line": [], "classes": [], "versions": versions(entry),
        "intro": None, "legend": "Good: found reliably · Fair: misses some · Weak: misses many.",
        "class_footer": None, "compared_with": None, "no_scores_hint": None,
        "max_class_drop": MAX_CLASS_AP50_DROP, "same_threshold": SAME,
    }
    later = [r for r in entry["runs"] if r.get("kind") == "retrain" and not r.get("promoted")
             and (run is None or r["started_at"] > run["started_at"])]
    if later:
        out["later_not_promoted"] = (f"A newer retrain on {day(later[-1]['started_at'])} was not promoted "
                                     "(see Review & Retrain → Retrain).")

    if run is None:
        metrics = cur.get("test_metrics")
        out["intro"] = "It has not been retrained yet, so there is nothing to compare it with."
        if metrics:
            out["classes"] = class_rows(metrics, None, counts)
        else:
            out["no_scores_hint"] = "It is scored on the test split the first time a retrain or comparison run finishes."
        return out

    old = _ver(entry, run["base_model"])
    old_label = f"v{old['version']}" if old else run["base_model"]
    new_label = f"v{cur['version']}"
    base, new = run["test_metrics_base"], run["test_metrics_new"]
    out["compared_with"] = old_label
    out["intro"] = (f"Compared with {old_label}, the model it replaced. Scored on {run['data']['test_images']} test "
                    f"images that are never used for training. Small differences (under {SAME}) can happen by chance.")
    out["answers"] = [
        overall_answer(f"Is {new_label} better than {old_label} overall?", base, new, old_label),
        corrections_answer("Did the reviewer corrections help?", entry, run),
        worse_types_answer("Did any defect type get worse?", run, base, new, counts),
    ]
    out["line"] = [
        line_card("Defects caught", "Out of every 100 real defects in the test images, how many the model "
                  "finds. Missed defects reach production.", _per100(base["recall"]), _per100(new["recall"]),
                  "of every 100", True, "found", old_label, f"recall {base['recall']:.3f} → {new['recall']:.3f}"),
        line_card("False alarms", "Out of every 100 defects the model reports, how many turn out to be "
                  "nothing. False alarms cost re-inspection time.", _per100(1 - base["precision"]),
                  _per100(1 - new["precision"]), "of every 100 alerts", False, "false alarms", old_label,
                  f"precision {base['precision']:.3f} → {new['precision']:.3f}"),
    ]
    out["classes"] = class_rows(new, base, counts)
    out["class_footer"] = (f"Change is compared with {old_label}: Better or Worse means a change of "
                           f"{MAX_CLASS_AP50_DROP} or more.")
    return out
