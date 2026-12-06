"""Inspection history tab of the Audit page, written for QA engineers: pick one inspection, see what the AI
found and what people did with it, open any image for its annotated picture and boxes, and download the
record. Exports across all runs live on the Reports tab."""
import html
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import streamlit as st

from audit_data import OUTPUT_DIR
from export_audit import boxes_json, csv_text
from select_for_review import DEFAULT_ACCEPT_MIN
from ui import review_page

PAGE_SIZE = 10
GRAY = "rgba(128,132,149,.95)"

# status → (label, legend colour, expander icon, label colour)
STATUS = {
    "waiting": ("Waiting for a reviewer", "#e0a040", "schedule", "orange"),
    "corrected": ("Reviewer corrected it", "#2f5f8f", "edit", "blue"),
    "agreed": ("Reviewer agreed with AI", "#3f9a5b", "check", "green"),
    "confident": ("AI was confident", "#8fb3dd", "smart_toy", "gray"),
    "unchecked": ("Not checked by a person", "#8fb3dd", "smart_toy", "blue"),
    "none": ("No defects found", "#c8ccd4", "remove", "gray"),
    "excluded": ("Excluded", "#9a9ea8", "block", "gray"),
}
LEGEND = {"waiting": "Waiting for a reviewer", "corrected": "Reviewer corrected AI",
          "agreed": "Reviewer agreed with AI", "confident": "Defects, AI was confident",
          "unchecked": "Defects found", "none": "No defects found", "excluded": "Excluded"}
ORDER = list(STATUS)

SINGULAR = {"patches": "patch", "scratches": "scratch"}
PLURAL = {"crazing": "crazing", "rolled-in scale": "rolled-in scale", "copper": "copper", "patch": "patches",
          "scratch": "scratches"}

