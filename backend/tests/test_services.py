"""Unit tests for the pure logic in backend/services (no web layer)."""
import pytest

from backend.services import context, inspect, quality, retrain, text
from backend.tests.conftest import requires_data


# ── text helpers ────────────────────────────────────────────────────────────────
def test_pair_adds_a_decimal_when_three_would_hide_the_change():
    assert text.pair(0.7214, 0.7205) == "0.7214 to 0.7205"
    assert text.pair(0.5, 0.6) == "0.500 to 0.600"


def test_duration_and_and_join():
    assert text.duration(30) == "30 s"
    assert text.duration(5 * 60) == "5 min"
    assert text.duration(3725) == "1 h 2 min"
    assert text.and_join(["a"]) == "a"
    assert text.and_join(["a", "b", "c"]) == "a, b and c"


def test_tradeoff_wording():
    base = {"recall": 0.67, "precision": 0.70}
    new = {"recall": 0.76, "precision": 0.64}
    assert text.tradeoff(base, new) == "catches more defects but raises a few more false alarms"
    assert "(67 → 76 of every 100)" in text.tradeoff(base, new, numbers=True)
    assert text.tradeoff(new, base).startswith("catches fewer defects")


# ── quality answers ─────────────────────────────────────────────────────────────
def _metrics(map_):
    return {"mAP50_95": map_}


def test_overall_answer_thresholds():
    assert quality.overall_answer("q", _metrics(0.30), _metrics(0.35), "v1")["answer"] == "Yes"
    assert quality.overall_answer("q", _metrics(0.35), _metrics(0.30), "v1")["answer"] == "Worse"
    same = quality.overall_answer("q", _metrics(0.300), _metrics(0.305), "v1")
    assert same["answer"] == "About the same" and same["color"] == "gray"


def test_rating_bands():
    assert [quality.rating(x) for x in (0.9, 0.7, 0.2)] == ["Good", "Fair", "Weak"]


def test_line_card_direction():
    caught = quality.line_card("Defects caught", "", 67, 76, "of 100", True, "found", "v1", "")
    assert caught["tone"] == "good" and "9 more found" in caught["verdict"]
    alarms = quality.line_card("False alarms", "", 30, 36, "of 100", False, "false alarms", "v1", "")
    assert alarms["tone"] == "bad"
    assert quality.line_card("x", "", 5, 5, "u", True, "n", "v1", "")["tone"] == "same"


# ── folders and files ───────────────────────────────────────────────────────────
def test_resolve_input_folder_refuses_escape():
    for bad in ("..", "../data", "steel/../../..", "/etc"):
        with pytest.raises(ValueError):
            context.resolve_input_folder(bad)
    assert context.resolve_input_folder("steel").name == "steel"


def test_file_url_only_for_served_folders():
    from backend import settings
    inside = settings.OUTPUT_DIR / "2026-01-01_000000" / "a b.jpg"
    assert context.file_url(inside) == "/files/output/2026-01-01_000000/a%20b.jpg"
    assert context.file_url(settings.ROOT / "README.md") is None
    assert context.file_url(None) is None


def test_save_uploads_rejects_non_images(tmp_path, monkeypatch):
    from backend import settings
    monkeypatch.setattr(settings, "UPLOADS_DIR", tmp_path)
    monkeypatch.setattr(settings, "INPUT_IMAGES_DIR", tmp_path.parent)
    with pytest.raises(ValueError):
        inspect.save_uploads("steel", [("notes.txt", b"hi")])
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def jpg_bytes():
    from io import BytesIO

    from PIL import Image

    images = []
    for color in ("red", "green", "blue"):
        output = BytesIO()
        Image.new("RGB", (8, 8), color).save(output, format="JPEG")
        images.append(output.getvalue())
    return images


def test_two_uploads_in_the_same_second_get_separate_folders(tmp_path, monkeypatch, jpg_bytes):
    from backend import settings
    monkeypatch.setattr(settings, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "INPUT_IMAGES_DIR", tmp_path)
    one = inspect.save_uploads("steel", [("a.jpg", jpg_bytes[0])])
    two = inspect.save_uploads("steel", [("b.jpg", jpg_bytes[1])])
    assert one != two
    assert [p.name for p in (tmp_path / one).iterdir()] == ["a.jpg"]
    assert [p.name for p in (tmp_path / two).iterdir()] == ["b.jpg"]


