"""AI quality tab of the Audit page, written for QA engineers: which model is in use, three plain answers
about the latest retrain (compared with the version it replaced), what changed on the line, how well each
defect type is found, and every version. Exact scores appear only with "Show raw scores" on."""
import html
from datetime import datetime

import streamlit as st

from retrain import MAX_CLASS_AP50_DROP, MIN_CLASS_BOXES, load_registry, test_box_counts

SAME = 0.01  # overall-score differences smaller than this can happen by chance on the test split
RED = "#b3261e"

CSS = """<style>
.aq-classes { border: 1px solid rgba(128,132,149,.3); border-radius: 10px; }
.aq-row { display: grid; grid-template-columns: minmax(120px,170px) 74px minmax(80px,1fr) 130px; gap: 16px;
  align-items: center; padding: 10px 18px; }
.aq-row + .aq-row { border-top: 1px solid rgba(128,132,149,.2); }
.aq-name { display: flex; flex-direction: column; line-height: 1.25; }
.aq-name b { font-weight: 600; }
.aq-note, .aq-raw { font-size: 12px; font-weight: 400; color: rgba(128,132,149,.95); }
.aq-pill { font-size: 12px; font-weight: 600; padding: 2px 0; border-radius: 10px; text-align: center; }
.aq-track { height: 8px; border-radius: 4px; background: rgba(128,132,149,.18); overflow: hidden; }
.aq-track div { height: 100%; border-radius: 4px; }
.aq-change { display: flex; flex-direction: column; align-items: flex-end; line-height: 1.25;
  font-size: 14px; font-weight: 600; font-variant-numeric: tabular-nums; }
@media (max-width: 640px) { .aq-row { grid-template-columns: 1fr 74px; } .aq-track { display: none; } }
.aq-meta { font-size: 14px; color: rgba(128,132,149,.95); }
.aq-meta code { font-family: "Source Code Pro", monospace; font-size: 13px; background: none; color: inherit; padding: 0; }
.aq-sub { font-size: 15px; opacity: .78; }
.aq-grid { display: grid; gap: 12px; }
.aq-grid.three { grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); }
.aq-grid.two { grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
.aq-card { border: 1px solid rgba(128,132,149,.3); border-radius: 10px; padding: 16px 18px;
  display: flex; flex-direction: column; gap: 6px; }
.aq-q { font-size: 14px; opacity: .75; }
.aq-ans { display: flex; gap: 8px; align-items: center; font-size: 22px; font-weight: 700; line-height: 1.2; }
.aq-icon { display: inline-flex; flex: 0 0 auto; width: 22px; height: 22px; border-radius: 50%; color: #fff;
  align-items: center; justify-content: center; font-family: "Material Symbols Rounded"; font-size: 16px;
  font-weight: 700; }
.aq-why { font-size: 14px; opacity: .7; }
.aq-cardraw { font-family: "Source Code Pro", monospace; font-size: 12px; color: rgba(128,132,149,.95); }
.aq-label { position: relative; align-self: flex-start; font-size: 14px; opacity: .75; cursor: help;
  border-bottom: 1px dotted rgba(128,132,149,.8); }
.aq-tip { display: none; position: absolute; top: calc(100% + 6px); left: 0; z-index: 50; width: 260px;
  background: #262730; color: #fff; font-size: 13px; line-height: 1.45; padding: 10px 12px; border-radius: 8px;
  box-shadow: 0 6px 20px rgba(0,0,0,.18); }
.aq-label:hover { opacity: 1; }
.aq-label:hover .aq-tip { display: block; }
.aq-nums { display: flex; align-items: baseline; gap: 10px; font-variant-numeric: tabular-nums; }
.aq-before { font-size: 20px; color: rgba(128,132,149,.95); }
.aq-arrow { font-family: "Material Symbols Rounded"; font-size: 20px; color: rgba(128,132,149,.8); }
.aq-after { font-size: 34px; font-weight: 700; line-height: 1; }
.aq-unit { font-size: 15px; opacity: .65; }
.aq-verdict { font-size: 14px; font-weight: 600; }
.aq-gap { height: 12px; }
/* "All versions": the expanders read as one bordered list, chevron on the right, summary as line two */
.st-key-aq_versions { border: 1px solid rgba(128,132,149,.3); border-radius: 10px; gap: 0; overflow: hidden; }
.st-key-aq_versions details { border: 0; border-radius: 0; margin-bottom: -1px;
  border-bottom: 1px solid rgba(128,132,149,.2); }
.st-key-aq_versions summary { padding: 14px 18px; }
.st-key-aq_versions summary:hover { background: rgba(128,132,149,.06); }
.st-key-aq_versions summary > span { flex-direction: row-reverse; justify-content: space-between; width: 100%; }
.st-key-aq_versions summary em { display: block; font-style: normal; font-size: 15px; opacity: .85; margin-top: 3px; }
.st-key-aq_versions summary p strong { font-size: 17px; margin-right: 6px; }
.st-key-aq_versions summary .stMarkdownBadge { background-color: #2f5f8f !important; color: #fff !important;
  font-size: 11px !important; font-weight: 600; padding: 1px 7px; border-radius: 10px; margin-right: 6px; }
.st-key-aq_versions summary .stMarkdownColoredText { font-size: 13px; }
.st-key-aq_versions [data-testid="stExpanderDetails"] { padding: 0 18px 14px; font-size: 14px; }
.st-key-aq_versions [data-testid="stExpanderDetails"] p { font-size: 14px; opacity: .8; }
</style>"""