CSS = f"""<style>
[data-testid="stMain"] h2.ih-head {{ margin: 18px 0 6px; padding: 0; font-size: 1.9rem; font-weight: 700;
  line-height: 1.25; }}
.ih-sub {{ font-size: 15px; opacity: .78; margin-bottom: 12px; }}
.ih-notice {{ margin-bottom: 12px; }}
.ih-bar {{ display: flex; gap: 2px; height: 28px; border-radius: 6px; overflow: hidden; margin-top: 4px; }}
.ih-bar div {{ height: 100%; }}
.ih-legend {{ display: flex; flex-wrap: wrap; gap: 6px 22px; font-size: 14px; margin-top: 10px; }}
.ih-legend span {{ display: inline-flex; align-items: center; gap: 8px; }}
.ih-legend i {{ display: inline-block; width: 12px; height: 12px; border-radius: 3px; }}
.ih-notice {{ background: rgba(255,164,33,.14); color: #8a5300; border-radius: 8px; padding: 10px 12px;
  font-size: 14px; max-width: 760px; }}
.ih-fields {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }}
.ih-fields span {{ display: block; font-size: 12px; color: {GRAY}; }}
.ih-fields code, .ih-mono {{ font-family: "Source Code Pro", monospace; font-size: 13px; background: none;
  color: inherit; padding: 0; }}
.ih-tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; margin: 16px 0; }}
.ih-tiles div {{ background: rgba(128,132,149,.1); border-radius: 8px; padding: 10px 12px; }}
.ih-tiles span {{ display: block; font-size: 12px; color: {GRAY}; }}
.ih-tiles b {{ font-size: 18px; font-weight: 600; }}
.ih-small {{ font-size: 12px; color: {GRAY}; }}
.ih-classes {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 6px 28px;
  margin: 8px 0 14px; }}
.ih-classes div {{ display: grid; grid-template-columns: 130px 1fr 28px; gap: 10px; align-items: center;
  font-family: "Source Code Pro", monospace; font-size: 13px; }}
.ih-classes em {{ display: block; height: 6px; border-radius: 3px; background: rgba(128,132,149,.18); }}
.ih-classes em i {{ display: block; height: 100%; border-radius: 3px; background: #2a78d6; }}
.ih-classes b {{ font-weight: 400; text-align: right; }}
.ih-boxes {{ background: rgba(128,132,149,.08); border-radius: 8px; padding: 10px 12px; font-size: 13px; }}
.ih-boxes table {{ border-collapse: collapse; font-family: "Source Code Pro", monospace; font-size: 13px;
  margin: 6px 0; }}
.ih-boxes th {{ font-weight: 400; color: {GRAY}; text-align: left; padding: 1px 18px 1px 0; }}
.ih-boxes td {{ padding: 1px 18px 1px 0; }}
/* Inspection cards: the whole card is the (invisible) button */
[class*="st-key-ih_card_"] {{ position: relative; border: 1px solid rgba(128,132,149,.3); border-radius: 8px;
  padding: 12px 14px; gap: 0; }}
[class*="st-key-ih_card_"]:hover {{ border-color: #2f5f8f; }}
[class*="st-key-ih_card_"][class*="_on"] {{ border-color: #2f5f8f; background: rgba(47,95,143,.06); }}
[class*="st-key-ih_card_"] [data-testid="stElementContainer"]:has([data-testid="stButton"]) {{
  position: absolute; inset: 0; z-index: 2; margin: 0; }}
[class*="st-key-ih_card_"] [data-testid="stElementContainer"]:has([data-testid="stButton"]) * {{
  width: 100% !important; height: 100% !important; }}
[class*="st-key-ih_card_"] button {{ opacity: 0; cursor: pointer; }}
.ih-card b {{ font-size: 15px; font-weight: 600; }}
.ih-card span {{ display: block; font-size: 13px; color: {GRAY}; }}
.ih-card strong {{ display: block; font-size: 13px; font-weight: 600; margin-top: 4px; }}
.st-key-ih_show_all {{ align-items: center; }}
.st-key-ih_show_all button p, .st-key-ih_keep [data-testid="stDownloadButton"] button[kind="tertiary"] p {{
  color: #2f5f8f; font-size: 14px; }}
/* Image list: one bordered list, status on the right, chevron on the right */
.st-key-ih_list {{ border: 1px solid rgba(128,132,149,.3); border-radius: 10px; gap: 0; overflow: hidden; }}
.st-key-ih_list details {{ border: 0; border-radius: 0; margin-bottom: -1px;
  border-bottom: 1px solid rgba(128,132,149,.2); }}
.st-key-ih_list summary {{ padding: 12px 18px; }}
.st-key-ih_list summary:hover {{ background: rgba(128,132,149,.06); }}
.st-key-ih_list summary > span {{ flex-direction: row-reverse; justify-content: space-between; width: 100%; }}
.st-key-ih_list summary > span > div {{ flex: 1; }}
.st-key-ih_list summary [data-testid="stMarkdownContainer"] {{ width: 100%; }}
.st-key-ih_list summary p {{ display: flex; align-items: center; gap: 6px; width: 100%; }}
.st-key-ih_list summary p > span:last-child {{ margin-left: auto; padding-left: 12px; }}
.st-key-ih_list summary em {{ font-style: normal; font-weight: 600; font-size: 14px; }}
.st-key-ih_list summary .stMarkdownBadge {{ font-size: 12px !important; }}
.st-key-ih_list [data-testid="stExpanderDetails"] {{ padding: 0 18px 14px; }}
</style>"""


# ── Data ─────────────────────────────────────────────────────────────────────────────────────────────
@st.cache_data(show_spinner=False)
def _queue(run):
    path = OUTPUT_DIR / run / "review_queue.json"
    return json.loads(path.read_text()) if path.exists() else None


def _reasons(review_status):
    return review_status.split(": ", 1)[1].split(", ") if review_status.startswith("flagged") else []


def _status(img):
    s = img["review_status"]
    if s.startswith("flagged"):
        return {"corrected": "corrected", "accepted as-is": "agreed"}.get(img["review_result"], "waiting")
    if s == "excluded by user":
        return "excluded"
    if not img["detections"]:
        return "none"
    return "confident" if s == "auto-accepted" else "unchecked"


def _why(reasons):
    """The main reason an image went to review: unsure, flagged by hand, or a random spot check."""
    for r in ("low_confidence", "manual", "spot_check"):
        if r in reasons:
            return r
    return None


def _count_phrase(classes):
    parts = []
    for cls, n in Counter(classes).most_common():
        name = SINGULAR.get(cls, cls).replace("_", " ")
        parts.append(f"{n} {name if n == 1 else PLURAL.get(name, name + 's')}")
    return ", ".join(parts) or "No defects found"


def _date(run_time):
    try:
        return datetime.fromisoformat(run_time)
    except ValueError:
        return None


