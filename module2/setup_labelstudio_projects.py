import argparse
import os
from pathlib import Path

from label_studio_sdk import LabelStudio

from dataset_config import DATASETS, input_dir

MODULE2_DIR = Path(__file__).resolve().parent
REPO_ROOT = MODULE2_DIR.parent
CONFIG_DIR = MODULE2_DIR / "labelstudio"

# One Label Studio project per model domain; class names must match the YOLO model's names exactly
PROJECTS = {
    "pcb": {
        "title": DATASETS["pcb"]["ls_title"],
        "description": "HITL review of low-confidence PCB detections (pcb_best.pt)",
        "label_config": CONFIG_DIR / "pcb_label_config.xml",
        "sample_dir": input_dir("pcb"),
    },
    "steel": {
        "title": DATASETS["steel"]["ls_title"],
        "description": "HITL review of low-confidence steel surface detections (steel_best.pt)",
        "label_config": CONFIG_DIR / "steel_label_config.xml",
        "sample_dir": input_dir("steel"),
    },
}


def load_env(env_path):
    """Read KEY=VALUE pairs from module2/.env (created by start_labelstudio.sh)."""
    if not env_path.exists():
        raise SystemExit(f"{env_path} not found — run module2/start_labelstudio.sh first.")
    for line in env_path.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def get_or_create_project(client, spec):
    existing = {p.title: p for p in client.projects.list()}
    if spec["title"] in existing:
        project = existing[spec["title"]]
        print(f"  exists   : {spec['title']} (id={project.id})")
        return project

    project = client.projects.create(
        title=spec["title"],
        description=spec["description"],
        label_config=spec["label_config"].read_text(),
    )
    print(f"  created  : {spec['title']} (id={project.id})")
    return project


def link_sample_images(client, project, sample_dir):
    """Attach a local folder as import storage and sync it, so each image becomes a task."""
    if any(s.path == str(sample_dir) for s in client.import_storage.local.list(project=project.id)):
        print(f"  storage  : already linked → {sample_dir.relative_to(REPO_ROOT)}")
        return

    storage = client.import_storage.local.create(
        project=project.id,
        title=f"{sample_dir.name} sample images",
        path=str(sample_dir),
        regex_filter=r".*\.(jpe?g|png|bmp)$",
        use_blob_urls=True,
    )
    client.import_storage.local.sync(id=storage.id)
    print(f"  storage  : linked + synced → {sample_dir.relative_to(REPO_ROOT)}")


def main():
    parser = argparse.ArgumentParser(description="Create the Module 2 Label Studio projects (PCB + steel)")
    parser.add_argument(
        "--link-samples",
        action="store_true",
        help="Also import module1/input_images/<domain> as tasks for manual labelling practice",
    )
    args = parser.parse_args()

    load_env(MODULE2_DIR / ".env")
    client = LabelStudio(base_url=os.environ["LS_URL"], api_key=os.environ["LS_API_TOKEN"])

    for domain, spec in PROJECTS.items():
        print(f"\n[{domain}]")
        project = get_or_create_project(client, spec)
        if args.link_samples:
            link_sample_images(client, project, spec["sample_dir"])

    print(f"\nDone. Open {os.environ['LS_URL']} to review.\n")


if __name__ == "__main__":
    main()
