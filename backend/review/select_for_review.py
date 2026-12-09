import argparse
import json
import math
import random
from datetime import datetime
from pathlib import Path

# Confidence bands (see documentation_fyp2.md §1.1)
DEFAULT_REVIEW_MIN = 0.25   # boxes below this are treated as noise and ignored
DEFAULT_ACCEPT_MIN = 0.60   # images whose boxes are all at or above this are auto-accepted
DEFAULT_SPOT_CHECK = 0.05   # fraction of auto-accepted images sent for random QC review


def select_for_review(results, review_min, accept_min, spot_check_rate, manual=(), seed=None):
    """Split inspection results into a review queue and an auto-accepted list.

    An image is flagged if any detection falls in [review_min, accept_min), if it is
    named in `manual`, or if it is picked by the random spot-check of auto-accepted images.
    """
    manual = set(manual)
    queue, accepted = [], []

    for r in results:
        detections = [d for d in r["detections"] if d["confidence"] >= review_min]
        reasons = []
        if any(d["confidence"] < accept_min for d in detections):
            reasons.append("low_confidence")
        if r["filename"] in manual:
            reasons.append("manual")

        item = {
            "filename": r["filename"],
            "image_path": r.get("image_path"),
            "image_width": r.get("image_width"),
            "image_height": r.get("image_height"),
            "model": r.get("model"),
            "min_confidence": min((d["confidence"] for d in detections), default=None),
            "detections": detections,
            "reasons": reasons,
        }
        (queue if reasons else accepted).append(item)

    # Spot-check also samples images with zero detections, to catch missed defects
    n_spot = math.ceil(len(accepted) * spot_check_rate) if spot_check_rate > 0 else 0
    for item in random.Random(seed).sample(accepted, min(n_spot, len(accepted))):
        item["reasons"].append("spot_check")
        queue.append(item)
        accepted.remove(item)

    return queue, accepted


def run_warnings(results, review_min, manual=()):
    """Problems with a run that would stop it fully feeding the review band or the Label Studio export."""
    warnings = []
    run_conf = max((r.get("conf_threshold", 0) for r in results), default=0)
    if run_conf > review_min:
        warnings.append(f"inference ran at conf>={run_conf}, so boxes between {review_min} and "
                        f"{run_conf} were never recorded. Re-run the inspection with --conf {review_min}.")
    if any("image_path" not in r for r in results):
        warnings.append("results.json has no image_path/size fields (older run). "
                        "Re-run the inspection before exporting to Label Studio.")
    unknown = set(manual) - {r["filename"] for r in results}
    if unknown:
        warnings.append(f"manual filenames not in this run: {', '.join(sorted(unknown))}")
    return warnings


def build_queue_file(results_path, total_images, queue, accepted,
                     review_min, accept_min, spot_check_rate, seed, excluded=()):
    """The review_queue.json contents; `excluded` lists flagged images a user chose not to send."""
    counts = {
        reason: sum(reason in item["reasons"] for item in queue)
        for reason in ("low_confidence", "manual", "spot_check")
    }
    return {
        "created_at": datetime.now().isoformat(),
        "source_results": str(Path(results_path).resolve()),
        "thresholds": {
            "review_min": review_min,
            "accept_min": accept_min,
            "spot_check_rate": spot_check_rate,
            "seed": seed,
        },
        "summary": {
            "total_images": total_images,
            "queued": len(queue),
            "auto_accepted": len(accepted),
            "excluded": len(excluded),
            **counts,
        },
        "queue": queue,
        "auto_accepted": [item["filename"] for item in accepted],
        "excluded": list(excluded),
    }


def main():
    parser = argparse.ArgumentParser(description="Select images from an inspection run for human review.")
    parser.add_argument("--results", required=True, help="Path to a run's results.json")
    parser.add_argument("--review-min", type=float, default=DEFAULT_REVIEW_MIN,
                        help=f"Ignore boxes below this confidence (default: {DEFAULT_REVIEW_MIN})")
    parser.add_argument("--accept-min", type=float, default=DEFAULT_ACCEPT_MIN,
                        help=f"Auto-accept boxes at or above this confidence (default: {DEFAULT_ACCEPT_MIN})")
    parser.add_argument("--spot-check", type=float, default=DEFAULT_SPOT_CHECK,
                        help=f"Fraction of auto-accepted images to review anyway (default: {DEFAULT_SPOT_CHECK})")
    parser.add_argument("--manual", nargs="*", default=[], help="Filenames to always send for review")
    parser.add_argument("--seed", type=int, default=None, help="Random seed for a reproducible spot-check")
    parser.add_argument("--output", default=None, help="Output path (default: review_queue.json next to results.json)")
    args = parser.parse_args()

    if not 0 <= args.review_min < args.accept_min <= 1:
        parser.error("thresholds must satisfy 0 <= --review-min < --accept-min <= 1")

    results_path = Path(args.results)
    with open(results_path) as f:
        results = json.load(f)

    for warning in run_warnings(results, args.review_min, args.manual):
        print(f"WARNING: {warning}")

    queue, accepted = select_for_review(
        results, args.review_min, args.accept_min, args.spot_check, args.manual, args.seed
    )
    output = build_queue_file(
        results_path, len(results), queue, accepted,
        args.review_min, args.accept_min, args.spot_check, args.seed,
    )
    counts = output["summary"]

    out_path = Path(args.output) if args.output else results_path.parent / "review_queue.json"
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n{'Image':<45} {'Min conf':>8}  Reasons")
    print("-" * 75)
    for item in queue:
        min_conf = f"{item['min_confidence']:.2f}" if item["min_confidence"] is not None else "-"
        print(f"{item['filename'][:45]:<45} {min_conf:>8}  {', '.join(item['reasons'])}")
    print("-" * 75)
    print(f"Queued {len(queue)}/{len(results)} images  |  auto-accepted {len(accepted)}  |  "
          f"low_confidence={counts['low_confidence']} manual={counts['manual']} "
          f"spot_check={counts['spot_check']}")
    print(f"Review queue saved → {out_path}\n")


if __name__ == "__main__":
    main()
