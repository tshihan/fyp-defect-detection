"""End-to-end latency benchmark (FYP1 NFR) + suggested confidence threshold for a model version.

1. Pipeline latency per image, against the FYP1 non-functional requirement
   (raw input → Label Studio confirmation ≤ 5 s):
     preprocessing        ≤ 0.3 s   read image, PCB grayscale conversion, Ultralytics letterbox/normalise
     YOLO inference       ≤ 2.0 s   forward pass + NMS
     box extraction+JSON  ≤ 0.5 s   boxes → dicts, JSON serialisation, write to disk
     Label Studio export  ≤ 2.0 s   import one task with its pre-annotations, until LS confirms
                                    (temporary project, deleted afterwards — needs Label Studio running)
   plus, outside the budget: saving the annotated image (Module 1 does this per image) and PDF report
   generation for the whole batch (FYP1 latency testing, no budget set).
   The same code paths as Module 1 / Module 2, on test-split images after a few warm-up images,
   on the device Module 1 uses (Ultralytics' default). A stage passes if its p95 is within budget.
2. Suggested threshold: validates on the validation split (minus the production pool — never the
   test split, which must stay untouched for scoring) and picks the confidence with the best F1
   (the best balance between catching defects and avoiding false alarms).

Results are stored in module1/models/registry.json under the model version ("benchmark").

Usage (main .venv, from the repo root; start Label Studio first to include the export stage):
  .venv/bin/python module1/benchmark_model.py --domain steel            # current steel model
  .venv/bin/python module1/benchmark_model.py --domain all
  .venv/bin/python module1/benchmark_model.py --domain pcb --model pcb_best.pt --images 100
"""
import argparse
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "module2"))
sys.path.insert(0, str(ROOT / "module1"))
from dataset_config import DATASETS, MODELS_DIR, base_name, load_pool, split_images  # noqa: E402
from retrain import load_registry, save_registry  # noqa: E402

WARMUP_IMAGES = 5
LS_PYTHON = ROOT / ".venv-labelstudio" / "bin" / "python"

# FYP1 non-functional requirement (slides p.13): budget per image, seconds
STAGES = [
    ("preprocessing", "Image preprocessing", 0.3),
    ("inference", "YOLO inference", 2.0),
    ("serialisation", "Box extraction & JSON", 0.5),
    ("label_studio_export", "Label Studio export", 2.0),
]
TOTAL_BUDGET_S = 5.0


def _machine(device):
    if device.startswith("cuda"):
        import torch
        return torch.cuda.get_device_name(0)
    if platform.system() == "Darwin":
        try:
            chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                  capture_output=True, text=True).stdout.strip()
            return f"{chip} ({device})"
        except OSError:
            pass
    return f"{platform.processor() or platform.machine()} ({device})"


