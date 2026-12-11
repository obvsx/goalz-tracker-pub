"""The app answers only requests addressed to this machine (no DNS rebinding)."""
from fastapi.testclient import TestClient

from app.main import app


def test_local_names_are_served():
    for host in ("127.0.0.1:8000", "localhost:8000", "testserver"):
        assert TestClient(app).get("/api/health", headers={"host": host}).status_code == 200


def test_other_host_names_are_refused():
    r = TestClient(app).get("/api/health", headers={"host": "attacker.example"})
    assert r.status_code == 400


def test_default_list_has_only_local_names(monkeypatch):
    import importlib, app.main as main
    monkeypatch.delenv("GOALZ_ALLOWED_HOSTS", raising=False)
    try:
        assert importlib.reload(main).ALLOWED_HOSTS == ["localhost", "127.0.0.1", "[::1]"]
    finally:
        monkeypatch.undo()
        importlib.reload(main)