def _run_label(run):
    t = _date(run["run_time"])
    folder = f" · {run['input_folder']}" if run["input_folder"] != "unknown" else ""
    return (t.strftime("%-d %b %Y, %H:%M") if t else run["run"]) + f" · {run['images']} images{folder}"


def _model(run):
    return run["model"] + (" (assumed)" if run["model_inferred"] else "")


# ── Inspection picker ────────────────────────────────────────────────────────────────────────────────
def _pick(ctx, runs, images):
    key, older_key = f"ih_run_{ctx.domain}", f"ih_older_{ctx.domain}"
    latest, older = runs[:3], runs[3:]
    if st.session_state.get(key) not in {r["run"] for r in runs}:
        st.session_state[key] = runs[0]["run"]

    def choose(run_id):
        st.session_state[key] = run_id
        st.session_state[older_key] = None

    def choose_older():
        if st.session_state[older_key]:
            st.session_state[key] = st.session_state[older_key]

    st.caption("Choose an inspection")
    cols = st.columns(3)
    for col, run in zip(cols, latest):
        waiting = sum(1 for i in images[run["run"]] if _status(i) == "waiting")
        if _queue(run["run"]) is None:
            state, color = "Not screened", GRAY
        elif waiting:
            state, color = f"{waiting} waiting for review", "#8a5300"
        elif run["flagged"]:
            state, color = "All reviewed", "#158237"
        else:
            state, color = "Nothing needed review", "#158237"
        t = _date(run["run_time"])
        folder = f" · {run['input_folder']}" if run["input_folder"] != "unknown" else ""
        on = "_on" if run["run"] == st.session_state[key] else ""
        with col.container(key=f"ih_card_{run['run']}{on}"):
            st.html(f'<div class="ih-card"><b>{t.strftime("%-d %b %Y") if t else run["run"]}</b>'
                    f'<span>{t.strftime("%H:%M") if t else ""} · {run["images"]} images{html.escape(folder)}</span>'
                    f'<strong style="color:{color}">{state}</strong></div>')
            st.button("Open", key=f"ih_pick_{run['run']}", on_click=choose, args=(run["run"],), width="stretch")
    if older:
        st.selectbox("Older inspections", [r["run"] for r in older], index=None, key=older_key,
                     format_func=lambda rid: _run_label(next(r for r in older if r["run"] == rid)),
                     placeholder=f"Older inspections ({len(older)})", label_visibility="collapsed",
                     on_change=choose_older)
    return next(r for r in runs if r["run"] == st.session_state[key])


# ── Summary, bar and technical details ───────────────────────────────────────────────────────────────
def _summary(run, imgs, queue):
    folder = f" from {run['input_folder']}" if run["input_folder"] != "unknown" else ""
    found = sum(1 for i in imgs if i["detections"])
    text = f"The AI checked {len(imgs)} images{folder} and found defects in {found}."
    if queue is None:
        return text
    sent = [i for i in imgs if i["review_status"].startswith("flagged")]
    if not sent:
        return text + " It was confident about every image, so none went to a person."
    why = Counter(_why(_reasons(i["review_status"])) for i in sent)
    if why["spot_check"] or why["manual"]:
        parts = [f"{why['low_confidence']} it was unsure about"] if why["low_confidence"] else []
        if why["spot_check"]:
            parts.append(f"{why['spot_check']} random spot check{'s' if why['spot_check'] != 1 else ''}")
        if why["manual"]:
            parts.append(f"{why['manual']} flagged by hand")
        text += f" It sent {len(sent)} to a person: " + (", ".join(parts[:-1]) + " and " + parts[-1]
                                                         if len(parts) > 1 else parts[0]) + "."
    else:
        text += f" It was unsure about {len(sent)} and sent them to a person."
    waiting = sum(1 for i in sent if _status(i) == "waiting")
    return text + (f" {waiting} {'are' if waiting != 1 else 'is'} still waiting." if waiting else
                   " All of them have been reviewed.")


def _bar(counts):
    total = sum(counts.values()) or 1
    keys = [k for k in ORDER if counts.get(k)]
    bar = "".join(f'<div style="flex:{counts[k] / total};background:{STATUS[k][1]}"></div>' for k in keys)
    legend = "".join(f'<span><i style="background:{STATUS[k][1]}"></i>{LEGEND[k]} <b>{counts[k]}</b></span>'
                     for k in keys)
    return f'<div class="ih-bar">{bar}</div><div class="ih-legend">{legend}</div>'


