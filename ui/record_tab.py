"""Human review record tab of the Audit page, written for QA engineers: pick one review batch (one
corrections export), see how often reviewers agreed with the AI, who reviewed, and what changed on each
image, with the AI's boxes beside the reviewer's. Boxes are compared by overlap (audit_data.match_boxes)."""
import html
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

import streamlit as st
from PIL import Image, ImageDraw

from audit_data import MATCH_IOU, OUTPUT_DIR, _queue_items, match_boxes, review_boxes
from dataset_config import CORRECTIONS_DIR
from export_audit import csv_text

CHIPS = 30
GRAY = "rgba(128,132,149,.95)"

# verdict → (title, explanation, icon, icon colour, bar colour)
GROUPS = {
    "agreed": ("Agreed with the AI", "Every box the AI drew was correct", "check_circle", "green", "#158237"),
    "missed": ("AI missed defects", "Reviewer drew new boxes the AI did not find", "add_box", "orange", "#b26a00"),
    "non_defect": ("AI marked non-defects", "Reviewer deleted boxes that were not real defects",
                   "disabled_by_default", "red", "#b3261e"),
    "redrawn": ("Boxes redrawn", "Reviewer changed a box's class, or deleted boxes and drew others",
                "edit", "blue", "#2f5f8f"),
}
REASONS = {"low_confidence": ("When the AI was unsure", "Images the AI flagged because it was not confident."),
           "spot_check": ("Random spot checks", "Images picked at random to check the AI when it was confident."),
           "manual": ("Flagged by hand", "Images someone sent for review themselves.")}

