# Module 2 Technical Documentation
## Human-in-the-Loop (HITL) Correction with Label Studio
### Final Year Project — Technical Reference (continuation of `PROJECT_DOCUMENTATION.md`)

> **Purpose of this document:** This file records the design and implementation progress of Module 2. It continues `PROJECT_DOCUMENTATION.md`, which covers Module 1 (YOLO inference, conveyor simulation, PDF reporting). Each phase is documented as it is completed, so this file can be used directly as source material for the FYP report.

---

## 1. Module 2 Overview

Module 1 predicts defects automatically, but some predictions are uncertain or wrong. Module 2 sends those cases to a human reviewer, who corrects them in **Label Studio**. The corrected labels are then fed back into model retraining. This is the "continuous learning" part of the project title.

### 1.1 End-to-End Flow

```
Module 1 inference (conf ≥ 0.25)
        │
        ▼
results.json ──► Flagging (select_for_review.py)
                    │
                    ├── confidence ≥ 0.6 ........ auto-accept (+ ~5% random spot-check → review)
                    ├── 0.25 ≤ confidence < 0.6 . send to review
                    └── manual flag from UI ..... send to review
                    │
                    ▼
        Label Studio project (image + model boxes as pre-annotations)
                    │
                    ▼
        Human reviewer confirms / fixes / adds / deletes boxes
                    │
                    ▼
        Export corrected labels (YOLO format) → merged dataset (e.g. pcb_v2)
                    │
                    ▼
        Retrain → evaluate on fixed test set → deploy only if mAP ≥ previous
```

### 1.2 Design Principles

- **Only uncertain images are reviewed.** Reviewing every image would defeat the purpose of automation. Images are routed to a human only when the model is unsure, when a user flags them, or when they're picked for a random quality-control check.
- **Images are reviewed whole, not box by box.** When an image is flagged, *all* of the model's predicted boxes are loaded as pre-annotations. The corrected label file then describes the whole image. Otherwise, defects left unlabelled would be learned as background during retraining.
- **Random spot-checks cover the confidence threshold's blind spot.** A confidence threshold cannot catch defects the model missed entirely (false negatives) or mistakes it made with high confidence. Sending a small random sample (~5%) of auto-accepted images for review measures how often those errors happen.
- **The test set never changes.** Corrected images only go into the training data. Every model version is evaluated on the same held-out test set, so versions can be compared fairly.

### 1.3 Phase Roadmap

| Phase | Description | Status |
|-------|-------------|--------|
| 1 | Label Studio setup: install, labelling configs, projects, sample tasks | ✅ Complete |
| 2 | Flagging script (`select_for_review.py`) + Module 1 confidence threshold change | ⏳ Next |
| 3 | Export flagged images to Label Studio with model predictions as pre-annotations | ⏳ Planned |
| 4 | Human review workflow in Label Studio | ⏳ Planned |
| 5 | Import corrections (YOLO export) and merge into a versioned dataset | ⏳ Planned |
| 6 | Retrain, evaluate against the fixed test set, version the model | ⏳ Planned |
| 7 | Streamlit "Review Queue" tab (optional) | ⏳ Planned |

---

## 2. Phase 1 — Label Studio Setup (Complete)

### 2.1 Goal

Set up a working local Label Studio instance with one labelling project per defect domain (PCB and steel). Each project's label set must match the class names of its trained YOLO model exactly, so that labels exported from Label Studio can be used for retraining without remapping.

### 2.2 Environment

| Item | Value |
|------|-------|
| Label Studio | 1.23.2 (Community edition) |
| Label Studio SDK | `label-studio-sdk` 2.1.2 |
| Python (Label Studio env) | 3.12.12 |
| Virtual environment | `.venv-labelstudio/` (separate from the main `.venv/`) |
| Database | SQLite, stored in `module2/labelstudio_data/` |
| Server address | `http://localhost:8080` (local machine only) |

**Why a separate virtual environment?** The main project environment runs Python 3.14, which Label Studio does not support yet. Label Studio also brings a large dependency tree (Django and others) that could conflict with the Ultralytics and Streamlit packages. Keeping it in its own environment avoids both problems. Python 3.12 is used for this environment. It was installed with `uv`:

```bash
uv venv .venv-labelstudio --python 3.12
VIRTUAL_ENV=.venv-labelstudio uv pip install label-studio label-studio-sdk
```

### 2.3 Files Added

```
module2/
├── .gitignore                       # Excludes labelstudio_data/ and .env from git
├── start_labelstudio.sh             # Starts the local Label Studio server
├── setup_labelstudio_projects.py    # Creates the PCB + steel projects via the SDK
└── labelstudio/
    ├── pcb_label_config.xml         # Labelling interface for PCB defects
    └── steel_label_config.xml       # Labelling interface for steel defects

(generated at runtime, not committed)
module2/.env                         # Admin login + API token (random, per machine)
module2/labelstudio_data/            # Label Studio SQLite database and media
```

### 2.4 Labelling Configurations

Each project uses a bounding-box (`RectangleLabels`) interface. The class lists were read directly from the trained model files (`model.names`), so they match the YOLO class indices exactly:

| Index | PCB (`pcb_best.pt`) | Steel (`steel_best.pt`) |
|-------|---------------------|-------------------------|
| 0 | copper | crazing |
| 1 | mousebite | inclusion |
| 2 | open | patches |
| 3 | pin-hole | pitted_surface |
| 4 | short | rolled-in_scale |
| 5 | spur | scratches |

Example (`pcb_label_config.xml`):