def _rule(queue):
    t = queue["thresholds"]
    rule = (f"an image goes to review if any box has confidence between {t['review_min']:.2f} and "
            f"{t['accept_min']:.2f}")
    extra = []
    if t.get("spot_check_rate"):
        extra.append(f"a random {t['spot_check_rate']:.0%} of the rest go as spot checks")
    if queue["summary"].get("manual"):
        extra.append("some were flagged by hand")
    return "Flagging rule: " + rule + ("; " + " and ".join(extra) if extra else "") + \
        ". Open an image below for its boxes."


def _technical(run, imgs, boxes, queue):
    accept = queue["thresholds"]["accept_min"] if queue else DEFAULT_ACCEPT_MIN
    confs = [b["confidence"] for b in boxes]
    times = [i["processing_time_s"] for i in imgs if i["processing_time_s"] is not None]
    thr = f"{run['conf_threshold']:.2f}" if run["conf_threshold"] is not None else "Not recorded"
    folder = run["input_folder"] if run["input_folder"] != "unknown" else "Not recorded"
    flagged = f"{run['flagged']} ({run['flagged'] / len(imgs):.0%})" if queue else "—"
    fields = [("Run ID", run["run"]), ("Model file", _model(run)), ("Input folder", folder),
              ("Confidence threshold", thr)]
    tiles = [("Boxes", len(boxes)), ("Mean confidence", f"{sum(confs) / len(confs):.3f}" if confs else "—"),
             (f"Below {accept:.2f}", f"{sum(c < accept for c in confs)} boxes"), ("Flagged", flagged),
             ("Mean time / image", f"{sum(times) / len(times):.3f} s" if times else "—")]
    per_class = Counter(b["class"] for b in boxes).most_common()
    top = per_class[0][1] if per_class else 1
    classes = "".join(f'<div><span>{html.escape(c)}</span><em><i style="width:{n / top * 100:.0f}%"></i></em>'
                      f'<b>{n}</b></div>' for c, n in per_class)
    rule = _rule(queue) if queue else "This inspection ran before images were screened for review."
    with st.expander(":material/code: Technical details :gray[· for CV engineers]"):
        st.html('<div class="ih-fields">' + "".join(
                    f'<div><span>{k}</span><code>{html.escape(str(v))}</code></div>' for k, v in fields) + "</div>"
                + '<div class="ih-tiles">' + "".join(f"<div><span>{k}</span><b>{v}</b></div>" for k, v in tiles)
                + "</div>" + (f'<div class="ih-small">Boxes per class</div><div class="ih-classes">{classes}</div>'
                              if classes else "")
                + f'<div class="ih-small">{html.escape(rule)}</div>')


# ── Image list ───────────────────────────────────────────────────────────────────────────────────────
def _annotated(run, filename):
    path = OUTPUT_DIR / run / f"{Path(filename).stem}_detected.jpg"
    return path if path.exists() else None


def _reason_line(img, status, accept, boxes):
    reasons = _reasons(img["review_status"])
    why = _why(reasons)
    if why == "low_confidence":
        low = min(b["confidence"] for b in boxes)
        return f"Sent for review: low confidence (lowest {low:.4f} < {accept:.2f})"
    if why == "manual":
        return "Sent for review: flagged by hand"
    if why == "spot_check":
        return "Sent for review: random spot check (the AI was confident)"
    if status == "confident":
        return f"Not sent for review: every box was at least {accept:.2f}"
    if status == "excluded":
        return "Excluded from review by the user"
    if status == "none":
        return "No defects found"
    return "Not screened for review"


def _image_body(run, img, status, boxes, accept):
    st.caption(img["image"])
    pic, info = st.columns([1, 1.6], gap="medium")
    path = _annotated(run["run"], img["image"])
    if path:
        pic.image(str(path), width=240)
    else:
        pic.caption("The annotated image was not saved for this run.")
    w, h = (boxes[0]["image_width"], boxes[0]["image_height"]) if boxes else (None, None)
    size = f" ({w}×{h})" if w and h else ""
    rows = "".join(
        f'<tr><td>{b["box"]}</td><td>{html.escape(b["class"])}</td>'
        f'<td style="color:{"#b26a00" if b["confidence"] < accept else "inherit"}">{b["confidence"]:.4f}</td>'
        f'<td>{b["x1"]:.0f}, {b["y1"]:.0f}, {b["x2"]:.0f}, {b["y2"]:.0f}</td></tr>' for b in boxes)
    table = (f'<table><tr><th>box</th><th>class</th><th>conf</th><th>xyxy px{size}</th></tr>{rows}</table>'
             if boxes else "")
    took = (f'<div class="ih-small">Processed in {img["processing_time_s"]:.3f} s</div>'
            if img["processing_time_s"] is not None else "")
    with info:
        st.html(f'<div class="ih-boxes">{html.escape(_reason_line(img, status, accept, boxes))}{table}{took}</div>')