CSS = f"""<style>
[data-testid="stMain"] h2.rr-head {{ margin: 18px 0 6px; padding: 0; font-size: 1.9rem; font-weight: 700;
  line-height: 1.25; }}
.rr-sub {{ font-size: 15px; opacity: .78; margin-bottom: 12px; }}
.rr-notice {{ background: rgba(255,164,33,.14); color: #8a5300; border-radius: 8px; padding: 10px 12px;
  font-size: 14px; max-width: 760px; margin-bottom: 4px; }}
.rr-bar {{ display: flex; gap: 2px; height: 28px; border-radius: 6px; overflow: hidden; }}
.rr-legend {{ display: flex; flex-wrap: wrap; gap: 6px 22px; font-size: 14px; margin: 10px 0 14px; }}
.rr-legend span {{ display: inline-flex; align-items: center; gap: 8px; }}
.rr-legend i {{ display: inline-block; width: 12px; height: 12px; border-radius: 3px; }}
.rr-grid {{ display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }}
.rr-tile {{ background: rgba(128,132,149,.1); border-radius: 10px; padding: 14px 16px; }}
.rr-tile span {{ display: block; font-size: 14px; opacity: .75; }}
.rr-tile b {{ display: block; font-size: 20px; font-weight: 700; margin: 4px 0 6px; }}
.rr-tile em {{ font-style: normal; font-size: 13px; color: {GRAY}; }}
.rr-person {{ display: flex; gap: 12px; align-items: center; border: 1px solid rgba(128,132,149,.3);
  border-radius: 10px; padding: 14px 16px; }}
.rr-avatar {{ flex: 0 0 auto; width: 36px; height: 36px; border-radius: 50%; background: rgba(47,95,143,.12);
  color: #2f5f8f; display: inline-flex; align-items: center; justify-content: center; font-weight: 700; }}
.rr-person b {{ display: block; font-weight: 600; }}
.rr-person span {{ font-size: 13px; color: {GRAY}; }}
.rr-detail {{ background: rgba(128,132,149,.08); border-radius: 8px; padding: 14px 16px; }}
.rr-detail-head {{ display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }}
.rr-detail-head b {{ font-weight: 600; }}
.rr-detail-head span, .rr-file {{ font-size: 13px; color: {GRAY}; }}
.rr-fields {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px 16px;
  margin-top: 12px; }}
.rr-fields span {{ display: block; font-size: 12px; color: {GRAY}; }}
.rr-fields code {{ font-family: "Source Code Pro", monospace; font-size: 13px; background: none; color: inherit;
  padding: 0; word-break: break-all; }}
.rr-pic {{ font-size: 13px; color: {GRAY}; margin-bottom: 4px; }}
/* Batch cards: the whole card is the (invisible) button, as on Inspection history */
[class*="st-key-rr_card_"] {{ position: relative; border: 1px solid rgba(128,132,149,.3); border-radius: 8px;
  padding: 12px 14px; gap: 0; }}
[class*="st-key-rr_card_"]:hover {{ border-color: #2f5f8f; }}
[class*="st-key-rr_card_"][class*="_on"] {{ border-color: #2f5f8f; background: rgba(47,95,143,.06); }}
[class*="st-key-rr_card_"] [data-testid="stElementContainer"]:has([data-testid="stButton"]) {{
  position: absolute; inset: 0; z-index: 2; margin: 0; }}
[class*="st-key-rr_card_"] [data-testid="stElementContainer"]:has([data-testid="stButton"]) * {{
  width: 100% !important; height: 100% !important; }}
[class*="st-key-rr_card_"] button {{ opacity: 0; cursor: pointer; }}
.rr-card b {{ font-size: 15px; font-weight: 600; }}
.rr-card span {{ display: block; font-size: 13px; color: {GRAY}; }}
.rr-card strong {{ display: block; font-size: 13px; font-weight: 600; margin-top: 4px; color: #158237; }}
/* "Each image": one bordered list; each group's label has its title, explanation, bar and count */
.st-key-rr_groups {{ border: 1px solid rgba(128,132,149,.3); border-radius: 10px; gap: 0; overflow: hidden; }}
.st-key-rr_groups details {{ border: 0; border-radius: 0; margin-bottom: -1px;
  border-bottom: 1px solid rgba(128,132,149,.2); }}
.st-key-rr_groups summary {{ padding: 14px 18px; }}
.st-key-rr_groups summary:hover {{ background: rgba(128,132,149,.06); }}
.st-key-rr_groups summary > span {{ display: flex; align-items: center; gap: 14px; width: 100%; }}
.st-key-rr_groups summary > span > div {{ order: 0; flex: 1; }}
.st-key-rr_groups summary > span > span {{ order: 3; }}
.st-key-rr_groups summary > span::before {{ order: 1; content: ""; width: 126px; height: 6px; border-radius: 3px; }}
.st-key-rr_groups summary > span::after {{ order: 2; min-width: 28px; text-align: right; font-weight: 600; }}
.st-key-rr_groups summary p strong {{ font-weight: 600; }}
.st-key-rr_groups summary em {{ display: block; font-style: normal; font-size: 13px; color: {GRAY}; margin-top: 2px; }}
.st-key-rr_groups [data-testid="stExpanderDetails"] {{ padding: 0 18px 14px 18px; }}
.st-key-rr_more button p {{ color: #2f5f8f; font-size: 14px; }}
@media (max-width: 640px) {{ .st-key-rr_groups summary > span::before {{ display: none; }} }}
</style>"""


# ── Helpers ──────────────────────────────────────────────────────────────────────────────────────────
def _short(filename):
    """Roboflow file names carry a hash: crazing_116_jpg.rf.<hash>.jpg → crazing_116.jpg."""
    return re.sub(r"_(jpg|jpeg|png)\.rf\.[0-9a-f]+", "", filename)


def _name(reviewer):
    return str(reviewer).split("@")[0] if reviewer else "unknown"


def _export_time(export):
    try:
        return datetime.strptime(export, "%Y-%m-%d_%H%M%S")
    except ValueError:
        return None


def _local(iso):
    """'2026-11-18T15:22:57Z' → '18 Nov 2026, 23:22 (GMT+8)' in this computer's time zone."""
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    t = t.astimezone()
    off = t.utcoffset().total_seconds() / 3600
    zone = f"GMT{'+' if off >= 0 else '−'}{abs(off):g}"
    return t.strftime("%-d %b %Y, %H:%M") + f" ({zone})"


