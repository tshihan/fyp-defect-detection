"""Set aside a fixed "production pool" of images the v1 model has never trained on (Phase 6).

The pool stands in for new images from the production line: run them through the inspection step,
review them in Label Studio, and the corrections become new training data. The pool is
removed from the validation set at retraining time, so it is never used for model selection.

The list of chosen images is saved to data/production_pool/<domain>.txt (commit it, so the
experiment is reproducible) and the images are copied to data/input_images/<domain>_pool/.
Running the script again reuses the saved list unless --resample is given.
"""
import argparse
import random
import shutil

from backend.dataset_config import (
    DATASETS,
    POOL_SEED,
    base_name,
    pool_input_dir,
    pool_list_path,
    split_images,
)


def make_pool(domain, resample=False):
    spec = DATASETS[domain]
    images = split_images(domain, spec["pool_split"])
    by_name = {p.name: p for p in images}
    list_path = pool_list_path(domain)

    if list_path.exists() and not resample:
        chosen = list_path.read_text().split()
        missing = [n for n in chosen if n not in by_name]
        if missing:
            raise SystemExit(f"[{domain}] {len(missing)} pooled image(s) not found in "
                             f"{spec['pool_split']}/ (e.g. {missing[0]}). Re-download the same "
                             f"dataset version, or use --resample.")
        print(f"  [{domain}] reusing existing pool list ({len(chosen)} images)")
    else:
        if spec["pool_size"] >= len(images):
            raise SystemExit(f"[{domain}] pool_size {spec['pool_size']} must be smaller than "
                             f"the {len(images)} images in {spec['pool_split']}/")
        chosen = sorted(p.name for p in random.Random(POOL_SEED).sample(images, spec["pool_size"]))
        list_path.parent.mkdir(parents=True, exist_ok=True)
        list_path.write_text("\n".join(chosen) + "\n")
        print(f"  [{domain}] sampled {len(chosen)} of {len(images)} {spec['pool_split']} images "
              f"(seed {POOL_SEED}) → {list_path.relative_to(list_path.parents[2])}")

    out_dir = pool_input_dir(domain)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for name in chosen:
        shutil.copy2(by_name[name], out_dir / name)

    remaining = len(images) - len(chosen)
    print(f"           images copied → {out_dir.relative_to(out_dir.parents[2])}/")
    print(f"           {spec['pool_split']} split for retraining: {remaining} images "
          f"(was {len(images)}); {len({base_name(n) for n in chosen})} unique pool images")


def main():
    parser = argparse.ArgumentParser(description="Create the production pool of unseen images for Phase 6.")
    parser.add_argument("--domain", choices=[*DATASETS, "all"], default="all")
    parser.add_argument("--resample", action="store_true",
                        help="Draw a new random pool, replacing the saved list")
    args = parser.parse_args()
    for domain in (list(DATASETS) if args.domain == "all" else [args.domain]):
        make_pool(domain, args.resample)


if __name__ == "__main__":
    main()
