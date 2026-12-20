from fastapi.testclient import TestClient

import app.main as main

# No "with" block, so the startup tasks (database, aging loop) never run.
client = TestClient(main.app)
EVENT = {"dag_id": "x", "task_id": "x", "run_id": "x", "log_text": "fake"}


def test_approve_needs_a_key(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "right-key")
    assert client.post("/incidents/1/approve").status_code == 401
    assert client.post("/incidents/1/approve", headers={"X-API-Key": "wrong"}).status_code == 401


def test_admin_actions_fail_closed_without_config(monkeypatch):
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    assert client.post("/admin/archive-stale").status_code == 503


def test_failure_events_need_the_shared_secret(monkeypatch):
    monkeypatch.setenv("EVENT_SHARED_SECRET", "s3cret")
    assert client.post("/events/failure", json=EVENT).status_code == 401
    assert client.post("/events/failure", json=EVENT, headers={"X-Event-Secret": "nope"}).status_code == 401


def test_failure_events_fail_closed_without_config(monkeypatch):
    monkeypatch.delenv("EVENT_SHARED_SECRET", raising=False)
    assert client.post("/events/failure", json=EVENT).status_code == 503
