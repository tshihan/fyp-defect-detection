# Automated Annotation and Continuous Learning Pipeline for Industrial Defect Detection

A Final Year Project for inspecting printed circuit boards (PCBs) and steel surfaces. YOLO11 detects defects, reviewers verify and correct selected predictions in Label Studio, and the app uses collected corrections to fine-tune and evaluate the active model. The web app uses React, TypeScript, and Vite with a FastAPI backend.

| Module | What you can do |
| --- | --- |
| 1. Inspection | Run batch inference on uploads or local images, view pass/defect results and bounding boxes, generate an inspection PDF, and simulate a conveyor. |
| 2. Human review and retraining | Queue uncertain detections, spot checks, and manually selected images. Review model predictions in Label Studio, collect corrections, and compare fine-tuning runs with and without reviewer corrections. |
| 3. Audit and reporting | Browse inspection history, compare model and reviewer boxes, view model scores and recorded benchmarks, and export an audit PDF or CSV/JSON tables. |

## Quickstart

Run the commands from the repository root. Use Python 3.12, Node.js 24, and pnpm. The commands below use [uv](https://docs.astral.sh/uv/) and keep the app and Label Studio in separate virtual environments.

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.txt
uv venv .venv-labelstudio --python 3.12
uv pip install --python .venv-labelstudio/bin/python label-studio label-studio-sdk
pnpm -C frontend install --frozen-lockfile
```

Place your trained checkpoints in `data/models/`. The checked-in [model registry](data/models/registry.json) selects the active checkpoint for each product. The weight files and images are stored locally and are excluded from Git.

| Product | Training dataset | Baseline checkpoint | Active in the checked-in registry |
| --- | --- | --- | --- |
| PCB | [DeepPCB](backend/notebooks/deepPCB_yolov11_training.ipynb) | `pcb_best.pt` | `pcb_best.pt` |
| Steel Surface | [NEU-DET](backend/notebooks/steel_defect_yolov11_training.ipynb) | `steel_best.pt` | `steel_v2.pt` |

For a baseline-only Steel setup, set `steel.current` to `steel_best.pt` in your local registry. Upload images from **Inspect** or place images in `data/input_images/pcb/` or `data/input_images/steel/` for folder-based inspection and the conveyor demo.

```bash
./start_all.sh
```

- **Web app.** [http://localhost:5173](http://localhost:5173), with frontend and backend live reload. Vite rebuilds its dependency cache on startup. Refresh any open app tabs after restarting.
- **API docs.** [http://localhost:8000/docs](http://localhost:8000/docs).
- **Label Studio.** [http://localhost:8080](http://localhost:8080). The first launch creates login credentials in `data/.env`. Startup logs are in `data/labelstudio/labelstudio.log`.

To enable human review, create the PCB and Steel review projects once while Label Studio is running. Run this in a second terminal from the repository root.

```bash
.venv-labelstudio/bin/python -m backend.review.setup_labelstudio_projects
```

For a built demo, use `./start_all.sh --demo` and open [http://localhost:8000](http://localhost:8000). FastAPI serves the frontend build, and the launcher starts Label Studio alongside it.

## Inspect, review, and collect

1. In **Inspect**, choose a product and upload images or select an input folder. Open the run to see pass/defect results, inspect individual boxes, or build an inspection PDF. Choose **Choose images for review** or **Choose a spot check** to review the run.
2. In **Review queue**, check the suggested images. You can adjust the doubtful confidence range and spot-check rate, add images manually, and exclude suggestions. The queue uses boxes recorded during inspection. If you need a lower review threshold than the run used, rerun the inspection at that lower confidence.
3. Choose **Send & open in Label Studio** to open the first available review task in a new tab, or **Send only** to queue the images. In Label Studio, verify the suggested boxes, add or correct boxes as needed, and submit the annotation.
4. Return to the **Review inbox**, open the inspection, and collect its new corrections. The app also collects edits to previously collected annotations. **Human review record** shows the original and final boxes with reviewer names and timestamps.
5. Use **Inspection history** to reopen past runs, **AI quality** to see model scores and recorded benchmarks, and **Reports** to generate an audit PDF or download the CSV/JSON tables.

## Retrain and compare

For retraining and the reproducible production-pool demo, place the version 1 Roboflow YOLO11 exports in the folders below. Each export should have `train/`, `valid/`, and `test/` splits with images and labels. The linked notebooks above identify the dataset versions.

| Product | Dataset folder |
| --- | --- |
| PCB | `data/datasets/DeepPCB.v1-raw.yolov11/` |
| Steel Surface | `data/datasets/neu-steel-defect-dataset.v1i.yolov11/` |

Build the production-pool image folders from the checked-in lists. Pass `--domain pcb` or `--domain steel` if you set up only one product.

```bash
.venv/bin/python -m backend.review.make_production_pool
```

Inspect and review images from `pcb_pool` or `steel_pool` to produce corrections for the demo. The pool comes from the original validation split and is held out of retraining validation. Corrections from the test split and from the remaining validation images are excluded from training.

Open **Retrain** to check readiness and see training progress. **Run comparison** fine-tunes the current model without reviewer corrections and records a control result. Use the same base checkpoint and epoch count for the comparison and the correction-based run. **Retrain** requires new eligible corrections. It compares the new model with the active one on the fixed test split and activates the new checkpoint if all promotion checks pass. The registry records model versions and training outcomes.

### Optional Lightning AI Studio GPU

Training runs locally by default. To use a Lightning AI Studio for both **Retrain** and **Run comparison**:

1. Start the Studio on a GPU. Put its SSH host alias or `user@host` in `data/lightning-ssh-host`. Check the connection with `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes your-ssh-host true`, replacing `your-ssh-host` with your destination.
2. In the Studio terminal, create the training environment.

   ```bash
   mkdir -p ~/fyp-retraining
   cd ~/fyp-retraining
   python -m venv --system-site-packages .venv
   .venv/bin/python -m pip install ultralytics==8.4.60
   ```

The app uploads the training files for the selected product, streams progress, and downloads the completed checkpoint and metrics. The Studio log is at `~/fyp-retraining/jobs/<job>/training.log`. If the Studio cannot be reached or prepared before training begins, the job runs locally. Remove `data/lightning-ssh-host` to always train locally.

To let the app start a sleeping Studio, install the Lightning CLI locally and run `lightning login`. The app looks for `lightning` on `PATH` or at `data/lightning-cli/lightning`. Create `data/lightning-studio.json` with your Studio settings.

```json
{"teamspace": "my-teamspace", "studio": "my-studio", "machine": "T4"}
```

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/inference/`, `backend/review/`, `backend/audit/` | Inference and benchmarking, Label Studio integration and retraining, audit reports and exports |
| `backend/routers/`, `backend/services/`, `backend/schemas/` | FastAPI endpoints, workflow logic, and API schemas |
| `backend/dataset_config.py`, `backend/notebooks/` | Product settings, class lists, dataset paths, and baseline training notebooks |
| `frontend/` | React app, generated API types, and Playwright smoke tests |
| `data/` | Model registry and pool lists, plus local datasets, images, checkpoints, Label Studio state, corrections, training runs, and reports |
| `scripts/` | Label Studio launcher, checks, and API type generation |
