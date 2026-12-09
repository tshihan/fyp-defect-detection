"""Inspection history for QA engineers: pick one inspection, see what the AI found and what people did
with it, open any image for its boxes, and download the record."""
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from backend.audit.audit_data import OUTPUT_DIR, load_detection_log
from backend.audit.export_audit import boxes_json, csv_text
from backend.review.select_for_review import DEFAULT_ACCEPT_MIN
from backend.services import context

SINGULAR = {"patches": "patch", "scratches": "scratch"}
PLURAL = {"crazing": "crazing", "rolled-in scale": "rolled-in scale", "copper": "copper", "patch": "patches",
          "scratch": "scratches"}

# status -> (label, legend label)
STATUS = {
    "waiting": ("Waiting for a reviewer", "Waiting for a reviewer"),
    "corrected": ("Reviewer corrected it", "Reviewer corrected AI"),
    "agreed": ("Reviewer agreed with AI", "Reviewer agreed with AI"),
    "confident": ("AI was confident", "Defects, AI was confident"),
    "unchecked": ("Not checked by a person", "Defects found"),
    "none": ("No defects found", "No defects found"),
    "excluded": ("Excluded", "Excluded"),
}
ORDER = list(STATUS)


def _queue(run: str) -> dict | None:
    path = OUTPUT_DIR / run / "review_queue.json"
    return json.loads(path.read_text()) if path.exists() else None


def reasons_of(review_status: str) -> list[str]:
    return review_status.split(": ", 1)[1].split(", ") if review_status.startswith("flagged") else []


def status_of(img: dict) -> str:
    s = img["review_status"]
    if s.startswith("flagged"):
        return {"corrected": "corrected", "accepted as-is": "agreed"}.get(img["review_result"], "waiting")
    if s == "excluded by user":
        return "excluded"
    if not img["detections"]:
        return "none"
    return "confident" if s == "auto-accepted" else "unchecked"


def why(reasons: list[str]) -> str | None:
    """The main reason an image went to review: unsure, flagged by hand, or a random spot check."""
    for r in ("low_confidence", "manual", "spot_check"):
        if r in reasons:
            return r
    return None


def count_phrase(classes) -> str:
    parts = []
    for cls, n in Counter(classes).most_common():
        name = SINGULAR.get(cls, cls).replace("_", " ")
        parts.append(f"{n} {name if n == 1 else PLURAL.get(name, name + 's')}")
    return ", ".join(parts) or "No defects found"


def _date(run_time: str) -> datetime | None:
    try:
        return datetime.fromisoformat(run_time)
    except ValueError:
        return None


def _folder(run: dict) -> str | None:
    return run["input_folder"] if run["input_folder"] != "unknown" else None


def _model(run: dict) -> str:
    return run["model"] + (" (assumed)" if run["model_inferred"] else "")


def _state(run: dict, images: list[dict]) -> tuple[str, str]:
    """(label, tone) of the picker card: what is left to do for this inspection."""
    waiting = sum(1 for i in images if status_of(i) == "waiting")
    if _queue(run["run"]) is None:
        return "Not screened", "gray"
    if waiting:
        return f"{waiting} waiting for review", "orange"
    if run["flagged"]:
        return "All reviewed", "green"
    return "Nothing needed review", "green"


def list_runs(domain: str) -> list[dict]:
    runs, _, images = load_detection_log()
    by_run: dict[str, list[dict]] = {}
    for i in images:
        by_run.setdefault(i["run"], []).append(i)
    out = []
    for run in sorted((r for r in runs if r["domain"] == domain), key=lambda r: r["run"], reverse=True):
        t = _date(run["run_time"])
        state, tone = _state(run, by_run[run["run"]])
        out.append({
            "run": run["run"], "run_time": t.isoformat() if t else None, "images": run["images"],
            "input_folder": _folder(run), "flagged": run["flagged"], "reviewed": run["reviewed"],
            "state": state, "tone": tone,
        })
    return out


def _summary(run: dict, imgs: list[dict], queue: dict | None) -> str:
    folder = f" from {_folder(run)}" if _folder(run) else ""
    found = sum(1 for i in imgs if i["detections"])
    text = f"The AI checked {len(imgs)} images{folder} and found defects in {found}."
    if queue is None:
        return text
    sent = [i for i in imgs if i["review_status"].startswith("flagged")]
    if not sent:
        return text + " It was confident about every image, so none went to a person."
    reason = Counter(why(reasons_of(i["review_status"])) for i in sent)
    if reason["spot_check"] or reason["manual"]:
        parts = [f"{reason['low_confidence']} it was unsure about"] if reason["low_confidence"] else []
        if reason["spot_check"]:
            parts.append(f"{reason['spot_check']} random spot check{'s' if reason['spot_check'] != 1 else ''}")
        if reason["manual"]:
            parts.append(f"{reason['manual']} flagged by hand")
        text += f" It sent {len(sent)} to a person: " + (", ".join(parts[:-1]) + " and " + parts[-1]
                                                         if len(parts) > 1 else parts[0]) + "."
    else:
        text += f" It was unsure about {len(sent)} and sent them to a person."
    waiting = sum(1 for i in sent if status_of(i) == "waiting")
    return text + (f" {waiting} {'are' if waiting != 1 else 'is'} still waiting." if waiting else
                   " All of them have been reviewed.")


