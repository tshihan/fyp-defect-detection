"""Run an app training job in a Lightning Studio and import its results."""
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from backend.dataset_config import (
    CORRECTIONS_DIR,
    DATASETS,
    MODELS_DIR,
    REGISTRY_PATH,
    REPO_ROOT,
    RETRAIN_RUNS_DIR,
    current_model,
    pool_list_path,
)
from backend.review.retrain import benchmark_promoted, load_registry

STUDIO_ROOT = "fyp-retraining"
STUDIO_PYTHON = "../../.venv/bin/python"
CONFIG = REGISTRY_PATH.parent.parent / "lightning-ssh-host"
STUDIO_CONFIG = CONFIG.with_name("lightning-studio.json")
CLI = CONFIG.parent / "lightning-cli" / "lightning"
NO_GPU = 42


def ssh_command(host, command):
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-o", "StrictHostKeyChecking=yes", "-o", "ServerAliveInterval=10",
            "-o", "ServerAliveCountMax=3", host, command]


def studio_gpu(host):
    probe = f"cd {STUDIO_ROOT} && " + shlex.join([
        ".venv/bin/python", "-c",
        f"import sys, torch, ultralytics; "
        f"sys.exit({NO_GPU}) if not torch.cuda.is_available() else print(torch.cuda.get_device_name(0))",
    ])

    def probe_gpu():
        return subprocess.check_output(ssh_command(host, probe), text=True, timeout=20).strip()

    try:
        return probe_gpu()
    except subprocess.SubprocessError as error:
        if not STUDIO_CONFIG.is_file():
            raise
        needs_gpu = isinstance(error, subprocess.CalledProcessError) and error.returncode == NO_GPU

    config = json.loads(STUDIO_CONFIG.read_text())
    cli = str(CLI) if CLI.is_file() else shutil.which("lightning")
    if not cli:
        raise FileNotFoundError("Lightning CLI is required to wake the Studio.")

    studio = config["studio"]
    machine = config["machine"]
    env = {**os.environ, "LIGHTNING_TEAMSPACE": config["teamspace"]}
    command = [cli, "studio"]
    status = json.loads(subprocess.check_output(
        [*command, "status", studio, "-o", "json"], text=True, timeout=20, env=env,
        stdin=subprocess.DEVNULL,
    ))

    if status == "stopped":
        print(f"Waking Lightning Studio {studio} on {machine} …")
        subprocess.run([*command, "start", studio, "--machine", machine], check=True,
                       stdin=subprocess.DEVNULL, timeout=300, env=env)
    elif status == "running" and needs_gpu:
        print(f"Switching Lightning Studio {studio} to {machine} …")
        subprocess.run([*command, "switch-machine", studio, machine], check=True,
                       stdin=subprocess.DEVNULL, timeout=300, env=env)

    print("Waiting for the Studio GPU over SSH …")
    for attempt in range(6):
        try:
            return probe_gpu()
        except subprocess.SubprocessError:
            if attempt == 5:
                raise
            time.sleep(5)


def make_bundle(output, domain, kind):
    sources = [
        REPO_ROOT / "backend" / name for name in
        ("__init__.py", "dataset_config.py", "review/__init__.py", "review/retrain.py",
         "review/lightning_retrain.py")
    ]
    sources += [REGISTRY_PATH, current_model(domain), DATASETS[domain]["root"]]
    if pool_list_path(domain).is_file():
        sources.append(pool_list_path(domain))
    if kind == "retrain":
        sources.extend(CORRECTIONS_DIR.glob(f"*/{domain}"))

    def include(info):
        name = Path(info.name).name
        if (info.isfile() or info.isdir()) and not name.startswith(".") and not name.endswith(".cache"):
            return info
        return None

    with tarfile.open(fileobj=output, mode="w:gz", compresslevel=1) as bundle:
        for source in sources:
            bundle.add(source, arcname=str(source.relative_to(REPO_ROOT)), filter=include)
    output.seek(0)


def fetch(host, workspace, source, destination):
    with destination.open("wb") as output:
        subprocess.run(ssh_command(host, f"cd {workspace} && cat {shlex.quote(source)}"),
                       stdout=output, check=True)


