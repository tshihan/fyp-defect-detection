# Automated Annotation and Continuous Learning Pipeline for Industrial Defect Detection

Final Year Project — end-to-end pipeline that combines YOLO-based defect detection, human-in-the-loop annotation, active learning, and incremental model retraining for industrial surface inspection.

---

## Project Status

| Module | Description | Status |
|--------|-------------|--------|
| **Module 1** | Automated inference — batch prediction, conveyor simulation, PDF reporting | ✅ Complete |
| **Module 2** | Human-in-the-loop correction — Label Studio annotation workflow | 🚧 Not started |
| **Module 3** | Report generation — audit reports, detection logs, performance summaries | 🚧 Not started |

---

## Module 1 — What's Implemented

### Models
Two trained YOLO models are included:

| Model | File | Dataset | Defect Classes |
|-------|------|---------|----------------|
| PCB | `data/models/pcb_best.pt` | PCB defect dataset | missing hole, mouse bite, open circuit, short, spur, spurious copper |
| Steel Surface | `data/models/steel_best.pt` | NEU surface defect dataset | crazing, inclusion, patches, pitted surface, rolled-in scale, scratches |

### Scripts (`backend/inference/`)

| Script | What it does |
|--------|-------------|
| `predict_single_image.py` | Run inference on a single image |
| `predict_batch_images.py` | Run inference on a folder of images, save annotated outputs + `results.json` |
| `simulate_conveyor.py` | OpenCV window simulation of a real-time conveyor belt inspection line |
| `run_inference_pipeline.py` | End-to-end: batch inference → PDF audit report in one command |
| `generate_report.py` | Generate a PDF report from an existing `results.json` |

### Web app (`backend/` + `frontend/`)
A FastAPI backend and a React frontend, one page per task (left navigation, product / folder / confidence in a top bar and in the URL):

- **Inspect** — upload images or pick an input folder, run the detector, see pass / defect per image, open any image with its boxes, build a PDF report. Every run has its own link (`/inspect/runs/<run>`)
- **Conveyor demo** — images stream through the detector one at a time with adjustable speed
- **Review queue / Review progress / Retrain** — send doubtful detections to Label Studio, collect the corrections, retrain and compare (Module 2)
- **AI quality / Inspection history / Human review record / Reports** — model scores, every inspection and human review on record, audit PDF and table exports (Module 3)

---

## What's Not Yet Implemented

### Module 2 — Human-in-the-Loop Correction
- Label Studio integration for routing low-confidence / flagged detections to human annotators
- Expert review queue and annotation task management
- Corrected annotation export back into the training pipeline

### Module 3 — Report Generation
- Automated audit reports covering detection logs and bounding box exports
- Model performance summaries and version comparisons
- Annotator IDs and review timestamps

---

## Setup

### Prerequisites
- Python 3.10+
- [`uv`](https://github.com/astral-sh/uv) (recommended) or `pip`

### Install Dependencies

```bash
# Using uv (recommended)
uv pip install -r requirements.txt

# Or using pip
pip install -r requirements.txt
```

### Run the web app

```bash
./start_all.sh
```

This starts Label Studio, the API, and the Vite development server at [http://localhost:5173](http://localhost:5173). Frontend edits update automatically, and backend Python changes trigger an API reload. The backend must run from `.venv` (retraining reuses its Python). Vite rebuilds its dependency cache on each startup; refresh any open app tabs after restarting the services.

**Development** — start all services with live reload:

```bash
pnpm -C frontend install --frozen-lockfile  # once, or after dependencies change
./start_all.sh
```

For a built, single-server demo, run `./start_all.sh --demo` and open [http://localhost:8000](http://localhost:8000). That mode builds the frontend when needed and does not provide frontend hot reload.

**Checks**

```bash
scripts/check.sh        # ruff, pytest (services + API), generated API types, tsc, oxlint
pnpm -C frontend e2e    # builds the frontend, then Playwright smoke tests against the real backend and models
scripts/gen_api.sh      # regenerate frontend/src/api/schema.d.ts after changing the API
```

---

## CLI Usage (Module 1)

Run every command from the repository root, with the main virtual environment (`.venv`). The scripts are
modules of the `backend` package, so they are started with `python -m`:

### Single Image Prediction
```bash
python -m backend.inference.predict_single_image --model data/models/pcb_best.pt --image data/input_images/pcb/<image>.jpg --conf 0.5
```

### Batch Prediction
```bash
# PCB
python -m backend.inference.predict_batch_images --model data/models/pcb_best.pt --input data/input_images/pcb --conf 0.5

# Steel
python -m backend.inference.predict_batch_images --model data/models/steel_best.pt --input data/input_images/steel --conf 0.5
```

### Conveyor Simulation
```bash
python -m backend.inference.simulate_conveyor --model data/models/pcb_best.pt --input data/input_images/pcb --conf 0.5 --fps 2
```

Window controls: `space` pause/resume · `s` save frame · `q` quit

### Full Inference Pipeline
```bash
# PCB
python -m backend.inference.run_inference_pipeline --model data/models/pcb_best.pt --input data/input_images/pcb --conf 0.5

# Steel
python -m backend.inference.run_inference_pipeline --model data/models/steel_best.pt --input data/input_images/steel --conf 0.5
```

Outputs are saved to `data/output_images/<timestamp>/` and `data/inspection_reports/`.

---

## Project Structure

```
fyp-defect-detection/
├── backend/                         # Everything Python
│   ├── main.py, settings.py         # FastAPI app and paths
│   ├── routers/ schemas/ services/  # The web API; services compute every number and sentence
│   ├── jobs.py, model_cache.py, retrain_job.py
│   ├── dataset_config.py            # Per-product settings and data paths, shared by everything
│   ├── inference/                   # Module 1: predict, conveyor simulation, benchmark, PDF report, COMMANDS.md
│   ├── review/                      # Module 2: review queue, Label Studio export/import, retrain, production pool
│   ├── audit/                       # Module 3: audit tables, CSV/JSON export, audit PDF
│   ├── notebooks/                   # YOLO training notebooks (run on Lightning AI)
│   └── tests/                       # pytest: services + API
├── frontend/                        # React + TypeScript (Vite, Tailwind, shadcn/ui), Playwright tests in e2e/
├── data/                            # Everything generated or downloaded; ignored by git except two small files
│   ├── models/                      # pcb_best.pt, steel_best.pt, steel_v2.pt, registry.json (tracked)
│   ├── input_images/                # pcb/ steel/ + the production pools and uploads
│   ├── output_images/               # One folder per inspection run: annotated images + results.json
│   ├── inspection_reports/          # Inspection PDFs
│   ├── corrections/                 # Reviewed images and labels collected from Label Studio
│   ├── production_pool/             # The fixed pool lists (tracked)
│   ├── retrain_runs/                # Training runs and the background job log
│   ├── audit_reports/ audit_exports/
│   ├── labelstudio/                 # Label Studio's own database and media
│   ├── datasets/                    # Roboflow training datasets
│   └── .env                         # Label Studio URL, login, API token (created on first start)
├── scripts/                         # check.sh, gen_api.sh, start_labelstudio.sh
├── start_all.sh                     # Label Studio + web app on :8000
└── requirements.txt                 # Project dependencies
```
