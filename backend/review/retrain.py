"""Phase 6: fine-tune the current model on its training set plus reviewed corrections.

Steps (see documentation_fyp2.md §8):
  1. Collect data/corrections/*/<domain>/ (newest correction of an image wins).
  2. Leakage check — drop corrections of test images, and of validation images outside the
     production pool. Matched on the Roboflow base name (dataset_config.base_name).
  3. Build train/val lists: original train (+ corrections), valid minus the production pool,
     and the unchanged test split.
  4. Fine-tune from the current model with the hyperparameters stored in its checkpoint,
     so only the data changes between versions.
  5. Evaluate the current and the new model on the same test split.
  6. Promote the new model (data/models/<domain>_v<N>.pt) only if test mAP@50 did not drop.
  7. Record the run in data/models/registry.json (read by the audit).

Run with the main .venv (needs ultralytics), from the repo root:
  .venv/bin/python -m backend.review.retrain --domain pcb [--epochs 30] [--dry-run]
"""
import argparse
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from backend.dataset_config import (
    CORRECTIONS_DIR,
    DATASETS,
    IMAGE_EXT,
    MODELS_DIR,
    REGISTRY_PATH,
    RETRAIN_RUNS_DIR,
    base_name,
    load_pool,
    split_images,
)

# Run-specific settings in a checkpoint's train_args that must not carry over to a new run
_RUN_ARGS = {"model", "data", "device", "project", "name", "save_dir", "resume", "exist_ok",
             "workers", "epochs", "close_mosaic", "plots", "time"}

# Promotion gate (champion vs challenger on the fixed test split, see documentation_fyp2.md §8):
#   1. mAP@50-95 must not drop — the score Ultralytics itself uses to pick best.pt
#   2. mAP@50 may drop at most MAX_MAP50_DROP — defects must still be found
#   3. no class's AP@50 may drop more than MAX_CLASS_AP50_DROP — only for classes with at least
#      MIN_CLASS_BOXES test boxes; smaller classes are too noisy to judge (steel pitted_surface has 33)
MAX_MAP50_DROP = 0.01
MAX_CLASS_AP50_DROP = 0.05
MIN_CLASS_BOXES = 50


# ── Registry ───────────────────────────────────────────────────────────────────
def load_registry():
    registry = json.loads(REGISTRY_PATH.read_text()) if REGISTRY_PATH.exists() else {}
    for domain, spec in DATASETS.items():
        registry.setdefault(domain, {
            "current": spec["v1_model"],
            "versions": [{"version": 1, "file": spec["v1_model"],
                          "source": "original training (Lightning AI, Tesla T4)",
                          "test_metrics": None}],
            "runs": [],
        })
    return registry


def save_registry(registry):
    REGISTRY_PATH.write_text(json.dumps(registry, indent=2) + "\n")


def current_version(entry):
    return next(v for v in entry["versions"] if v["file"] == entry["current"])


# ── Data ───────────────────────────────────────────────────────────────────────
def collect_corrections(domain, corrections_dir):
    """Corrected images by base name; later exports override earlier ones."""
    names = DATASETS[domain]["names"]
    found = {}
    for export in sorted(p for p in corrections_dir.glob(f"*/{domain}") if p.is_dir()):
        classes_file = export / "classes.txt"
        if classes_file.exists() and classes_file.read_text().split() != names:
            raise SystemExit(f"Class list in {classes_file} does not match the {domain} dataset {names}")
        for img in sorted((export / "images").iterdir()):
            if img.suffix.lower() not in IMAGE_EXT:
                continue
            label = export / "labels" / f"{img.stem}.txt"
            if not label.exists():
                print(f"  ! no label file for {img.relative_to(corrections_dir)}, skipped")
                continue
            found[base_name(img.name)] = {"image": img, "export": export.parent.name}
    return found


def test_box_counts(domain):
    """Number of ground-truth boxes per class name in the test split."""
    names = DATASETS[domain]["names"]
    counts = dict.fromkeys(names, 0)
    for label in (DATASETS[domain]["root"] / "test" / "labels").glob("*.txt"):
        for line in label.read_text().splitlines():
            if line.strip():
                counts[names[int(line.split()[0])]] += 1
    return counts


