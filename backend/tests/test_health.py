from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health():
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert ".venv" in body["python"] or body["python"]