```xml
<View>
  <Header value="PCB defect review — confirm, fix or add bounding boxes"/>
  <Image name="image" value="$image" zoom="true" zoomControl="true" rotateControl="false"/>
  <RectangleLabels name="label" toName="image" strokeWidth="2">
    <Label value="copper"    background="#E6194B"/>
    <Label value="mousebite" background="#3CB44B"/>
    <Label value="open"      background="#4363D8"/>
    <Label value="pin-hole"  background="#F58231"/>
    <Label value="short"     background="#911EB4"/>
    <Label value="spur"      background="#42D4F4"/>
  </RectangleLabels>
</View>
```

- **`name="image"` / `value="$image"`:** each task's data has an `image` field holding the image URL. Phase 3 will create tasks using this same field name.
- **`name="label"`:** Phase 3 uses this name (`from_name="label"`, `to_name="image"`) to attach the model's predicted boxes as pre-annotations.
- **Zoom enabled:** PCB defects such as pin-holes and mousebites are very small, so the reviewer needs to zoom in to place boxes accurately.
- **Rotation disabled:** YOLO uses axis-aligned boxes, so rotated boxes could not be exported to YOLO format.

### 2.5 `start_labelstudio.sh`

Starts Label Studio with fixed project settings, so every run behaves the same way:

| Setting | Value | Reason |
|---------|-------|--------|
| `--data-dir` | `module2/labelstudio_data` | Keeps the database inside the project rather than in `~/Library/Application Support` |
| `--internal-host` | `127.0.0.1` | Only reachable from this machine, not from the network |
| `--port` | `8080` | Label Studio's default port |
| `--username` / `--password` | from `module2/.env` | Creates the admin account automatically on first run |
| `--user-token` + `--enable-legacy-api-token` | from `module2/.env` | Gives the setup script a fixed API token |
| `LABEL_STUDIO_LOCAL_FILES_SERVING_ENABLED=true` | env var | Lets Label Studio show images straight from disk |
| `LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT` | repo root | Limits file serving to this repository only |

On first run, the script creates `module2/.env` with a **random** admin password and API token (generated with `openssl rand`). No credentials are hard-coded in the scripts, and `.env` is excluded from git.

**Serving images from disk:** with local-file serving, Label Studio displays images directly from `module1/input_images/...` instead of uploading copies into its database. This avoids duplicating the dataset. Labels also stay linked to the original files, which makes the YOLO export in Phase 5 simpler.

### 2.6 `setup_labelstudio_projects.py`

This script creates the two projects through the Label Studio SDK, so the setup can be reproduced on any machine with one command.

- Creates **"PCB Defect Review"** and **"Steel Defect Review"**, each with its labelling configuration.
- **Safe to run again:** projects that already exist (matched by title) are reused, not duplicated.
- **`--link-samples` (optional):** links `module1/input_images/pcb` and `module1/input_images/steel` to their projects as local storage, then syncs them, so each image becomes a task. This is for practising manual labelling. Later phases will add flagged images through the API instead.

### 2.7 How to Run

```bash
# Terminal 1 — start the server (keep running)
./module2/start_labelstudio.sh

# Terminal 2 — create the projects (first time only)
.venv-labelstudio/bin/python module2/setup_labelstudio_projects.py --link-samples
```

Then open `http://localhost:8080`. The login is `admin@fyp.local`, and the password is in `module2/.env` (`LS_PASSWORD`).

### 2.8 Verification Results

| Check | Result |
|-------|--------|
| Server health (`/health`) | ✅ 200 OK, ready about 15 s after starting |
| Projects created | ✅ PCB Defect Review (id=1), Steel Defect Review (id=2) |
| Setup script run a second time | ✅ Reports "exists" / "already linked", no duplicates |
| Sample tasks imported | ✅ 20 PCB tasks, 22 steel tasks |
| Task image URL format | `/data/local-files/?d=module1/input_images/pcb/<file>.jpg` |
| Image served correctly | ✅ 200 OK, `image/jpeg` |

### 2.9 Manual Labelling Practice (to do by hand)

The purpose of this step is to become familiar with the reviewer's experience before automating anything:

1. Open a project and click **Label All Tasks**.
2. Select a class (keyboard shortcuts 1–6), then drag a box around each defect.
3. Click **Submit**. Use **Skip** for unclear images.
4. After labelling a few images, go to **Export → YOLO** and check that:
   - `classes.txt` lists the classes in the same order as the table in Section 2.4, and
   - each `labels/*.txt` file has the format `class_id x_center y_center width height`, normalised to 0–1.

This step checks that Label Studio's YOLO export matches the format the training notebooks expect, before Phase 5 depends on it.

---

## 3. Notes for Next Phases

- **Module 1 confidence threshold (needed for Phase 2):** Module 1 currently runs inference with `--conf 0.5` by default, so YOLO discards boxes below 0.5 before they reach `results.json`. The review band (0.25–0.6) therefore needs inference to run at a lower threshold, about 0.25. Auto-accepting (≥ 0.6) then becomes a separate decision made in Module 2.
- **Image dimensions (needed for Phase 3):** Label Studio stores boxes as percentages of image width and height, but Module 1 saves `bbox_xyxy` in pixels. `results.json` will need to store each image's width and height.
- **Original image path (needed for Phase 3):** Module 2 tasks must point to the original input image. `results.json`'s `output_path` points to the annotated image, which already has boxes drawn on it, so it is not suitable.

---

*Last updated: 2026-10-27 — Phase 1 complete.*