def _rule(queue: dict) -> str:
    t = queue["thresholds"]
    rule = (f"an image goes to review if any box has confidence between {t['review_min']:.2f} and "
            f"{t['accept_min']:.2f}")
    extra = []
    if t.get("spot_check_rate"):
        extra.append(f"a random {t['spot_check_rate']:.0%} of the rest go as spot checks")
    if queue["summary"].get("manual"):
        extra.append("some were flagged by hand")
    return "Flagging rule: " + rule + ("; " + " and ".join(extra) if extra else "") + ". Open an image below for its boxes."


def _technical(run: dict, imgs: list[dict], boxes: list[dict], queue: dict | None, accept: float) -> dict:
    confs = [b["confidence"] for b in boxes]
    times = [i["processing_time_s"] for i in imgs if i["processing_time_s"] is not None]
    thr = f"{run['conf_threshold']:.2f}" if run["conf_threshold"] is not None else "Not recorded"
    flagged = f"{run['flagged']} ({run['flagged'] / len(imgs):.0%})" if queue else "—"
    per_class = Counter(b["class"] for b in boxes).most_common()
    return {
        "fields": [{"label": k, "value": v} for k, v in [
            ("Run ID", run["run"]), ("Model file", _model(run)), ("Input folder", _folder(run) or "Not recorded"),
            ("Confidence threshold", thr)]],
        "tiles": [{"label": k, "value": str(v)} for k, v in [
            ("Boxes", len(boxes)), ("Mean confidence", f"{sum(confs) / len(confs):.3f}" if confs else "—"),
            (f"Below {accept:.2f}", f"{sum(c < accept for c in confs)} boxes"), ("Flagged", flagged),
            ("Mean time / image", f"{sum(times) / len(times):.3f} s" if times else "—")]],
        "classes": [{"name": c, "count": n} for c, n in per_class],
        "rule": _rule(queue) if queue else "This inspection ran before images were screened for review.",
    }


def _reason_line(img: dict, status: str, accept: float, boxes: list[dict]) -> str:
    why_ = why(reasons_of(img["review_status"]))
    if why_ == "low_confidence":
        low = min(b["confidence"] for b in boxes)
        return f"Sent for review: low confidence (lowest {low:.4f} < {accept:.2f})"
    if why_ == "manual":
        return "Sent for review: flagged by hand"
    if why_ == "spot_check":
        return "Sent for review: random spot check (the AI was confident)"
    if status == "confident":
        return f"Not sent for review: every box was at least {accept:.2f}"
    if status == "excluded":
        return "Excluded from review by the user"
    if status == "none":
        return "No defects found"
    return "Not screened for review"


def run_detail(domain: str, run_id: str) -> dict:
    runs, detections, images = load_detection_log()
    run = next((r for r in runs if r["run"] == run_id and r["domain"] == domain), None)
    if run is None:
        raise FileNotFoundError(run_id)
    imgs = [i for i in images if i["run"] == run_id]
    boxes = [d for d in detections if d["run"] == run_id]
    boxes_by_image: dict[str, list[dict]] = {}
    for b in boxes:
        boxes_by_image.setdefault(b["image"], []).append(b)
    queue = _queue(run_id)
    accept = queue["thresholds"]["accept_min"] if queue else DEFAULT_ACCEPT_MIN
    results = {r["filename"]: r for r in json.loads((OUTPUT_DIR / run_id / "results.json").read_text())}

    rows = []
    for img in sorted(imgs, key=lambda i: (ORDER.index(status_of(i)), i["image"])):
        status = status_of(img)
        bxs = boxes_by_image.get(img["image"], [])
        res = results.get(img["image"], {})
        rows.append({
            "image": img["image"],
            "status": status,
            "status_label": STATUS[status][0],
            "title": count_phrase(b["class"] for b in bxs),
            "spot_check": why(reasons_of(img["review_status"])) == "spot_check",
            "reason": _reason_line(img, status, accept, bxs),
            "processing_time_s": img["processing_time_s"],
            "image_url": context.file_url(res.get("image_path")),
            "annotated_url": context.file_url(res.get("output_path")),
            "image_width": res.get("image_width"),
            "image_height": res.get("image_height"),
            "boxes": [{"box": b["box"], "class": b["class"], "confidence": b["confidence"],
                       "xyxy": [b["x1"], b["y1"], b["x2"], b["y2"]]} for b in bxs],
        })
    counts = Counter(r["status"] for r in rows)
    t = _date(run["run_time"])
    return {
        "run": run_id, "run_time": t.isoformat() if t else None, "images": len(imgs),
        "summary": _summary(run, imgs, queue),
        "early": queue is None,
        "accept_min": accept,
        "waiting": counts.get("waiting", 0),
        "bar": [{"status": k, "label": STATUS[k][1], "count": counts[k]} for k in ORDER if counts.get(k)],
        "technical": _technical(run, imgs, boxes, queue, accept),
        "rows": rows,
    }


def download_csv(domain: str, run_id: str) -> str:
    _, detections, _ = load_detection_log()
    return csv_text([d for d in detections if d["run"] == run_id and d["domain"] == domain])


def download_boxes(domain: str, run_id: str) -> str:
    _, detections, _ = load_detection_log()
    return boxes_json([d for d in detections if d["run"] == run_id and d["domain"] == domain])


def has_run(domain: str, run_id: str) -> bool:
    return Path(OUTPUT_DIR / run_id / "results.json").exists() and any(r["run"] == run_id for r in list_runs(domain))
