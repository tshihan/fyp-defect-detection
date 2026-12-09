"""Human review record for QA engineers: pick one review batch (one corrections export), see how often
reviewers agreed with the AI, who reviewed, and what changed on each image, with the AI's boxes beside the
reviewer's. Boxes are compared by overlap (audit_data.match_boxes)."""
import re
from collections import defaultdict
from datetime import datetime, timezone

from backend.audit.audit_data import MATCH_IOU, _queue_items, load_audit_trail, match_boxes, review_boxes
from backend.audit.export_audit import csv_text
from backend.dataset_config import CORRECTIONS_DIR
from backend.services import context
from backend.services.text import and_join

# verdict -> (title, explanation)
GROUPS = {
    "agreed": ("Agreed with the AI", "Every box the AI drew was correct"),
    "missed": ("AI missed defects", "Reviewer drew new boxes the AI did not find"),
    "non_defect": ("AI marked non-defects", "Reviewer deleted boxes that were not real defects"),
    "redrawn": ("Boxes redrawn", "Reviewer changed a box's class, or deleted boxes and drew others"),
}
REASONS = {"low_confidence": ("When the AI was unsure", "Images the AI flagged because it was not confident."),
           "spot_check": ("Random spot checks", "Images picked at random to check the AI when it was confident."),
           "manual": ("Flagged by hand", "Images someone sent for review themselves.")}


def short(filename: str) -> str:
    """Roboflow file names carry a hash: crazing_116_jpg.rf.<hash>.jpg → crazing_116.jpg."""
    return re.sub(r"_(jpg|jpeg|png)\.rf\.[0-9a-f]+", "", filename)


def name_of(reviewer) -> str:
    return str(reviewer).split("@")[0] if reviewer else "unknown"


def export_time(export: str) -> datetime | None:
    try:
        return datetime.strptime(export, "%Y-%m-%d_%H%M%S")
    except ValueError:
        return None


def local_time(iso) -> str:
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


def _why(reasons) -> str | None:
    reasons = str(reasons or "")
    for r in ("low_confidence", "manual", "spot_check"):
        if r in reasons:
            return r
    return None


def _simulated(rows: list[dict]) -> list[dict]:
    return [r for r in rows if not str(r["review_mode"]).startswith("Label Studio")]


def _batches(domain: str) -> dict[str, list[dict]]:
    batches: dict[str, list[dict]] = defaultdict(list)
    for r in load_audit_trail():
        if r["domain"] == domain:
            batches[r["export"]].append(r)
    return dict(sorted(batches.items(), reverse=True))


def list_batches(domain: str) -> list[dict]:
    out = []
    for export, rows in _batches(domain).items():
        t = export_time(export)
        out.append({"export": export, "time": t.isoformat() if t else None, "images": len(rows),
                    "reviewers": sorted({name_of(r["reviewer"]) for r in rows})})
    return out


def batch_detail(domain: str, export: str) -> dict:
    rows = _batches(domain).get(export)
    if rows is None:
        raise FileNotFoundError(export)
    simulated = _simulated(rows)
    t = export_time(export)

    people = sorted({name_of(r["reviewer"]) for r in rows})
    who = people[0] if len(people) == 1 else f"{len(people)} people"
    agreed = sum(r["verdict"] == "agreed" for r in rows)
    summary = (f"{who} checked {len(rows)} images the AI sent for review. They agreed with the AI on {agreed} "
               f"and corrected {len(rows) - agreed}.")
    notice = (f"{len(simulated)} of these reviews were simulated: the dataset's correct labels were submitted "
              "through Label Studio instead of a person checking the AI, so they are not human judgements."
              if simulated else None)

    by_reason = defaultdict(list)
    for r in rows:
        by_reason[_why(r["review_reasons"])].append(r)
    tiles = [{"key": k, "title": REASONS[k][0], "text": REASONS[k][1],
              "corrected": sum(r["verdict"] != "agreed" for r in by_reason[k]), "total": len(by_reason[k])}
             for k in REASONS if by_reason.get(k)]

    by_person = defaultdict(list)
    for r in rows:
        by_person[r["reviewer"]].append(r)
    reviewers = []
    for reviewer, mine in sorted(by_person.items(), key=lambda kv: -len(kv[1])):
        a = sum(r["verdict"] == "agreed" for r in mine)
        reviewers.append({"name": name_of(reviewer), "images": len(mine), "corrected": len(mine) - a,
                          "agreed": a, "simulated": any(r in simulated for r in mine)})

    by_verdict = defaultdict(list)
    for r in rows:
        by_verdict[r["verdict"]].append(r)
    groups = [{
        "verdict": g, "title": title, "text": sub,
        "images": [{"image": r["image"], "short": short(r["image"])}
                   for r in sorted(by_verdict.get(g, []), key=lambda r: short(r["image"]))],
    } for g, (title, sub) in GROUPS.items()]

    return {
        "export": export, "time": t.isoformat() if t else None, "images": len(rows),
        "summary": summary, "notice": notice,
        "agreed": agreed, "corrected": len(rows) - agreed, "reasons": tiles, "reviewers": reviewers,
        "groups": groups, "match_iou": MATCH_IOU,
    }