# Filled status icons, as on the Retrain tab: colour → (glyph, background); gray is a plain dash
_ICONS = {"green": ("check", "#158237"), "red": ("close", RED), "orange": ("question_mark", "#b26a00"),
          "gray": None}

# AP50 rating → (label, pill background, pill text, bar colour)
_RATINGS = [(0.85, ("Good", "rgba(33,195,84,.12)", "#127a32", "#3f9a5b")),
            (0.60, ("Fair", "rgba(255,164,33,.15)", "#8a5300", "#d99a3a")),
            (0.00, ("Weak", "rgba(214,39,40,.1)", RED, "#c9574f"))]
_ORDER = {"Weak": 0, "Fair": 1, "Good": 2}


@st.cache_data(show_spinner=False)
def _box_counts(domain):
    return test_box_counts(domain)


def _pretty(cls):
    return cls.replace("_", " ").capitalize()


def _and_join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _date(iso):
    return datetime.fromisoformat(iso).strftime("%-d %b %Y")


def _signed(x, digits=3):
    return f"{'+' if x >= 0 else '−'}{abs(x):.{digits}f}"


def _ver(entry, file):
    return next((v for v in entry["versions"] if v["file"] == file), None)


def _rating(ap):
    return next(r for floor, r in _RATINGS if ap >= floor)


# ── The three answers ───────────────────────────────────────────────────────────────────────────────
def _overall(base, new, old_label, new_label):
    d = new["mAP50_95"] - base["mAP50_95"]
    raw = f"mAP50-95 {base['mAP50_95']:.3f} → {new['mAP50_95']:.3f} ({_signed(d)})"
    if d > SAME:
        return "green", "check_circle", "Yes", f"Its overall score is clearly higher than {old_label}'s.", raw
    if d < -SAME:
        return "red", "cancel", "Worse", f"Its overall score is clearly lower than {old_label}'s.", raw
    side = "higher" if d > 0 else "lower" if d < 0 else "the same"
    return ("gray", "remove", "About the same",
            f"Its overall score is only slightly {side}, small enough to be chance." if d else
            "Its overall score is the same.", raw)


def _control_for(entry, run):
    """The comparison run recorded for this retrain, counted only if it trained the same way."""
    ctrl = next((r for r in entry["runs"] if r["run"] == run.get("compared_control_run")), None)
    if ctrl and ctrl["base_model"] == run["base_model"] and \
            ctrl["hyperparameters"]["epochs"] == run["hyperparameters"]["epochs"]:
        return ctrl
    return None


def _corrections(entry, run):
    ctrl = _control_for(entry, run)
    if not ctrl:
        return ("gray", "remove", "Not tested",
                "There is no comparison run with the same starting model and epochs, so the effect of the "
                "corrections can't be separated from extra training. Start one on Review & Retrain → Retrain.",
                "no matching comparison run")
    c, n = ctrl["test_metrics_new"]["mAP50_95"], run["test_metrics_new"]["mAP50_95"]
    d = n - c
    raw = f"vs comparison run {c:.3f} → {n:.3f} ({_signed(d)})"
    if d > SAME:
        return ("green", "check_circle", "Yes",
                "It scored clearly higher than training the same way without corrections.", raw)
    if d < -SAME:
        return ("red", "cancel", "No",
                "Training the same way without corrections scored clearly higher.", raw)
    return ("orange", "help", "Not shown yet",
            f"Training the same way without corrections scored a little {'higher' if d < 0 else 'lower'}. "
            "More corrections are needed to see their effect.", raw)


def _class_drops(base, new, counts):
    judged = [k for k in new["per_class_AP50"] if counts.get(k, 0) >= MIN_CLASS_BOXES]
    drops = {k: new["per_class_AP50"][k] - base["per_class_AP50"][k] for k in judged}
    return judged, drops


