"""One loaded YOLO model per weights file, and a lock so only one inference runs at a time
(a batch inspection, a conveyor frame and a retrain's scoring would otherwise fight over the CPU)."""
import threading
from functools import lru_cache
from pathlib import Path

inference_lock = threading.RLock()


@lru_cache(maxsize=4)
def _load(path: str, mtime_ns: int):
    from ultralytics import YOLO  # slow import, only when inference is first needed
    return YOLO(path)


def get_model(path: str | Path):
    p = Path(path)
    return _load(str(p), p.stat().st_mtime_ns)  # mtime in the key: a replaced file is reloaded