def _percentile(values, q):
    values = sorted(values)
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def benchmark_pipeline(model, domain, n_images, model_file):
    """Time every pipeline stage per image on test images → (model-only latency, pipeline dict)."""
    images = split_images(domain, "test")[:WARMUP_IMAGES + n_images]
    is_pcb = DATASETS[domain]["grayscale"]
    names = model.names
    tmp = Path(tempfile.mkdtemp())
    times = {key: [] for key in ("preprocessing", "inference", "serialisation", "annotated_image")}
    model_only, pre, inf, post, items = [], [], [], [], []

    for i, path in enumerate(images):
        # Same steps as module1/predict_batch_images.py
        t0 = time.perf_counter()
        img = cv2.imread(str(path))
        img_for_model = (cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
                         if is_pcb else img)
        t1 = time.perf_counter()
        result = model.predict(img_for_model, conf=0.25, save=False, verbose=False)[0]
        t2 = time.perf_counter()
        detections = [{"class": names[int(b.cls)], "confidence": round(float(b.conf), 4),
                       "bbox_xyxy": [round(v, 1) for v in b.xyxy[0].tolist()]} for b in result.boxes]
        height, width = img.shape[:2]
        record = {"filename": path.name, "image_path": str(path.resolve()), "image_width": width,
                  "image_height": height, "model": model_file, "conf_threshold": 0.25,
                  "timestamp": datetime.now().isoformat(), "detections": detections}
        (tmp / f"{path.stem}.json").write_text(json.dumps(record))
        t3 = time.perf_counter()
        out_path = tmp / f"{path.stem}_detected{path.suffix}"
        cv2.imwrite(str(out_path), result.plot(img=img))
        t4 = time.perf_counter()
        if i < WARMUP_IMAGES:
            continue  # first predictions include model loading / kernel compilation

        speed = result.speed  # Ultralytics' own split of predict(), ms
        times["preprocessing"].append((t1 - t0) * 1000 + speed["preprocess"])
        times["inference"].append((t2 - t1) * 1000 - speed["preprocess"])
        times["serialisation"].append((t3 - t2) * 1000)
        times["annotated_image"].append((t4 - t3) * 1000)
        model_only.append((t2 - t0) * 1000)
        pre.append(speed["preprocess"])
        inf.append(speed["inference"])
        post.append(speed["postprocess"])
        items.append(record | {"output_path": str(out_path),
                               "processing_time_s": round(t4 - t0, 3)})

    times["label_studio_export"] = _time_label_studio_export(items, domain, tmp)
    pdf_s = _time_pdf(items, domain, tmp, model_file)

    device = str(model.predictor.device)
    median = statistics.median(model_only)
    latency = {
        "images": len(model_only), "device": device, "machine": _machine(device),
        "median_ms": round(median, 1), "p95_ms": round(_percentile(model_only, 0.95), 1),
        "images_per_s": round(1000 / median, 1),
        "preprocess_ms": round(statistics.median(pre), 1),
        "inference_ms": round(statistics.median(inf), 1),
        "postprocess_ms": round(statistics.median(post), 1),
    }

    stages = []
    for key, label, budget_s in STAGES:
        values = times[key]
        stages.append({
            "stage": label, "budget_s": budget_s, "measured": bool(values),
            "median_ms": round(statistics.median(values), 1) if values else None,
            "p95_ms": round(_percentile(values, 0.95), 1) if values else None,
            "passed": (_percentile(values, 0.95) / 1000 <= budget_s) if values else None,
        })
    annotated = times["annotated_image"]
    stages.append({"stage": "Save annotated image (no budget)", "budget_s": None, "measured": True,
                   "median_ms": round(statistics.median(annotated), 1),
                   "p95_ms": round(_percentile(annotated, 0.95), 1), "passed": None})

    ls_measured = bool(times["label_studio_export"])
    keys = ["preprocessing", "inference", "serialisation", "annotated_image"] + (
        ["label_studio_export"] if ls_measured else [])
    totals = [sum(times[k][i] for k in keys) for i in range(len(model_only))]
    pipeline = {
        "images": len(totals),
        "stages": stages,
        "total_median_ms": round(statistics.median(totals), 1),
        "total_p95_ms": round(_percentile(totals, 0.95), 1),
        "total_budget_s": TOTAL_BUDGET_S,
        "complete": ls_measured,
        "passed": (_percentile(totals, 0.95) / 1000 <= TOTAL_BUDGET_S) if ls_measured else None,
        "pdf_report_s": pdf_s,
        "pdf_report_images": len(items) if pdf_s is not None else None,
    }
    return latency, pipeline