def _worse_types(run, base, new, counts):
    judged, drops = _class_drops(base, new, counts)
    check = next((c for c in run.get("promotion_checks", []) if "class AP50" in c["check"]), None)
    worst = min(drops, key=drops.get) if drops else None
    raw = (f"max judged AP50 drop {_signed(drops[worst])} ({_pretty(worst).lower()}), "
           f"limit −{MAX_CLASS_AP50_DROP:.2f}" if worst else "no defect type has enough test examples")
    if check and not check["passed"]:
        bad = [_pretty(k) for k in judged if drops[k] < -MAX_CLASS_AP50_DROP] or ["At least one type"]
        return "red", "cancel", "Yes", f"{_and_join(bad)} got noticeably worse.", raw
    return ("green", "check_circle", "No",
            f"None of the {len(judged)} types with enough test examples dropped noticeably.", raw)


def _icon(color):
    if _ICONS[color] is None:
        return '<span class="aq-arrow" style="font-size:24px">remove</span>'
    glyph, bg = _ICONS[color]
    return f'<span class="aq-icon" style="background:{bg}">{glyph}</span>'


def _answer_card(question, answer, raw_on):
    color, _icon_name, text, why, raw = answer
    raw_html = f'<span class="aq-cardraw">{html.escape(raw)}</span>' if raw_on else ""
    return (f'<div class="aq-card"><span class="aq-q">{html.escape(question)}</span>'
            f'<div class="aq-ans">{_icon(color)}<span>{html.escape(text)}</span></div>'
            f'<span class="aq-why">{html.escape(why)}</span>{raw_html}</div>')


# ── What changed on the line ────────────────────────────────────────────────────────────────────────
def _line_card(label, help_, before, after, unit, more_is_better, noun, old_label, raw, raw_on):
    d = after - before
    good = (d > 0) == more_is_better
    if d:
        verdict = f"{abs(d)} {'more' if d > 0 else 'fewer'} {noun} · {'better' if good else 'worse'}"
        color = "#158237" if good else RED
    else:
        verdict, color = f"Same as {old_label}", "rgba(128,132,149,.95)"
    raw_html = f'<span class="aq-cardraw">{html.escape(raw)}</span>' if raw_on else ""
    return (f'<div class="aq-card" style="gap:8px"><span class="aq-label">{label}'
            f'<span class="aq-tip">{html.escape(help_)}</span></span>'
            f'<div class="aq-nums"><span class="aq-before">{before}</span><span class="aq-arrow">arrow_forward</span>'
            f'<span class="aq-after">{after}</span><span class="aq-unit">{unit}</span></div>'
            f'<span class="aq-verdict" style="color:{color}">{verdict}</span>{raw_html}</div>')


def _per100(x):
    return round(x * 100)


# ── Each defect type ────────────────────────────────────────────────────────────────────────────────
def _class_rows(new, base, counts, raw_on):
    rows = []
    for k, ap in new["per_class_AP50"].items():
        label, bg, fg, bar = _rating(ap)
        few = counts.get(k, 0) < MIN_CLASS_BOXES
        d = None if base is None else ap - base["per_class_AP50"][k]
        if d is None:
            change, color = "", "inherit"
        elif few:
            change, color = "Not judged", "rgba(128,132,149,.95)"
        elif d >= MAX_CLASS_AP50_DROP:
            change, color = "Better", "#158237"
        elif d <= -MAX_CLASS_AP50_DROP:
            change, color = "Worse", RED
        else:
            change, color = "About the same", "rgba(128,132,149,.95)"
        raw = f"AP50 {ap:.3f}" + ("" if d is None else f" ({_signed(d)})")
        note = ("Too few test examples to judge" + (f" ({counts.get(k, 0)} boxes)" if raw_on else "")) if few else ""
        rows.append((_ORDER[label], ap, f"""
<div class="aq-row">
  <div class="aq-name"><b>{html.escape(_pretty(k))}</b><span class="aq-note">{note}</span></div>
  <span class="aq-pill" style="background:{bg};color:{fg}">{label}</span>
  <div class="aq-track"><div style="width:{ap * 100:.1f}%;background:{bar}"></div></div>
  <div class="aq-change"><span style="color:{color}">{change}</span>
    {f'<span class="aq-raw">{raw}</span>' if raw_on else ''}</div>
</div>"""))
    rows.sort(key=lambda r: r[:2])
    st.html('<div class="aq-classes">' + "".join(r[2] for r in rows) + "</div>")


# ── Page ────────────────────────────────────────────────────────────────────────────────────────────
def _summary(v, run, metrics):
    if run:
        n = run["data"]["corrections_used"]
        lead = f"Trained with {n} reviewer correction{'s' if n != 1 else ''}."
    else:
        lead = ""
    if metrics:
        return (f"{lead} Catches {_per100(metrics['recall'])} of 100 defects, "
                f"{_per100(1 - metrics['precision'])} false alarms per 100 alerts.").strip()
    return f"{lead} Not scored on the test split yet.".strip()


