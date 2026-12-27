"""Shared paths and per-domain settings (PCB / steel) for the whole pipeline: inference, review, audit.

The one place that knows where data lives, what each domain is called, which classes it has, how its
images are preprocessed and which model is current. Stdlib-only so it can be imported from either virtualenv.
"""
import json
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent

# Everything generated or downloaded lives under data/ (git-ignored; see data/.gitignore).
DATA_DIR = REPO_ROOT / "data"
MODELS_DIR = DATA_DIR / "models"
INPUT_IMAGES_DIR = DATA_DIR / "input_images"
OUTPUT_DIR = DATA_DIR / "output_images"  # one folder per inspection run
INSPECTION_REPORTS_DIR = DATA_DIR / "inspection_reports"
CORRECTIONS_DIR = DATA_DIR / "corrections"
POOL_LISTS_DIR = DATA_DIR / "production_pool"
RETRAIN_RUNS_DIR = DATA_DIR / "retrain_runs"
AUDIT_REPORTS_DIR = DATA_DIR / "audit_reports"
AUDIT_EXPORTS_DIR = DATA_DIR / "audit_exports"
DATASETS_DIR = DATA_DIR / "datasets"  # Roboflow exports
LABELSTUDIO_DIR = DATA_DIR / "labelstudio"  # Label Studio's own data directory
ENV_FILE = DATA_DIR / ".env"  # Label Studio URL, login and API token (created by scripts/start_labelstudio.sh)
REGISTRY_PATH = MODELS_DIR / "registry.json"

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}

# Roboflow exports (downloaded into data/datasets/).
# The production pool is drawn from `pool_split` (option B: valid — the v1 models never trained on it).
# To switch to option A, set pool_split="train" and retrain a v1 baseline without the pool images.
#   label     — name shown in the UI          short    — name used in report file names
#   ls_title  — Label Studio project title    grayscale — PCB models were trained on grayscale images
DATASETS = {
    "pcb": {
        "label": "PCB",
        "short": "PCB",
        "ls_title": "PCB Defect Review",
        "grayscale": True,
        "root": DATASETS_DIR / "DeepPCB.v1-raw.yolov11",
        "names": ["copper", "mousebite", "open", "pin-hole", "short", "spur"],
        "v1_model": "pcb_best.pt",
        "pool_split": "valid",
        "pool_size": 50,
    },
    "steel": {
        "label": "Steel Surface",
        "short": "Steel",
        "ls_title": "Steel Defect Review",
        "grayscale": False,
        "root": DATASETS_DIR / "neu-steel-defect-dataset.v1i.yolov11",
        "names": ["crazing", "inclusion", "patches", "pitted_surface", "rolled-in_scale", "scratches"],
        "v1_model": "steel_best.pt",
        "pool_split": "valid",
        "pool_size": 100,
    },
}
POOL_SEED = 42


def parse_data_timestamp(run_id: str) -> datetime | None:
    """Parse the timestamp shared by legacy data folders and folders with a unique suffix."""
    stamp = "_".join(run_id.split("_", 2)[:2])
    try:
        return datetime.strptime(stamp, "%Y-%m-%d_%H%M%S")
    except ValueError:
        return None


def domain_of(model_name):
    """Domain of a model file name or path ("pcb_best.pt", ".../steel_v2.pt"), or None if unknown."""
    stem = Path(model_name or "").stem.lower()
    return next((d for d in DATASETS if d in stem), None)


def domain_by_label(label):
    """Domain for a UI label ("Steel Surface" -> "steel")."""
    return next(d for d, spec in DATASETS.items() if spec["label"] == label)


def needs_grayscale(model_name):
    """True if images must be converted to grayscale before this model sees them (PCB models)."""
    domain = domain_of(model_name)
    return bool(domain and DATASETS[domain]["grayscale"])


def input_dir(domain):
    """Default folder of production images for a domain (data/input_images/<domain>)."""
    return INPUT_IMAGES_DIR / domain


def current_model(domain):
    """Path of the domain's current model: the promoted one in registry.json, else the v1 model."""
    registry = json.loads(REGISTRY_PATH.read_text()) if REGISTRY_PATH.exists() else {}
    return MODELS_DIR / registry.get(domain, {}).get("current", DATASETS[domain]["v1_model"])


def collected_reviews(domain):
    """{Label Studio task id: set of review timestamps} already saved in any corrections export.
    A task whose current review timestamp is in here has nothing new to collect; if the reviewer
    edited it since, the timestamp differs and it is collected again."""
    collected = {}
    for manifest_path in CORRECTIONS_DIR.glob(f"*/{domain}/manifest.json"):
        for row in json.loads(manifest_path.read_text()):
            collected.setdefault(row["task_id"], set()).add(row["reviewed_at"])
    return collected


def base_name(filename):
    """Original image name without Roboflow's per-export suffix.

    Roboflow renames and re-encodes images on every download
    (`scratches_37_jpg.rf.<random>.jpg`), so neither the full filename nor a file hash
    identifies an image across downloads — the part before `.rf.` does.
    """
    name = Path(filename).name
    return name.split(".rf.")[0] if ".rf." in name else Path(name).stem


def split_images(domain, split):
    """Sorted image paths of one dataset split."""
    folder = DATASETS[domain]["root"] / split / "images"
    if not folder.is_dir():
        raise SystemExit(f"Dataset split not found: {folder}\nDownload the Roboflow dataset into data/datasets/ first.")
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT)


def pool_list_path(domain):
    return POOL_LISTS_DIR / f"{domain}.txt"


def pool_input_dir(domain):
    """Where the inference step reads the pool images from, like any other batch of production images."""
    return INPUT_IMAGES_DIR / f"{domain}_pool"


def load_pool(domain):
    """Base names of the production pool images, or an empty set if no pool was created."""
    path = pool_list_path(domain)
    if not path.exists():
        return set()
    return {base_name(line) for line in path.read_text().split() if line}