def _label_studio_online():
    import os
    env = ROOT / "module2" / ".env"
    url = "http://localhost:8080"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("LS_URL="):
                url = line.split("=", 1)[1].strip()
    try:
        with urllib.request.urlopen(f"{os.environ.get('LS_URL', url)}/health", timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def _time_label_studio_export(items, domain, tmp):
    """Per-image Label Studio import times (ms) via module2/benchmark_ls_export.py, or [] if unavailable."""
    if not LS_PYTHON.exists() or not _label_studio_online():
        print("  ! Label Studio not running — export stage not measured (start it with ./start_all.sh)")
        return []
    items_file = tmp / "ls_items.json"
    items_file.write_text(json.dumps(items))
    proc = subprocess.run([str(LS_PYTHON), "module2/benchmark_ls_export.py", "--items", str(items_file),
                           "--domain", domain], cwd=ROOT, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        print("  ! Label Studio export benchmark failed:\n" + (proc.stdout + proc.stderr)[-1500:])
        return []
    return json.loads(proc.stdout.strip().splitlines()[-1])["times_ms"]


def _time_pdf(items, domain, tmp, model_file):
    """Seconds to generate Module 1's PDF report for the benchmark images."""
    from generate_report import generate_report
    t0 = time.perf_counter()
    generate_report(items, DATASETS[domain]["root"] / "test" / "images", tmp / "pdf", model_name=model_file)
    return round(time.perf_counter() - t0, 2)


def suggest_threshold(model, domain, device=None):
    """Confidence with the best mean F1 over classes on the validation split (minus the pool)."""
    spec = DATASETS[domain]
    pool = load_pool(domain)
    val = [p for p in split_images(domain, "valid") if base_name(p.name) not in pool]
    tmp = Path(tempfile.mkdtemp())
    (tmp / "val.txt").write_text("\n".join(str(p) for p in val) + "\n")
    (tmp / "data.yaml").write_text(
        f"train: {tmp / 'val.txt'}\nval: {tmp / 'val.txt'}\nnc: {len(spec['names'])}\n"
        f"names: {spec['names']}\n")
    res = model.val(data=str(tmp / "data.yaml"), split="val", batch=16, plots=False, verbose=False,
                    project=str(tmp), name="val", device=device)
    box = res.box
    f1 = box.f1_curve.mean(0)      # mean over classes, one value per confidence in box.px
    best = int(f1.argmax())
    conf = float(box.px[best])
    return {
        "conf": round(conf, 3),
        "conf_slider": round(min(max(round(conf / 0.05) * 0.05, 0.05), 1.0), 2),
        "f1": round(float(f1[best]), 4),
        "precision": round(float(box.p_curve.mean(0)[best]), 4),
        "recall": round(float(box.r_curve.mean(0)[best]), 4),
        "val_images": len(val),
        "pool_excluded": len(pool),
    }


def benchmark(domain, model_file=None, n_images=50):
    from ultralytics import YOLO
    registry = load_registry()
    entry = registry[domain]
    model_file = model_file or entry["current"]
    version = next((v for v in entry["versions"] if v["file"] == model_file), None)
    if version is None:
        raise SystemExit(f"{model_file} is not a registered {domain} version "
                         f"({[v['file'] for v in entry['versions']]})")
    model = YOLO(str(MODELS_DIR / model_file))

    print(f"[{domain}] {model_file}: pipeline latency on {n_images} test images (+{WARMUP_IMAGES} warm-up) …")
    latency, pipeline = benchmark_pipeline(model, domain, n_images, model_file)
    print(f"  model only: {latency['median_ms']} ms/image median on {latency['machine']}")
    for st in pipeline["stages"]:
        verdict = "-" if st["passed"] is None else ("PASS" if st["passed"] else "FAIL")
        budget = f"≤ {st['budget_s']} s" if st["budget_s"] else "no budget"
        measured = (f"median {st['median_ms']} ms, p95 {st['p95_ms']} ms" if st["measured"]
                    else "not measured")
        print(f"    {st['stage']:34s} {budget:10s} {measured:38s} {verdict}")
    total = (f"median {pipeline['total_median_ms']} ms, p95 {pipeline['total_p95_ms']} ms")
    verdict = ("PASS" if pipeline["passed"] else "FAIL") if pipeline["complete"] else "INCOMPLETE (no LS export)"
    print(f"    {'TOTAL per image':34s} ≤ {TOTAL_BUDGET_S} s    {total:38s} {verdict}")
    print(f"    PDF report for {pipeline['pdf_report_images']} images: {pipeline['pdf_report_s']} s (no budget)")
    print("  suggested threshold from the validation split …")
    threshold = suggest_threshold(model, domain)
    print(f"  best F1 {threshold['f1']} at conf {threshold['conf']} (slider {threshold['conf_slider']}): "
          f"precision {threshold['precision']}, recall {threshold['recall']}")

    version["benchmark"] = {"measured_at": datetime.now().isoformat(timespec="seconds"),
                            "latency": latency, "pipeline": pipeline, "threshold": threshold}
    save_registry(registry)
    print("  saved to module1/models/registry.json")
    return version["benchmark"]


def main():
    parser = argparse.ArgumentParser(description="End-to-end latency benchmark (FYP1 NFR) + suggested confidence threshold.")
    parser.add_argument("--domain", choices=[*DATASETS, "all"], required=True)
    parser.add_argument("--model", default=None, help="Model file in module1/models (default: current version)")
    parser.add_argument("--images", type=int, default=50, help="Timed test images (default 50)")
    args = parser.parse_args()
    for domain in (list(DATASETS) if args.domain == "all" else [args.domain]):
        benchmark(domain, args.model, args.images)


if __name__ == "__main__":
    main()