def image_detail(domain: str, export: str, image: str) -> dict:
    row = next((r for r in _batches(domain).get(export, []) if r["image"] == image), None)
    if row is None:
        raise FileNotFoundError(image)
    export_dir = CORRECTIONS_DIR / export / domain
    src = export_dir / "images" / image
    boxes = review_boxes(export_dir, {"filename": image}, _queue_items(row["source_run"]))

    predicted, final, status_p, status_f = [], [], {}, {}
    width = height = None
    if boxes:
        predicted, final, width, height = boxes
        m = match_boxes(predicted, final)
        kept_p, changed_p = {i for i, _ in m["kept"]}, {i for i, _ in m["class_changed"]}
        kept_f, changed_f = {j for _, j in m["kept"]}, {j for _, j in m["class_changed"]}
        status_p = {i: "kept" if i in kept_p else "changed" if i in changed_p else "removed"
                    for i in range(len(predicted))}
        status_f = {j: "kept" if j in kept_f else "changed" if j in changed_f else "added"
                    for j in range(len(final))}

    kept, removed = row["matched_kept"] or 0, row["matched_removed"] or 0
    added, changed = row["matched_added"] or 0, row["matched_class_changed"] or 0
    n_pred = kept + removed + changed
    parts = [f"Kept {kept} of {n_pred} box{'es' if n_pred != 1 else ''}"]
    if removed:
        parts.append(f"deleted {removed}")
    if changed:
        parts.append(f"changed the class of {changed}")
    if added:
        parts.append(f"drew {added} new")
    head = and_join(parts) if len(parts) > 1 else parts[0]

    reason = str(row["review_reasons"] or "—").replace("_", " ")
    fields = [("Review reason", reason), ("Boxes predicted → final", f"{n_pred} → {kept + changed + added}"),
              ("Kept / deleted / added", f"{kept} / {removed} / {added}"), ("Class changed", changed),
              ("Source run", row["source_run"]), ("Model", row["model"]),
              ("Label Studio task", f"#{row['label_studio_task']}"), ("Export", row["export"]),
              ("Reviewer", row["reviewer"]), ("Review mode", row["review_mode"])]
    return {
        "image": image, "short": short(image), "head": head, "reviewer": name_of(row["reviewer"]),
        "reviewed_at": local_time(row["reviewed_at_utc"]),
        "image_url": context.file_url(src) if src.exists() else None,
        "image_width": width, "image_height": height,
        "predicted": [{"class": b["class"], "xyxy": [round(v, 1) for v in b["xyxy"]],
                       "confidence": b.get("confidence"), "status": status_p[i]} for i, b in enumerate(predicted)],
        "final": [{"class": b["class"], "xyxy": [round(v, 1) for v in b["xyxy"]],
                   "status": status_f[j]} for j, b in enumerate(final)],
        "fields": [{"label": k, "value": str(v)} for k, v in fields],
    }


def download_csv(domain: str, export: str) -> str:
    return csv_text(_batches(domain).get(export, []))
