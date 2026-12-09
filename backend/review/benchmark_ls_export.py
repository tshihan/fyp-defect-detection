"""Time the Label Studio export step per image, for the end-to-end latency benchmark (NFR ≤ 5 s/image).

Called by backend/inference/benchmark_model.py (runs in .venv-labelstudio, which has the SDK). For each image it
builds the same task as export_to_labelstudio.py (image + model boxes as pre-annotations) and times
the import API call until Label Studio confirms it. Tasks go into a TEMPORARY project that is
deleted afterwards, so the real review projects are untouched.

Input: a JSON list of inference result items (image_path, image_width/height, model, detections).
Output (stdout, last line): {"times_ms": [...], "project_deleted": true}
"""
import argparse
import json
import os
import time
from datetime import datetime

from backend.dataset_config import ENV_FILE
from backend.review.export_to_labelstudio import build_task
from backend.review.setup_labelstudio_projects import PROJECTS, load_env


def main():
    parser = argparse.ArgumentParser(description="Time Label Studio task import per image.")
    parser.add_argument("--items", required=True, help="JSON file with inference result items")
    parser.add_argument("--domain", choices=list(PROJECTS), required=True)
    args = parser.parse_args()

    with open(args.items) as f:
        items = json.load(f)
    load_env(ENV_FILE)
    from label_studio_sdk import LabelStudio
    client = LabelStudio(base_url=os.environ["LS_URL"], api_key=os.environ["LS_API_TOKEN"])

    project = client.projects.create(
        title=f"Latency benchmark (temporary) {datetime.now():%Y-%m-%d %H:%M:%S}",
        label_config=PROJECTS[args.domain]["label_config"].read_text(),
    )
    times, deleted = [], False
    try:
        for item in items:
            confidences = [d["confidence"] for d in item["detections"]]
            task = build_task(item | {"reasons": ["latency_benchmark"],
                                      "min_confidence": min(confidences, default=None)},
                              "latency-benchmark")
            t0 = time.perf_counter()
            client.projects.import_tasks(id=project.id, request=[task])
            times.append(round((time.perf_counter() - t0) * 1000, 1))
    finally:
        client.projects.delete(id=project.id)
        deleted = True
    print(json.dumps({"times_ms": times, "project_deleted": deleted}))


if __name__ == "__main__":
    main()