def _images(run, imgs, boxes_by_image, accept):
    st.markdown(f"## All images ({len(imgs)})")
    rows = sorted(imgs, key=lambda i: (ORDER.index(_status(i)), i["image"]))
    all_key = f"ih_all_{run['run']}"
    shown = rows if st.session_state.get(all_key) else rows[:PAGE_SIZE]
    box = st.container(key="ih_list")
    for img in shown:
        status = _status(img)
        label, _, icon, color = STATUS[status]
        boxes = boxes_by_image.get(img["image"], [])
        spot = " :gray-badge[Spot check]" if _why(_reasons(img["review_status"])) == "spot_check" else ""
        title = f":{color}[:material/{icon}:] {_count_phrase(b['class'] for b in boxes)}{spot} :{color}[*{label}*]"
        exp = box.expander(title, key=f"ih_img_{run['run']}_{img['image']}", on_change="rerun")
        if exp.open:
            with exp:
                _image_body(run, img, status, boxes, accept)
    if len(rows) > PAGE_SIZE and not st.session_state.get(all_key):
        with st.container(key="ih_show_all"):
            if st.button(f"Show all {len(rows)}", type="tertiary", key=f"ih_more_{run['run']}"):
                st.session_state[all_key] = True
                st.rerun()


# ── Page ─────────────────────────────────────────────────────────────────────────────────────────────
def render(ctx, runs, detections, images, review_page_obj=None):
    st.html(CSS)
    runs = sorted((r for r in runs if r["domain"] == ctx.domain), key=lambda r: r["run"], reverse=True)
    if not runs:
        st.info(f"No inspections of {ctx.label} yet. Run one on the **Inspect** page.")
        return
    by_run = {}
    for i in images:
        by_run.setdefault(i["run"], []).append(i)
    run = _pick(ctx, runs, by_run)
    imgs = by_run[run["run"]]
    boxes = [d for d in detections if d["run"] == run["run"]]
    boxes_by_image = {}
    for b in boxes:
        boxes_by_image.setdefault(b["image"], []).append(b)
    queue = _queue(run["run"])
    accept = queue["thresholds"]["accept_min"] if queue else DEFAULT_ACCEPT_MIN

    t = _date(run["run_time"])
    st.html(f'<h2 class="ih-head">Inspection on {t.strftime("%-d %b %Y, %H:%M") if t else run["run"]}</h2>'
            f'<div class="ih-sub">{html.escape(_summary(run, imgs, queue))}</div>'
            + ('<div class="ih-notice">This is an early inspection. The system did not yet decide which images '
               'needed a person to check, so nothing here was sent for review.</div>' if queue is None else "")
            + _bar(Counter(_status(i) for i in imgs)))
    if any(_status(i) == "waiting" for i in imgs):
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            st.caption("Reviews done in Label Studio count once they're collected on Review & Retrain.",
                       width="content")
            if review_page_obj is not None and st.button("Go to Review progress", type="tertiary",
                                                         icon=":material/arrow_forward:", key="ih_to_progress"):
                review_page.goto("Review progress")
                st.switch_page(review_page_obj)
    _technical(run, imgs, boxes, queue)
    _images(run, imgs, boxes_by_image, accept)

    st.divider()
    st.markdown("**Keep a record**")
    st.caption("Downloads every defect found in this inspection, one row per defect.")
    with st.container(horizontal=True, gap="small", vertical_alignment="center", key="ih_keep"):
        st.download_button("Download as spreadsheet (CSV)", csv_text(boxes), f"inspection_{run['run']}.csv",
                           "text/csv", type="primary", icon=":material/download:", key="ih_csv")
        st.download_button("Box positions for developers (JSON)", boxes_json(boxes),
                           f"inspection_{run['run']}_boxes.json", "application/json", type="tertiary",
                           key="ih_json")