def _why(reasons):
    reasons = str(reasons or "")
    for r in ("low_confidence", "manual", "spot_check"):
        if r in reasons:
            return r
    return None


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _simulated(rows):
    return [r for r in rows if not str(r["review_mode"]).startswith("Label Studio")]


# ── Batch picker ─────────────────────────────────────────────────────────────────────────────────────
def _pick(ctx, batches):
    key, older_key = f"rr_batch_{ctx.domain}", f"rr_older_{ctx.domain}"
    ids = list(batches)
    latest, older = ids[:3], ids[3:]
    if st.session_state.get(key) not in batches:
        st.session_state[key] = ids[0]

    def choose(export):
        st.session_state[key] = export
        st.session_state[older_key] = None

    def choose_older():
        if st.session_state[older_key]:
            st.session_state[key] = st.session_state[older_key]

    def label(export):
        t = _export_time(export)
        rows = batches[export]
        names = ", ".join(sorted({_name(r["reviewer"]) for r in rows}))
        return (t.strftime("%-d %b %Y, %H:%M") if t else export) + f" · {len(rows)} images · {names}"

    st.caption("Choose a review batch")
    cols = st.columns(3)
    for col, export in zip(cols, latest):
        rows = batches[export]
        t = _export_time(export)
        names = ", ".join(sorted({_name(r["reviewer"]) for r in rows}))
        on = "_on" if export == st.session_state[key] else ""
        with col.container(key=f"rr_card_{export}{on}"):
            st.html(f'<div class="rr-card"><b>{t.strftime("%-d %b %Y") if t else html.escape(export)}</b>'
                    f'<span>{t.strftime("%H:%M") + " · " if t else ""}{len(rows)} images</span>'
                    f'<strong>Reviewed by {html.escape(names)}</strong></div>')
            st.button("Open", key=f"rr_pick_{export}", on_click=choose, args=(export,), width="stretch")
    if older:
        st.selectbox("Older batches", older, index=None, key=older_key, format_func=label,
                     placeholder=f"Older batches ({len(older)})", label_visibility="collapsed",
                     on_change=choose_older)
    return st.session_state[key]


# ── Sections ─────────────────────────────────────────────────────────────────────────────────────────
def _summary(rows):
    people = sorted({_name(r["reviewer"]) for r in rows})
    who = people[0] if len(people) == 1 else f"{len(people)} people"
    agreed = sum(r["verdict"] == "agreed" for r in rows)
    return (f"{who} checked {len(rows)} images the AI sent for review. They agreed with the AI on {agreed} "
            f"and corrected {len(rows) - agreed}.")


def _agreement(rows):
    agreed = sum(r["verdict"] == "agreed" for r in rows)
    corrected = len(rows) - agreed
    bar = "".join(f'<div style="flex:{n};background:{c}"></div>'
                  for n, c in ((agreed, "#3f9a5b"), (corrected, "#2f5f8f")) if n)
    legend = "".join(f'<span><i style="background:{c}"></i>{t} <b>{n}</b></span>'
                     for t, n, c in (("Agreed", agreed, "#3f9a5b"), ("Corrected", corrected, "#2f5f8f")))
    by_reason = defaultdict(list)
    for r in rows:
        by_reason[_why(r["review_reasons"])].append(r)
    tiles = "".join(
        f'<div class="rr-tile"><span>{REASONS[k][0]}</span>'
        f'<b>{sum(r["verdict"] != "agreed" for r in by_reason[k])} of {len(by_reason[k])} corrected</b>'
        f'<em>{REASONS[k][1]}</em></div>' for k in REASONS if by_reason.get(k))
    st.markdown("## How often reviewers agreed with the AI")
    st.html(f'<div class="rr-bar">{bar}</div><div class="rr-legend">{legend}</div>'
            + (f'<div class="rr-grid">{tiles}</div>' if tiles else ""))