def test_uploads_keep_distinct_files_with_the_same_name(tmp_path, monkeypatch, jpg_bytes):
    from backend import settings

    monkeypatch.setattr(settings, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "INPUT_IMAGES_DIR", tmp_path)
    folder = inspect.save_uploads("steel", [("part.jpg", jpg_bytes[0]), ("part.jpg", jpg_bytes[1]), ("PART.JPG", jpg_bytes[2])])
    files = {p.name: p.read_bytes() for p in (tmp_path / folder).iterdir()}
    assert files == {"part.jpg": jpg_bytes[0], "part_2.jpg": jpg_bytes[1], "PART_3.JPG": jpg_bytes[2]}


# ── real data ───────────────────────────────────────────────────────────────────
@requires_data
@pytest.mark.parametrize("domain", ["pcb", "steel"])
def test_products_and_registry(domain):
    p = context.product(domain)
    assert p["model_file"].endswith(".pt") and 0.05 <= p["suggested_conf"] <= 1.0
    assert len(p["classes"]) == 6


@requires_data
def test_registry_is_read_per_call(tmp_path, monkeypatch):
    """A promoted model must show up without a restart (it is not cached at import)."""
    import json

    from backend import dataset_config
    from backend.review.retrain import load_registry

    reg = load_registry()
    first = reg["steel"]["versions"][0]["file"]
    reg["steel"]["current"] = first
    fake = tmp_path / "registry.json"
    fake.write_text(json.dumps(reg))
    monkeypatch.setattr(dataset_config, "REGISTRY_PATH", fake)
    assert context.model_path("steel").name == first
    reg["steel"]["current"] = reg["steel"]["versions"][-1]["file"]
    fake.write_text(json.dumps(reg))  # "promote" a newer version
    assert context.model_path("steel").name == reg["steel"]["versions"][-1]["file"]


@requires_data
def test_readiness_for_steel_says_no_new_corrections():
    view = retrain.readiness_view("steel")
    assert view["step"] == "review" and not view["can_retrain"]
    assert view["corrections_used"] > 0


def test_benchmark_failure_keeps_promoted_model_and_reports_warning(tmp_path, monkeypatch):
    from backend.inference import benchmark_model
    from backend.review import retrain as training

    weights = tmp_path / "pcb_best.pt"
    weights.write_bytes(b"base")
    candidate = tmp_path / "candidate.pt"
    candidate.write_bytes(b"candidate")
    monkeypatch.setattr(training, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(training, "RETRAIN_RUNS_DIR", tmp_path)
    monkeypatch.setattr(training, "REGISTRY_PATH", tmp_path / "registry.json")
    data = {"corrections_found": 1, "corrections_used": 1, "corrections_skipped": {},
            "corrections_replacing_train_labels": 0, "corrections_per_export": {"new": 1},
            "train_images": 4, "val_images": 2, "test_images": 2, "pool_size": 1}
    monkeypatch.setattr(training, "build_dataset", lambda *a, **kw: data)
    monkeypatch.setattr(training, "evaluate", lambda *a: {"mAP50": .9, "mAP50_95": .8, "per_class_AP50": {}})
    monkeypatch.setattr(training, "test_box_counts", lambda domain: {})
    monkeypatch.setattr(training, "fine_tune", lambda *a: (candidate, {"epochs": 1}))

    def broken_benchmark(domain, model):
        assert training.load_registry()[domain]["current"] == model
        raise RuntimeError("simulated benchmark error")

    monkeypatch.setattr(benchmark_model, "benchmark", broken_benchmark)
    training.retrain("pcb", 1, "cpu", tmp_path, 1, False, True, False)
    registry = training.load_registry()
    entry = registry["pcb"]
    run = entry["runs"][-1]
    assert run["promoted"] and run["benchmark_error"] == "simulated benchmark error"
    assert (tmp_path / entry["current"]).read_bytes() == b"candidate"
    monkeypatch.setattr(retrain, "load_registry", lambda: registry)
    monkeypatch.setattr(retrain.retrain_job, "exit_status", lambda job: "0")
    job = {"domain": "pcb", "kind": "retrain", "started": run["started_at"]}
    assert retrain.result_line(job) == ("orange", "v2 is now in use. Benchmark failed. See the log below.", False)