def plan_dataset(domain, corrections_dir=CORRECTIONS_DIR, use_corrections=True):
    """Work out the train/val lists without writing anything → (summary, train_list, val_list)."""
    spec = DATASETS[domain]
    pool = load_pool(domain)
    train = split_images(domain, "train")
    valid = split_images(domain, "valid")
    test = split_images(domain, "test")
    train_names = {base_name(p.name) for p in train}
    valid_names = {base_name(p.name) for p in valid}
    test_names = {base_name(p.name) for p in test}

    if pool - {base_name(p.name) for p in split_images(domain, spec["pool_split"])}:
        raise SystemExit(f"Production pool list does not match the {spec['pool_split']} split of "
                         f"{spec['root'].name} — was the dataset re-downloaded at a different version?")

    corrections = collect_corrections(domain, corrections_dir) if use_corrections else {}
    used, skipped = {}, {"test_split": [], "validation_split": []}
    for name, c in corrections.items():
        if name in test_names:
            skipped["test_split"].append(c["image"].name)
        elif name in valid_names and name not in pool:
            skipped["validation_split"].append(c["image"].name)
        else:
            used[name] = c

    overrides = set(used) & train_names
    train_list = [p for p in train if base_name(p.name) not in overrides]
    train_list += [c["image"] for c in used.values()]
    val_list = [p for p in valid if base_name(p.name) not in pool]

    summary = {
        "corrections_found": len(corrections),
        "corrections_used": len(used),
        "corrections_replacing_train_labels": len(overrides),
        "corrections_skipped": {k: sorted(v) for k, v in skipped.items()},
        "corrections_exports": sorted({c["export"] for c in used.values()}),
        "corrections_per_export": {e: sum(c["export"] == e for c in used.values())
                                   for e in sorted({c["export"] for c in used.values()})},
        "train_images": len(train_list),
        "val_images": len(val_list),
        "test_images": len(test),
        "pool_size": len(pool),
    }
    return summary, train_list, val_list


def build_dataset(domain, corrections_dir, run_dir, use_corrections=True):
    """Write train.txt / val.txt / data.yaml for this run and return a summary of the data used."""
    spec = DATASETS[domain]
    summary, train_list, val_list = plan_dataset(domain, corrections_dir, use_corrections)
    if not summary["pool_size"]:
        print(f"  ! no production pool for {domain} — run backend/review/make_production_pool.py "
              f"(validation set is used in full)")

    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "train.txt").write_text("\n".join(str(p) for p in train_list) + "\n")
    (run_dir / "val.txt").write_text("\n".join(str(p) for p in val_list) + "\n")
    yaml_lines = [
        f"train: {run_dir / 'train.txt'}",
        f"val: {run_dir / 'val.txt'}",
        f"test: {spec['root'] / 'test' / 'images'}",
        f"nc: {len(spec['names'])}",
        f"names: {json.dumps(spec['names'])}",
    ]
    (run_dir / "data.yaml").write_text("\n".join(yaml_lines) + "\n")
    return summary


# ── Training / evaluation ──────────────────────────────────────────────────────
def pick_device(requested):
    if requested:
        return requested
    import torch
    if torch.cuda.is_available():
        return "0"
    return "mps" if torch.backends.mps.is_available() else "cpu"


def evaluate(weights, data_yaml, device, run_dir, name):
    from ultralytics import YOLO
    res = YOLO(str(weights)).val(data=str(data_yaml), split="test", device=device, batch=16,
                                 plots=False, project=str(run_dir), name=name, exist_ok=True,
                                 verbose=False)
    names = res.names
    return {
        "mAP50": round(float(res.box.map50), 4),
        "mAP50_95": round(float(res.box.map), 4),
        "precision": round(float(res.box.mp), 4),
        "recall": round(float(res.box.mr), 4),
        "per_class_AP50": {names[int(c)]: round(float(ap), 4)
                           for c, ap in zip(res.box.ap_class_index, res.box.ap50, strict=False)},
    }