def import_results(host, workspace, domain, started, machine):
    print("Downloading the checkpoint and metrics from Lightning …")
    with tempfile.TemporaryDirectory(dir=RETRAIN_RUNS_DIR) as directory:
        staging = Path(directory)
        fetch(host, workspace, "data/models/registry.json", staging / "remote.json")
        updated = json.loads((staging / "remote.json").read_text())[domain]
        run = updated["runs"][-1]
        run_id = run["run"]
        if not re.fullmatch(r"[a-z]+_(?:control|retrain)_\d{4}-\d{2}-\d{2}_\d{6}", run_id):
            raise ValueError(f"Invalid run name from Lightning: {run_id}")

        run["started_at"] = started
        run["machine"] = f"Lightning AI Studio, {machine}"
        for name, source in {
            "best.pt": f"data/retrain_runs/{run_id}/train/weights/best.pt",
            "results.csv": f"data/retrain_runs/{run_id}/train/results.csv",
        }.items():
            fetch(host, workspace, source, staging / name)

        registry = load_registry()
        entry = registry[domain]
        if entry["current"] != run["base_model"] or any(r["run"] == run_id for r in entry["runs"]):
            raise RuntimeError("Local model history changed during training. Results are still in Lightning.")
        destination = RETRAIN_RUNS_DIR / run_id
        destination.mkdir()
        for name in ("best.pt", "results.csv"):
            (staging / name).replace(destination / name)

        promoted = run["promoted_as"]
        if promoted:
            version = next(v for v in updated["versions"] if v["file"] == promoted)
            fetch(host, workspace, f"data/models/{promoted}", staging / "promoted.pt")
            os.link(staging / "promoted.pt", MODELS_DIR / promoted)
            entry["current"] = promoted
            entry["versions"].append(version)
        entry["runs"].append(run)

        pending_registry = staging / "registry.json"
        pending_registry.write_text(json.dumps(registry, indent=2) + "\n")
        pending_registry.replace(REGISTRY_PATH)
        print(f"Saved the Lightning results to {destination}")
        if promoted:
            benchmark_promoted(domain, promoted, run_id)


def launch(domain, kind, epochs, started):
    arguments = ["--domain", domain, "--epochs", epochs]
    if kind == "control":
        arguments.append("--control")

    host = CONFIG.read_text().strip() if CONFIG.is_file() else ""
    if host and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*", host):
        raise ValueError(f"Invalid SSH destination in {CONFIG}")
    if host:
        workspace = f"{STUDIO_ROOT}/jobs/{uuid4().hex}"
        try:
            machine = studio_gpu(host)
            print(f"Lightning AI Studio is ready ({machine}). Uploading {domain} training files …")
            with tempfile.TemporaryFile() as bundle:
                make_bundle(bundle, domain, kind)
                subprocess.run(ssh_command(host, f"umask 077; mkdir -p {workspace} && tar -xzf - -C {workspace}"),
                               stdin=bundle, check=True)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            print(f"Lightning setup failed ({exc}). Starting this job on the Mac …")
        else:
            print(f"Starting training in Lightning Studio: {workspace}/training.log")
            command = shlex.join([STUDIO_PYTHON, "-u", "-m", "backend.review.lightning_retrain",
                                  "--serve", *arguments, "--device", "0", "--defer-benchmark"])
            # Keep stdin open for the lifetime of the job. EOF tells the Studio to stop
            # training if the app stops its local process group or the connection drops.
            with subprocess.Popen(ssh_command(host, f"cd {workspace} && exec {command}"),
                                  stdin=subprocess.PIPE) as remote:
                if remote.wait():
                    raise RuntimeError("Lightning training failed. See the Studio log above.")
            import_results(host, workspace, domain, started, machine)
            return

    print("Training locally.")
    os.execv(sys.executable, [sys.executable, "-u", "-m", "backend.review.retrain", *arguments])


def serve(arguments):
    with subprocess.Popen([sys.executable, "-u", "-m", "backend.review.retrain", *arguments],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          start_new_session=True) as trainer:
        def stop_on_disconnect():
            os.read(sys.stdin.fileno(), 1)
            with suppress(ProcessLookupError):
                os.killpg(trainer.pid, signal.SIGTERM)

        threading.Thread(target=stop_on_disconnect, daemon=True).start()
        with open("training.log", "wb", buffering=0) as log:
            for chunk in iter(trainer.stdout.read1, b""):
                log.write(chunk)
                try:
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
                except BrokenPipeError:
                    with suppress(ProcessLookupError):
                        os.killpg(trainer.pid, signal.SIGTERM)
                    break
        return trainer.wait()


if __name__ == "__main__":
    if sys.argv[1] == "--serve":
        sys.exit(serve(sys.argv[2:]))
    launch(*sys.argv[1:])
