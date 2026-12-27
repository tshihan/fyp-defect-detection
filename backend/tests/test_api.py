"""API tests with FastAPI's TestClient against the repo's real data. Writes go to temp folders; Label Studio
and the retrain process are mocked."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from backend import retrain_job, settings
from backend.inference import generate_report, predict_batch_images
from backend.services import context, labelstudio
from backend.tests.conftest import requires_data, wait_job

pytestmark = requires_data


# ── Every GET returns schema-valid data ─────────────────────────────────────────
@pytest.mark.parametrize("domain", ["pcb", "steel"])
def test_every_get_endpoint_returns_valid_data(client, domain):
    urls = [
        "/api/health", "/api/config", f"/api/products/{domain}/folders", f"/api/runs?domain={domain}",
        f"/api/review/{domain}/runs", f"/api/review/{domain}/progress", f"/api/review/{domain}/corrections",
        "/api/review/defaults", f"/api/retrain/{domain}/readiness", f"/api/retrain/{domain}/history",
        "/api/retrain/job", f"/api/audit/{domain}/quality", f"/api/audit/{domain}/history",
        f"/api/audit/{domain}/reviews", "/api/audit/reports", "/api/labelstudio/status",
    ]
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200, f"{url}: {r.status_code} {r.text[:300]}"


def test_unknown_product_is_404_not_500(client):
    for url in ("/api/products/zzz/folders", "/api/audit/zzz/quality", "/api/retrain/zzz/readiness",
                "/api/runs?domain=zzz", "/api/review/zzz/progress"):
        assert client.get(url).status_code == 404, url
    assert client.get("/api/jobs/doesnotexist").status_code == 404
    assert client.get("/api/runs/2000-01-01_000000").status_code == 404


def test_config_lists_both_products(client):
    body = client.get("/api/config").json()
    assert {p["domain"] for p in body["products"]} == {"pcb", "steel"}
    steel = next(p for p in body["products"] if p["domain"] == "steel")
    assert steel["speed"]["budget_s"] == 5.0
    assert set(body["labelstudio"]) == {"online", "url"}


# ── Runs, history and the review record ─────────────────────────────────────────
def test_run_detail_is_consistent(client, steel_run):
    d = client.get(f"/api/runs/{steel_run}").json()
    assert d["images"] == len(d["results"]) == d["pass_images"] + d["defect_images"]
    assert d["boxes"] == sum(len(r["detections"]) for r in d["results"])
    first = d["results"][0]
    assert client.get(first["annotated_url"]).status_code == 200
    assert client.get(first["image_url"]).headers["content-type"].startswith("image/")


def test_history_matches_run_and_downloads_work(client, steel_run):
    detail = client.get(f"/api/audit/steel/history/{steel_run}").json()
    assert sum(b["count"] for b in detail["bar"]) == detail["images"] == len(detail["rows"])
    csv = client.get(f"/api/audit/steel/history/{steel_run}/csv")
    assert csv.headers["content-disposition"].startswith("attachment")
    lines = csv.text.strip().splitlines()
    assert len(lines) - 1 == sum(len(r["boxes"]) for r in detail["rows"])
    boxes = json.loads(client.get(f"/api/audit/steel/history/{steel_run}/boxes.json").text)
    assert sum(len(i["boxes"]) for i in boxes) == len(lines) - 1
    assert client.get("/api/audit/steel/history/2000-01-01_000000").status_code == 404


def test_review_record_batch_and_image(client):
    batches = client.get("/api/audit/steel/reviews").json()
    assert batches, "expected the simulated 2026-11-18 corrections export"
    detail = client.get(f"/api/audit/steel/reviews/{batches[0]['export']}").json()
    assert detail["agreed"] + detail["corrected"] == detail["images"]
    assert sum(len(g["images"]) for g in detail["groups"]) == detail["images"]
    group = next(g for g in detail["groups"] if g["images"])
    img = client.get(f"/api/audit/steel/reviews/{batches[0]['export']}/images/{group['images'][0]['image']}").json()
    assert img["image_url"] and img["predicted"] is not None
    csv = client.get(f"/api/audit/steel/reviews/{batches[0]['export']}/csv").text.strip().splitlines()
    assert len(csv) - 1 == detail["images"]
    assert client.get(f"/api/audit/steel/reviews/{batches[0]['export']}/images/nope.jpg").status_code == 404


# ── Review queue ────────────────────────────────────────────────────────────────
PARAMS = {"review_min": 0.25, "accept_min": 0.6, "spot_check": 0.05, "seed": 42, "manual": []}


def test_queue_preview_counts_add_up(client, steel_run):
    r = client.post(f"/api/runs/{steel_run}/review-queue/preview?domain=steel", json=PARAMS).json()
    assert r["flagged"] + r["auto_accepted"] == r["total"]
    assert r["flagged"] == len(r["queue"])
    # same seed, same queue
    again = client.post(f"/api/runs/{steel_run}/review-queue/preview?domain=steel", json=PARAMS).json()
    assert [q["filename"] for q in again["queue"]] == [q["filename"] for q in r["queue"]]
    # a manual flag adds exactly that image
    auto = next(f for f in r["filenames"] if f not in {q["filename"] for q in r["queue"]})
    forced = client.post(f"/api/runs/{steel_run}/review-queue/preview?domain=steel",
                         json={**PARAMS, "manual": [auto]}).json()
    assert forced["manual"] == 1 and auto in {q["filename"] for q in forced["queue"]}


def test_queue_preview_rejects_bad_range(client, steel_run):
    r = client.post(f"/api/runs/{steel_run}/review-queue/preview?domain=steel",
                    json={**PARAMS, "review_min": 0.7, "accept_min": 0.6})
    assert r.status_code == 400


def test_send_is_refused_when_label_studio_is_offline(client, steel_run, monkeypatch):
    monkeypatch.setattr(labelstudio, "is_online", lambda cfg=None: False)
    r = client.post(f"/api/runs/{steel_run}/review-queue/send?domain=steel", json={**PARAMS, "excluded": []})
    assert r.status_code == 409


def test_send_writes_queue_and_calls_the_script(client, steel_run, copy_run, monkeypatch):
    run_dir = copy_run(steel_run)
    calls = []
    monkeypatch.setattr(labelstudio, "is_online", lambda cfg=None: True)
    def export(*args):
        calls.append(args)
        queue = json.loads(Path(args[2]).read_text())
        Path(args[4]).write_text(json.dumps({"sent": len(queue["queue"]) - 1, "skipped": 1}))
        return True, "ok"

    monkeypatch.setattr(labelstudio, "run_script", export)
    preview = client.post(f"/api/runs/{steel_run}/review-queue/preview?domain=steel", json=PARAMS).json()
    drop = preview["queue"][0]["filename"]
    job = client.post(f"/api/runs/{steel_run}/review-queue/send?domain=steel",
                      json={**PARAMS, "excluded": [drop]}).json()
    done = wait_job(client, job["job_id"])
    assert done["status"] == "done" and done["result"] == {"ok": True, "log": "ok", "sent": preview["flagged"] - 2, "skipped": 1}
    queue = json.loads((run_dir / "review_queue.json").read_text())
    assert drop in queue["excluded"] and len(queue["queue"]) == preview["flagged"] - 1
    assert calls and calls[0][0] == "backend.review.export_to_labelstudio"


def test_failed_first_send_removes_the_queue_file(client, steel_run, copy_run, monkeypatch):
    run_dir = copy_run(steel_run)
    monkeypatch.setattr(labelstudio, "is_online", lambda cfg=None: True)
    monkeypatch.setattr(labelstudio, "run_script", lambda *a: (False, "boom"))
    job = client.post(f"/api/runs/{steel_run}/review-queue/send?domain=steel", json={**PARAMS, "excluded": []}).json()
    done = wait_job(client, job["job_id"])
    assert done["result"]["ok"] is False
    assert not (run_dir / "review_queue.json").exists()  # nothing reached Label Studio: not marked as sent


def test_sending_with_everything_unticked_fails_cleanly(client, steel_run, copy_run, monkeypatch):
    copy_run(steel_run)
    monkeypatch.setattr(labelstudio, "is_online", lambda cfg=None: True)
    preview = client.post(f"/api/runs/{steel_run}/review-queue/preview?domain=steel", json=PARAMS).json()
    everything = [q["filename"] for q in preview["queue"]]
    job = client.post(f"/api/runs/{steel_run}/review-queue/send?domain=steel",
                      json={**PARAMS, "excluded": everything}).json()
    done = wait_job(client, job["job_id"])
    assert done["status"] == "failed" and "Nothing to send" in done["error"]


def test_review_progress_filters_to_inspection_and_links_to_its_pending_task(client, monkeypatch):
    monkeypatch.setattr(labelstudio, "is_online", lambda cfg=None: True)
    monkeypatch.setattr(labelstudio, "config", lambda: {"LS_URL": "http://localhost:8080"})
    monkeypatch.setattr(labelstudio, "collected_reviews", lambda domain: {})

    def get(cfg, path):
        if path.startswith("/api/projects/"):
            return {"results": [{"id": 2, "title": "Steel Defect Review"}]}
        return {"tasks": [
            {"id": 9, "data": {"review_reasons": "manual", "source_run": "other"}, "total_annotations": 0,
             "cancelled_annotations": 0},
            {"id": 10, "data": {"review_reasons": "manual", "source_run": "selected"}, "total_annotations": 0,
             "cancelled_annotations": 0},
            {"id": 11, "data": {"review_reasons": "manual", "source_run": "selected"}, "total_annotations": 1,
             "cancelled_annotations": 0},
        ]}

    monkeypatch.setattr(labelstudio, "ls_get", get)
    scoped = client.get("/api/review/steel/progress?run=selected").json()
    assert scoped["queued"] == 2 and scoped["remaining"] == 1 and scoped["not_collected"] == 1
    assert scoped["next_task_url"] == "http://localhost:8080/projects/2/data/?task=10"
    assert scoped["inspections"] == []
    overview = client.get("/api/review/steel/progress").json()
    assert overview["queued"] == 3
    assert {item["run"]: item for item in overview["inspections"]} == {
        "other": {"run": "other", "queued": 1, "remaining": 1, "not_collected": 0},
        "selected": {"run": "selected", "queued": 2, "remaining": 1, "not_collected": 1},
    }


def test_collect_runs_the_import_script(client, monkeypatch):
    calls = []
    monkeypatch.setattr(labelstudio, "is_online", lambda cfg=None: True)
    monkeypatch.setattr(labelstudio, "run_script", lambda *a: calls.append(a) or (True, "collected"))
    job = client.post("/api/review/steel/collect").json()
    assert wait_job(client, job["job_id"])["result"]["ok"] is True
    assert calls == [("backend.review.import_corrections", "--domain", "steel")]
    scoped = client.post("/api/review/steel/collect?run=selected").json()
    assert wait_job(client, scoped["job_id"])["result"]["ok"] is True
    assert calls[-1] == ("backend.review.import_corrections", "--domain", "steel", "--run", "selected")
    monkeypatch.setattr(labelstudio, "is_online", lambda cfg=None: False)
    assert client.post("/api/review/steel/collect").status_code == 409


# ── Retrain job ─────────────────────────────────────────────────────────────────
def test_retrain_start_stop_dismiss_with_a_mocked_process(client, monkeypatch):
    state = {"job": None, "stopped": False}
    monkeypatch.setattr(retrain_job, "read", lambda: state["job"])
    monkeypatch.setattr(retrain_job, "is_running", lambda job: not state["stopped"])

    def start(domain, kind, epochs):
        state["job"] = {"pid": 1, "domain": domain, "kind": kind, "epochs": epochs, "log": "/nonexistent.log",
                        "started": "2026-12-09T10:00:00"}
        return state["job"]

    monkeypatch.setattr(retrain_job, "start", start)
    monkeypatch.setattr(retrain_job, "stop", lambda job: state.update(stopped=True))
    monkeypatch.setattr(retrain_job, "exit_status", lambda job: "stopped" if state["stopped"] else None)
    monkeypatch.setattr(retrain_job, "dismiss", lambda job: state["job"].update(dismissed=True))

    # steel has no new corrections: a retrain is refused, a comparison run is allowed
    refused = client.post("/api/retrain", json={"domain": "steel", "kind": "retrain", "epochs": 1})
    assert refused.status_code == 409
    ok = client.post("/api/retrain", json={"domain": "steel", "kind": "control", "epochs": 1})
    assert ok.status_code == 200 and ok.json()["state"] == "running" and ok.json()["kind_label"] == "Comparison run"
    # one at a time
    assert client.post("/api/retrain", json={"domain": "steel", "kind": "control", "epochs": 1}).status_code == 409
    assert client.get("/api/config").json()["retraining_domain"] == "steel"
    stopped = client.post("/api/retrain/job/stop").json()
    assert stopped["state"] == "finished" and "stopped" in stopped["line"]
    assert client.post("/api/retrain/job/dismiss").json()["state"] == "dismissed"
    assert client.post("/api/retrain/job/stop").status_code == 409


def test_retrain_validates_epochs(client):
    assert client.post("/api/retrain", json={"domain": "steel", "kind": "control", "epochs": 0}).status_code == 422
    assert client.post("/api/retrain", json={"domain": "steel", "kind": "other", "epochs": 5}).status_code == 422


# ── Inspection (real model, temp output) ────────────────────────────────────────
def test_inspection_job_writes_a_run_and_report(client, tmp_output):
    job = client.post("/api/inspections", json={"domain": "steel", "folder": "steel", "conf": 0.4,
                                                "report": True}).json()
    done = wait_job(client, job["job_id"], timeout=240)
    assert done["status"] == "done", done
    result = done["result"]
    run_dir = tmp_output / result["run_id"]
    results = json.loads((run_dir / "results.json").read_text())
    assert len(results) == result["images"] > 0
    assert (run_dir / "inspection_report.pdf").read_bytes()[:4] == b"%PDF"
    assert result["report_url"].endswith("/inspection_report.pdf")
    detail = client.get(f"/api/runs/{result['run_id']}").json()
    assert detail["images"] == len(results) and detail["report_url"] == result["report_url"]
    # a second report for the same run (the "generate on demand" path)
    again = wait_job(client, client.post(f"/api/runs/{result['run_id']}/report").json()["job_id"])
    assert again["status"] == "done"


def test_inspections_in_the_same_second_keep_separate_images_and_reports(client, tmp_output, monkeypatch, tmp_path):
    from PIL import Image

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 27, 16, 25, 5, tzinfo=tz)

    monkeypatch.setattr(predict_batch_images, "datetime", FixedTime)
    monkeypatch.setattr(generate_report, "datetime", FixedTime)
    inputs = tmp_path / "inputs"
    monkeypatch.setattr(context, "INPUT_IMAGES_DIR", inputs)
    filenames = {"first": "first.jpg", "second": "second.jpg"}
    for folder, name in filenames.items():
        (inputs / folder).mkdir(parents=True)
        Image.new("RGB", (96, 96), "white" if folder == "first" else "black").save(inputs / folder / name)

    jobs = {
        folder: client.post("/api/inspections", json={"domain": "steel", "folder": folder, "conf": 0.4, "report": True})
        .json()["job_id"]
        for folder in filenames
    }
    details = {}
    for folder, job_id in jobs.items():
        job = wait_job(client, job_id)
        assert job["status"] == "done", job
        run_id = job["result"]["run_id"]
        details[folder] = client.get(f"/api/runs/{run_id}").json()
        assert (tmp_output / run_id / "inspection_report.pdf").read_bytes().startswith(b"%PDF")

    assert details["first"]["run"] != details["second"]["run"]
    for folder, detail in details.items():
        assert detail["run_time"] == "2026-12-27T16:25:05"
        assert [item["filename"] for item in detail["results"]] == [filenames[folder]]
        assert (tmp_output / detail["run"] / f"{folder}_detected.jpg").is_file()
    assert len(list(settings.INSPECTION_REPORTS_DIR.glob("*.pdf"))) == 2


def test_inspection_rejects_a_missing_folder_and_escapes(client):
    body = {"domain": "steel", "conf": 0.4, "report": False}
    assert client.post("/api/inspections", json={**body, "folder": "no_such_folder"}).status_code == 404
    assert client.post("/api/inspections", json={**body, "folder": "../.."}).status_code == 400
    assert client.post("/api/inspections", json={**body, "folder": "steel", "conf": 5}).status_code == 422


def test_single_image_for_the_conveyor(client):
    images = client.get("/api/folders/images?folder=steel").json()["images"]
    r = client.post("/api/inspect/single", json={"domain": "steel", "folder": "steel",
                                                 "filename": images[0]["filename"], "conf": 0.3}).json()
    assert r["image_width"] > 0 and isinstance(r["detections"], list)
    assert client.post("/api/inspect/single", json={"domain": "steel", "folder": "steel", "filename": "nope.jpg",
                                                    "conf": 0.3}).status_code == 404
    assert client.post("/api/inspect/single", json={"domain": "steel", "folder": "../..",
                                                    "filename": "README.md", "conf": 0.3}).status_code == 400


# ── Reports ─────────────────────────────────────────────────────────────────────
def test_audit_pdf_and_tables_zip(client, tmp_output, tmp_path, monkeypatch):
    from backend.audit import export_audit, generate_audit_report
    monkeypatch.setattr(generate_audit_report, "REPORTS_DIR", tmp_output.parent / "audit")
    monkeypatch.setattr(export_audit, "EXPORTS_DIR", tmp_path / "exports")
    done = wait_job(client, client.post("/api/audit/reports").json()["job_id"], timeout=240)
    assert done["status"] == "done", done
    assert done["result"]["report"]["name"].startswith("audit_report_")
    assert [r["name"] for r in client.get("/api/audit/reports").json()] == [done["result"]["report"]["name"]]
    z = client.get("/api/audit/exports.zip")
    assert z.status_code == 200 and z.content[:2] == b"PK"
    import io
    import zipfile
    assert "detection_log.csv" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()


# ── Uploads and static files ────────────────────────────────────────────────────
def test_upload_keeps_images_and_rejects_other_files(client, tmp_path, monkeypatch):
    from backend import settings
    from backend.services import context
    monkeypatch.setattr(settings, "UPLOADS_DIR", settings.INPUT_IMAGES_DIR / "uploads_test")
    sample = next(p for p in (settings.INPUT_IMAGES_DIR / "steel").iterdir() if p.suffix == ".jpg")
    try:
        r = client.post("/api/uploads", data={"domain": "steel"},
                        files=[("files", (sample.name, sample.read_bytes(), "image/jpeg"))])
        assert r.status_code == 200 and r.json()["images"] == 1
        assert context.resolve_input_folder(r.json()["folder"]).is_dir()
        bad = client.post("/api/uploads", data={"domain": "steel"}, files=[("files", ("a.txt", b"x", "text/plain"))])
        assert bad.status_code == 400
    finally:
        import shutil
        shutil.rmtree(settings.INPUT_IMAGES_DIR / "uploads_test", ignore_errors=True)


def test_corrupt_images_are_identified_in_uploads_and_local_folders(client, tmp_path, tmp_output, monkeypatch):
    monkeypatch.setattr(settings, "UPLOADS_DIR", tmp_path / "uploads")
    broken = ("broken.jpg", b"not a JPEG", "image/jpeg")
    response = client.post("/api/uploads", data={"domain": "pcb"}, files={"files": broken})
    assert response.status_code == 400 and "broken.jpg" in response.json()["detail"]
    assert not settings.UPLOADS_DIR.exists()

    folder = tmp_path / "pcb"
    folder.mkdir()
    (folder / broken[0]).write_bytes(broken[1])
    monkeypatch.setattr(context, "INPUT_IMAGES_DIR", tmp_path)
    response = client.post("/api/inspections", json={"domain": "pcb", "folder": "pcb", "conf": 0.4})
    job = wait_job(client, response.json()["job_id"])
    assert job["status"] == "failed" and "Could not read image broken.jpg" in job["error"]
    assert not list(tmp_output.rglob("results.json"))


def test_static_files_are_read_only_and_confined(client):
    readme = (__import__("backend.settings", fromlist=["ROOT"]).ROOT / "README.md").read_text()[:60]
    # clients normalise ../ away, so the SPA fallback may answer; what matters is the repo file is never served
    for url in ("/files/input/steel/../../../README.md", "/files/input/%2e%2e/%2e%2e/README.md",
                "/files/input/..%2f..%2f..%2fREADME.md", "/files/output/../../README.md"):
        assert readme not in client.get(url).text, url
    assert client.get("/files/nonexistent/x").status_code == 404
    assert client.get("/api/does-not-exist").status_code == 404
    assert client.post("/files/input/steel/x.jpg").status_code in (404, 405)