def fine_tune(base_weights, data_yaml, epochs, device, run_dir):
    from ultralytics import YOLO
    model = YOLO(str(base_weights))
    args = {k: v for k, v in (model.ckpt.get("train_args") or {}).items() if k not in _RUN_ARGS}
    orig_close_mosaic = (model.ckpt.get("train_args") or {}).get("close_mosaic", 10)
    args.update(
        data=str(data_yaml),
        epochs=epochs,
        close_mosaic=min(orig_close_mosaic, epochs // 2),
        device=device,
        project=str(run_dir),
        name="train",
        exist_ok=True,
        plots=True,
    )
    model.train(**args)
    best = run_dir / "train" / "weights" / "best.pt"
    if not best.exists():
        raise SystemExit(f"Training finished but {best} was not written")
    return best, {k: args[k] for k in ("epochs", "lr0", "optimizer", "batch", "imgsz", "patience",
                                        "close_mosaic", "seed")}


def promotion_checks(base, new, box_counts):
    """The three promotion rules → list of {check, passed, detail}."""
    checks = [
        {"check": "mAP50-95 did not drop",
         "passed": new["mAP50_95"] >= base["mAP50_95"],
         "detail": f"{base['mAP50_95']:.4f} → {new['mAP50_95']:.4f}"},
        {"check": f"mAP50 dropped at most {MAX_MAP50_DROP}",
         "passed": new["mAP50"] >= base["mAP50"] - MAX_MAP50_DROP,
         "detail": f"{base['mAP50']:.4f} → {new['mAP50']:.4f}"},
    ]
    judged = [c for c, n in box_counts.items() if n >= MIN_CLASS_BOXES]
    worse = [f"{c} {base['per_class_AP50'].get(c, 0):.3f} → {new['per_class_AP50'].get(c, 0):.3f}"
             for c in judged
             if new["per_class_AP50"].get(c, 0) < base["per_class_AP50"].get(c, 0) - MAX_CLASS_AP50_DROP]
    unjudged = [f"{c} ({n} boxes)" for c, n in box_counts.items() if n < MIN_CLASS_BOXES]
    checks.append({
        "check": f"no class AP50 dropped more than {MAX_CLASS_AP50_DROP} "
                 f"(classes with ≥{MIN_CLASS_BOXES} test boxes)",
        "passed": not worse,
        "detail": ("dropped: " + ", ".join(worse) if worse else f"checked {len(judged)} class(es)")
                  + (f"; not judged: {', '.join(unjudged)}" if unjudged else ""),
    })
    return checks


def new_corrections(summary, entry):
    """How many usable corrections the current model was NOT trained on.

    Corrections accumulate (every retrain trains on all of them), so only exports that are not
    part of the run that produced the current model count as new. A re-corrected image lands in
    a newer export, so it counts as new too.
    """
    producer = next((r for r in entry["runs"] if r.get("promoted_as") == entry["current"]), None)
    seen = set(producer["data"]["corrections_exports"]) if producer else set()
    return sum(n for export, n in summary.get("corrections_per_export", {}).items() if export not in seen)


def latest_control(entry, base_file):
    """Most recent control run (no corrections) from the same base model, if any."""
    return next((r for r in reversed(entry["runs"])
                 if r.get("kind") == "control" and r["base_model"] == base_file), None)


# ── Main ───────────────────────────────────────────────────────────────────────
def retrain(domain, epochs, device, corrections_dir, min_corrections, dry_run, promote, control,
            *, defer_benchmark=False):
    started = datetime.now()
    kind = "control" if control else "retrain"
    run_dir = RETRAIN_RUNS_DIR / f"{domain}_{kind}_{started.strftime('%Y-%m-%d_%H%M%S')}"
    registry = load_registry()
    entry = registry[domain]
    base_file = entry["current"]
    base_weights = MODELS_DIR / base_file
    if not base_weights.exists():
        raise SystemExit(f"Current {domain} model not found: {base_weights}")

    print(f"[{domain}] base model: {base_file}" + ("  (CONTROL run: no corrections, never promoted)"
                                                   if control else ""))
    data = build_dataset(domain, corrections_dir, run_dir, use_corrections=not control)
    sk = data["corrections_skipped"]
    data["corrections_new"] = new_corrections(data, entry)
    print(f"  corrections: {data['corrections_found']} found, {data['corrections_used']} used "
          f"({data['corrections_new']} new since {base_file}, "
          f"{data['corrections_replacing_train_labels']} replace existing train labels)")
    for split, files in sk.items():
        if files:
            print(f"  ! skipped {len(files)} correction(s) of {split.replace('_', ' ')} images "
                  f"(leakage): {', '.join(files[:5])}{' …' if len(files) > 5 else ''}")
    print(f"  data: train {data['train_images']}, val {data['val_images']} "
          f"(pool of {data['pool_size']} held out), test {data['test_images']} (fixed)")
    print(f"  run folder: {run_dir}")

    if dry_run:
        print("  dry run — dataset files written, no training.")
        return
    if not control and data["corrections_new"] < min_corrections:
        shutil.rmtree(run_dir)
        raise SystemExit(f"  only {data['corrections_new']} new correction(s) since {base_file}, need at "
                         f"least {min_corrections} (--min-corrections). Retraining on the same data "
                         f"again would not add anything. Nothing trained.")

    device = pick_device(device)
    data_yaml = run_dir / "data.yaml"
    print(f"  evaluating {base_file} on the test split …")
    base_metrics = evaluate(base_weights, data_yaml, device, run_dir, "eval_base")
    if current_version(entry).get("test_metrics") is None:
        current_version(entry)["test_metrics"] = base_metrics

    print(f"  fine-tuning for {epochs} epochs on {device} …")
    t0 = time.time()
    best, hparams = fine_tune(base_weights, data_yaml, epochs, device, run_dir)
    train_minutes = round((time.time() - t0) / 60, 1)

    print("  evaluating the new model on the test split …")
    new_metrics = evaluate(best, data_yaml, device, run_dir, "eval_new")
    checks = promotion_checks(base_metrics, new_metrics, test_box_counts(domain))
    passed = all(c["passed"] for c in checks)

    new_file = None
    if passed and promote and not control:
        version = max(v["version"] for v in entry["versions"]) + 1
        new_file = f"{domain}_v{version}.pt"
        shutil.copy2(best, MODELS_DIR / new_file)
        entry["versions"].append({
            "version": version,
            "file": new_file,
            "source": f"fine-tuned from {base_file} with {data['corrections_used']} correction(s)",
            "test_metrics": new_metrics,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })
        entry["current"] = new_file

    control_run = None if control else latest_control(entry, base_file)
    entry["runs"].append({
        "run": run_dir.name,
        "kind": kind,
        "started_at": started.isoformat(timespec="seconds"),
        "base_model": base_file,
        "device": device,
        "train_minutes": train_minutes,
        "hyperparameters": hparams,
        "data": data,
        "test_metrics_base": base_metrics,
        "test_metrics_new": new_metrics,
        "promotion_checks": checks,
        "compared_control_run": control_run["run"] if control_run else None,
        "promoted": new_file is not None,
        "promoted_as": new_file,
    })
    save_registry(registry)

    print(f"\n  test results ({base_file} → {'control' if control else 'new model'}):")
    for c in checks:
        print(f"    {'✅' if c['passed'] else '❌'} {c['check']}: {c['detail']}")
    if control_run:
        cm = control_run["test_metrics_new"]
        print(f"  vs control run {control_run['run']} (same training, no corrections): "
              f"mAP50-95 {cm['mAP50_95']:.4f} → {new_metrics['mAP50_95']:.4f} "
              f"({new_metrics['mAP50_95'] - cm['mAP50_95']:+.4f}), "
              f"mAP50 {cm['mAP50']:.4f} → {new_metrics['mAP50']:.4f}")
    elif not control:
        print("  no control run yet — run with --control to measure the effect of extra training alone")
    if control:
        print("  control run recorded (never promoted)")
    elif new_file:
        print(f"  ✅ promoted → data/models/{new_file} (now the current {domain} model)")
    elif passed:
        print("  passed, but not promoted (--no-promote)")
    else:
        print(f"  ❌ not promoted, {base_file} stays current")
    print(f"  recorded in {REGISTRY_PATH.relative_to(REGISTRY_PATH.parents[2])}")

    if new_file and not defer_benchmark:
        benchmark_promoted(domain, new_file, run_dir.name)


def benchmark_promoted(domain, model_file, run_id):
    try:
        from backend.inference.benchmark_model import benchmark

        benchmark(domain, model_file)
    except (Exception, SystemExit) as exc:
        message = str(exc) or type(exc).__name__
        print(f"  Benchmark failed after activating {model_file}: {message}", file=sys.stderr)
        registry = load_registry()
        run_record = next(r for r in registry[domain]["runs"] if r["run"] == run_id)
        run_record["benchmark_error"] = message
        save_registry(registry)


def main():
    parser = argparse.ArgumentParser(description="Retrain a defect model with reviewed corrections (Phase 6).")
    parser.add_argument("--domain", choices=list(DATASETS), required=True)
    parser.add_argument("--epochs", type=int, default=30, help="Fine-tuning epochs (default 30)")
    parser.add_argument("--device", default=None, help="mps / cpu / 0 (default: best available)")
    parser.add_argument("--corrections-dir", type=Path, default=CORRECTIONS_DIR,
                        help="Folder of import_corrections.py exports (default data/corrections)")
    parser.add_argument("--min-corrections", type=int, default=1,
                        help="Refuse to train with fewer NEW corrections (since the current model) than this")
    parser.add_argument("--dry-run", action="store_true", help="Build the dataset and report, do not train")
    parser.add_argument("--no-promote", action="store_true", help="Evaluate but never promote the new model")
    parser.add_argument("--control", action="store_true",
                        help="Same fine-tune without any corrections, to measure the effect of extra "
                             "training alone (never promoted). Use the same --epochs as the real run.")
    parser.add_argument("--defer-benchmark", action="store_true",
                        help="Benchmark the promoted model after transferring it to the inspection machine")
    args = parser.parse_args()
    retrain(args.domain, args.epochs, args.device, args.corrections_dir.resolve(),
            args.min_corrections, args.dry_run, not args.no_promote, args.control,
            defer_benchmark=args.defer_benchmark)


if __name__ == "__main__":
    main()