def _people(rows, simulated):
    st.markdown("## Who reviewed")
    by = defaultdict(list)
    for r in rows:
        by[r["reviewer"]].append(r)
    cards = []
    for reviewer, mine in sorted(by.items(), key=lambda kv: -len(kv[1])):
        name = _name(reviewer)
        agreed = sum(r["verdict"] == "agreed" for r in mine)
        sim = " · simulated" if any(r in simulated for r in mine) else ""
        cards.append(f'<div class="rr-person"><span class="rr-avatar">{html.escape(name[:1].upper())}</span>'
                     f'<div><b>{html.escape(name)}</b><span>{len(mine)} images · corrected {len(mine) - agreed}, '
                     f'agreed {agreed}{sim}</span></div></div>')
    st.html(f'<div class="rr-grid">{"".join(cards)}</div>')


@st.cache_data(show_spinner=False, max_entries=64)
def _pictures(export, domain, filename, run):
    """The AI's boxes and the reviewer's boxes drawn on the image: kept boxes blue, deleted red, drawn new
    green, class changes purple."""
    export_dir = CORRECTIONS_DIR / export / domain
    row = {"filename": filename}
    boxes = review_boxes(export_dir, row, _queue_items(run))
    src = export_dir / "images" / filename
    if not boxes or not src.exists():
        return None
    predicted, final, _, _ = boxes
    m = match_boxes(predicted, final)
    base = Image.open(src).convert("RGB")
    scale = 320 / max(base.size)
    base = base.resize((round(base.width * scale), round(base.height * scale)))

    def draw(items, colors):
        img = base.copy()
        d = ImageDraw.Draw(img)
        for (box, color) in zip(items, colors):
            x1, y1, x2, y2 = (v * scale for v in box["xyxy"])
            d.rectangle([x1, y1, x2, y2], outline=color, width=4)
            d.text((x1 + 3, y1 + 2), box["class"], fill=color)
        return img

    kept_p = {i for i, _ in m["kept"]}
    changed_p = {i for i, _ in m["class_changed"]}
    kept_f = {j for _, j in m["kept"]}
    changed_f = {j for _, j in m["class_changed"]}
    kept, red, green, purple = (42, 120, 214), (214, 39, 40), (33, 160, 80), (150, 70, 200)
    before = draw(predicted, [kept if i in kept_p else purple if i in changed_p else red
                              for i in range(len(predicted))])
    after = draw(final, [kept if j in kept_f else purple if j in changed_f else green for j in range(len(final))])
    return before, after, m


def _detail(row, domain):
    pics = _pictures(row["export"], domain, row["image"], row["source_run"])
    kept, removed = row["matched_kept"] or 0, row["matched_removed"] or 0
    added, changed = row["matched_added"] or 0, row["matched_class_changed"] or 0
    predicted = kept + removed + changed
    parts = [f"Kept {kept} of {predicted} box{'es' if predicted != 1 else ''}"]
    if removed:
        parts.append(f"deleted {removed}")
    if changed:
        parts.append(f"changed the class of {changed}")
    if added:
        parts.append(f"drew {added} new")
    head = _join(parts) if len(parts) > 1 else parts[0]
    st.html(f'<div class="rr-detail-head"><b>{html.escape(head)}</b>'
            f'<span>{html.escape(_name(row["reviewer"]))} · {html.escape(_local(row["reviewed_at_utc"]))}</span></div>'
            f'<div class="rr-file">{html.escape(_short(row["image"]))}</div>')
    if pics:
        before, after, _ = pics
        a, b = st.columns(2, gap="small")
        with a:
            st.html('<div class="rr-pic">What the AI drew</div>')
            st.image(before, width=300)
        with b:
            st.html('<div class="rr-pic">Reviewer\'s final boxes</div>')
            st.image(after, width=300)
        st.caption(":blue[Blue: kept] · :red[red: deleted] · :green[green: drawn new] · "
                   ":violet[purple: class changed]")
    reason = str(row["review_reasons"] or "—").replace("_", " ")
    fields = [("Review reason", reason), ("Boxes predicted → final", f"{predicted} → {kept + changed + added}"),
              ("Kept / deleted / added", f"{kept} / {removed} / {added}"), ("Class changed", changed),
              ("Source run", row["source_run"]), ("Model", row["model"]),
              ("Label Studio task", f"#{row['label_studio_task']}"), ("Export", row["export"]),
              ("Reviewer", row["reviewer"]), ("Review mode", row["review_mode"])]
    st.html('<div class="rr-detail"><div class="rr-fields" style="margin-top:0">' + "".join(
        f'<div><span>{k}</span><code>{html.escape(str(v))}</code></div>' for k, v in fields) + "</div></div>")