def _versions(entry):
    st.markdown("## All versions")
    box = st.container(key="aq_versions")
    for v in reversed(entry["versions"]):
        run = next((r for r in entry["runs"] if r.get("promoted_as") == v["file"]), None)
        bench = v.get("benchmark") or {}
        lat, thr = bench.get("latency") or {}, bench.get("threshold") or {}
        current = v["file"] == entry["current"]
        when = f"since {_date(v['created_at'])}" if v.get("created_at") else "original model"
        label = (f"**v{v['version']}**" + (" :blue-badge[In use]" if current else "")
                 + f" :gray[{when}] *{_summary(v, run, v.get('test_metrics'))}*")
        with box.expander(label):
            facts = []
            if lat.get("median_ms") is not None:
                facts.append(f"Checks one image in **{lat['median_ms'] / 1000:.2f} s**"
                             + (f" on {lat['machine']}" if lat.get("machine") else ""))
            if thr.get("conf_slider") is not None:
                facts.append(f"Recommended confidence threshold **{thr['conf_slider']:.2f}**")
            facts.append(f"`{v['file']}`")
            st.markdown(" · ".join(facts))


def render(ctx):
    st.html(CSS)
    entry = load_registry()[ctx.domain]
    cur = _ver(entry, entry["current"])
    run = next((r for r in entry["runs"] if r.get("promoted_as") == cur["file"]), None)
    counts = _box_counts(ctx.domain)

    since = f"in use since {_date(cur['created_at'])}" if cur.get("created_at") else "the original model"
    head, toggle = st.columns([1, 0.3], vertical_alignment="bottom")
    with head:
        st.html(f'<div class="aq-meta"><code>{html.escape(cur["file"])}</code> · {since}</div>'
                f'<h2 style="margin:0;padding:0;font-size:1.9rem;font-weight:700;line-height:1.25">'
                f'Model v{cur["version"]} in use</h2>')
    raw_on = toggle.toggle("Show raw scores", value=False, key="aq_raw",
                           help="Show the exact test scores behind each answer, for copying into reports.")

    later = [r for r in entry["runs"] if r.get("kind") == "retrain" and not r.get("promoted")
             and (run is None or r["started_at"] > run["started_at"])]
    if later:
        st.caption(f":material/info: A newer retrain on {_date(later[-1]['started_at'])} was not promoted "
                   "(see Review & Retrain → Retrain).")

    if run is None:
        metrics = cur.get("test_metrics")
        st.html('<div class="aq-sub">It has not been retrained yet, so there is nothing to compare it with.</div>')
        if metrics:
            st.markdown("## Each defect type")
            _class_rows(metrics, None, counts, raw_on)
            st.caption("Good: found reliably · Fair: misses some · Weak: misses many.")
        else:
            st.caption("It is scored on the test split the first time a retrain or comparison run finishes.")
        _versions(entry)
        return

    old = _ver(entry, run["base_model"])
    old_label = f"v{old['version']}" if old else run["base_model"]
    new_label = f"v{cur['version']}"
    base, new = run["test_metrics_base"], run["test_metrics_new"]
    cards = [
        _answer_card(f"Is {new_label} better than {old_label} overall?",
                     _overall(base, new, old_label, new_label), raw_on),
        _answer_card("Did the reviewer corrections help?", _corrections(entry, run), raw_on),
        _answer_card("Did any defect type get worse?", _worse_types(run, base, new, counts), raw_on),
    ]
    st.html(f'<div class="aq-sub">Compared with {old_label}, the model it replaced. Scored on '
            f'{run["data"]["test_images"]} test images that are never used for training. Small differences '
            f'(under {SAME}) can happen by chance.</div><div class="aq-gap"></div>'
            f'<div class="aq-grid three">{"".join(cards)}</div>')

    st.markdown("## What changed on the line")
    line = [_line_card("Defects caught", "Out of every 100 real defects in the test images, how many the model "
               "finds. Missed defects reach production.", _per100(base["recall"]), _per100(new["recall"]),
               "of every 100", True, "found", old_label,
               f"recall {base['recall']:.3f} → {new['recall']:.3f}", raw_on),
            _line_card("False alarms", "Out of every 100 defects the model reports, how many turn out to be "
               "nothing. False alarms cost re-inspection time.", _per100(1 - base["precision"]),
               _per100(1 - new["precision"]), "of every 100 alerts", False, "false alarms", old_label,
               f"precision {base['precision']:.3f} → {new['precision']:.3f}", raw_on)]
    st.html(f'<div class="aq-grid two">{"".join(line)}</div>')

    st.markdown("## Each defect type")
    _class_rows(new, base, counts, raw_on)
    st.caption(f"Good: found reliably · Fair: misses some · Weak: misses many. Change is compared with "
               f"{old_label}: Better or Worse means a change of {MAX_CLASS_AP50_DROP} or more.")
    _versions(entry)
