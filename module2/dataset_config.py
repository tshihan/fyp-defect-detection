"""Shared paths and settings for the production pool and retraining (Phase 6).

Stdlib-only so it can be imported from either virtualenv.
"""
from pathlib import Path

MODULE2_DIR = Path(__file__).resolve().parent
REPO_ROOT = MODULE2_DIR.parent
MODELS_DIR = REPO_ROOT / "module1" / "models"
INPUT_IMAGES_DIR = REPO_ROOT / "module1" / "input_images"
CORRECTIONS_DIR = MODULE2_DIR / "corrections"
POOL_LISTS_DIR = MODULE2_DIR / "production_pool"
RETRAIN_RUNS_DIR = MODULE2_DIR / "retrain_runs"
REGISTRY_PATH = MODELS_DIR / "registry.json"

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}

# Roboflow exports (downloaded into datasets/, gitignored).
# The production pool is drawn from `pool_split` (option B: valid — the v1 models never trained on it).
# To switch to option A, set pool_split="train" and retrain a v1 baseline without the pool images.
DATASETS = {
    "pcb": {
        "root": REPO_ROOT / "datasets" / "DeepPCB.v1-raw.yolov11",
        "names": ["copper", "mousebite", "open", "pin-hole", "short", "spur"],
        "v1_model": "pcb_best.pt",
        "pool_split": "valid",
        "pool_size": 50,
    },
    "steel": {
        "root": REPO_ROOT / "datasets" / "neu-steel-defect-dataset.v1i.yolov11",
        "names": ["crazing", "inclusion", "patches", "pitted_surface", "rolled-in_scale", "scratches"],
        "v1_model": "steel_best.pt",
        "pool_split": "valid",
        "pool_size": 100,
    },
}
POOL_SEED = 42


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
        raise SystemExit(f"Dataset split not found: {folder}\nDownload the Roboflow dataset into datasets/ first.")
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT)


def pool_list_path(domain):
    return POOL_LISTS_DIR / f"{domain}.txt"


def pool_input_dir(domain):
    """Where Module 1 reads the pool images from, like any other batch of production images."""
    return INPUT_IMAGES_DIR / f"{domain}_pool"


def load_pool(domain):
    """Base names of the production pool images, or an empty set if no pool was created."""
    path = pool_list_path(domain)
    if not path.exists():
        return set()
    return {base_name(line) for line in path.read_text().split() if line}