def _groups(rows, domain, export):
    st.markdown("## Each image")
    by = defaultdict(list)
    for r in rows:
        by[r["verdict"]].append(r)
    top = max((len(v) for v in by.values()), default=1)
    css = []
    box = st.container(key="rr_groups")
    for g, (title, sub, icon, color, bar) in GROUPS.items():
        items = sorted(by.get(g, []), key=lambda r: _short(r["image"]))
        key = f"rr_g_{export}_{g}"
        pct = len(items) / top * 100
        css.append(f'.st-key-{key} summary > span::before {{ background: linear-gradient(to right, {bar} {pct:.0f}%, '
                   f'rgba(128,132,149,.18) {pct:.0f}%); }}'
                   f'.st-key-{key} summary > span::after {{ content: "{len(items)}"; }}')
        if not items:
            css.append(f'.st-key-{key} summary {{ pointer-events: none; opacity: .55; }}'
                       f'.st-key-{key} summary > span > span {{ visibility: hidden; }}')
        exp = box.expander(f":{color}[:material/{icon}:] **{title}** *{sub}*", key=key, on_change="rerun")
        if not exp.open or not items:
            continue
        with exp:
            more = f"rr_all_{export}_{g}"
            shown = items if st.session_state.get(more) else items[:CHIPS]
            by_name = {r["image"]: r for r in shown}
            pick = st.pills(title, list(by_name), selection_mode="single", key=f"rr_pick_{export}_{g}",
                            format_func=_short, label_visibility="collapsed")
            if len(items) > CHIPS and not st.session_state.get(more):
                with st.container(key="rr_more"):
                    if st.button(f"Show all {len(items)}", type="tertiary", key=f"rr_more_{export}_{g}"):
                        st.session_state[more] = True
                        st.rerun()
            if pick:
                _detail(by_name[pick], domain)
            else:
                st.caption("Click an image to see what changed.")
    st.html(f"<style>{''.join(css)}</style>")
    st.caption(f"Boxes are matched by overlap: a reviewer's box covering at least {MATCH_IOU:.0%} of the AI's "
               "box (IoU) counts as the same box, so small moves and resizes count as kept.")


def render(ctx, trail):
    st.html(CSS)
    rows = [r for r in trail if r["domain"] == ctx.domain]
    if not rows:
        st.info(f"No reviews of {ctx.label} collected yet. Review images in Label Studio, then collect them on "
                "the **Review & Retrain** page.")
        return
    batches = defaultdict(list)
    for r in rows:
        batches[r["export"]].append(r)
    batches = dict(sorted(batches.items(), reverse=True))
    export = _pick(ctx, batches)
    rows = batches[export]
    simulated = _simulated(rows)

    t = _export_time(export)
    notice = ""
    if simulated:
        notice = (f'<div class="rr-notice">{len(simulated)} of these reviews were simulated: the dataset\'s '
                  "correct labels were submitted through Label Studio instead of a person checking the AI, "
                  "so they are not human judgements.</div>")
    st.html(f'<h2 class="rr-head">Reviews collected on {t.strftime("%-d %b %Y") if t else html.escape(export)}</h2>'
            f'<div class="rr-sub">{html.escape(_summary(rows))}</div>{notice}')
    _agreement(rows)
    _people(rows, simulated)
    _groups(rows, ctx.domain, export)

    st.divider()
    st.markdown("**Keep a record**")
    st.caption("Who reviewed each image, when, and what they changed. One row per image.")
    st.download_button("Download as spreadsheet (CSV)", csv_text(rows), f"reviews_{export}.csv", "text/csv",
                       type="primary", icon=":material/download:", key="rr_csv")
