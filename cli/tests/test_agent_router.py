"""Tests for agent router endpoints (User Story 87)."""

from __future__ import annotations

import threading

import pytest
from openeye_ai.server import agent_router


@pytest.fixture(autouse=True)
def _reset_agent_state(app_client):
    """Reset module-level agent state before each test.

    Depends on app_client so the loop thread is joined while the server's event
    loop still runs; a leftover thread writes into the next test's memory.
    """
    agent_router._agent_state.update(
        {
            "running": False,
            "tick_count": 0,
            "current_plan": [],
            "goal": "",
            "events": [],
            "event_base": 0,
            "task": None,
            "error": None,
        }
    )
    agent_router._memory_store.clear()
    yield
    agent = agent_router._agent_state.get("task")
    if agent is not None:
        agent.stop()
    for thread in threading.enumerate():
        if thread.name == "openeye-agent":
            thread.join(timeout=10)


class _FakeCamera:
    def __init__(self):
        from PIL import Image

        self.frame = Image.new("RGB", (8, 8), "white")
        self.released = False

    def read_pil(self):
        return self.frame

    def release(self):
        self.released = True


@pytest.fixture(autouse=True)
def _fake_camera(monkeypatch):
    cams = []

    def _open(index):
        cams.append(_FakeCamera())
        return cams[-1]

    monkeypatch.setattr(agent_router, "_open_camera", _open)
    return cams


# ── POST /agent/start ─────────────────────────────────────────────────


def test_start_agent(app_client):
    r = app_client.post("/agent/start", json={"goal": "monitor safety"})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "started"
    assert data["goal"] == "monitor safety"


def test_start_agent_already_running(app_client):
    app_client.post("/agent/start", json={"goal": "test"})
    r = app_client.post("/agent/start", json={"goal": "test again"})
    assert r.status_code == 409
    assert "already running" in r.json()["error"]


# ── POST /agent/stop ──────────────────────────────────────────────────


def test_stop_agent(app_client):
    app_client.post("/agent/start", json={"goal": "test"})
    r = app_client.post("/agent/stop")
    assert r.status_code == 200
    assert r.json()["status"] == "stopped"


def test_old_loop_does_not_stop_a_new_run():
    """stop → start: the first loop's thread ends after the second run began."""

    class _Agent:
        def run(self):
            raise RuntimeError("old loop crashed late")

    class _Event:
        phase = "act"
        tick = 99
        current_plan = ["old"]

        def model_dump(self, mode):
            return {}

    old, new = _Agent(), _Agent()
    agent_router._agent_state.update({"running": True, "task": new})
    try:
        agent_router._record(old, _Event())
        agent_router._run_loop(old, _FakeCamera())
        assert agent_router._agent_state["running"] is True
        assert agent_router._agent_state["error"] is None
        assert agent_router._agent_state["tick_count"] == 0

        agent_router._run_loop(new, _FakeCamera())
        assert agent_router._agent_state["running"] is False
        assert "crashed" in agent_router._agent_state["error"]
    finally:
        agent_router._agent_state["task"] = None


# ── GET /agent/status ─────────────────────────────────────────────────


def test_agent_status_not_running(app_client):
    r = app_client.get("/agent/status")
    assert r.status_code == 200
    data = r.json()
    assert data["running"] is False
    assert data["tick_count"] == 0


def test_agent_status_running(app_client):
    app_client.post("/agent/start", json={"goal": "watch scene"})
    r = app_client.get("/agent/status")
    data = r.json()
    assert data["running"] is True
    assert data["goal"] == "watch scene"


# ── GET /agent/memory ─────────────────────────────────────────────────


def test_memory_empty(app_client):
    r = app_client.get("/agent/memory", params={"limit": 5})
    assert r.status_code == 200
    assert r.json() == []


def test_memory_with_observations(app_client):
    from openeye_ai.schema import BBox, DetectedObject, Observation

    obs = Observation(
        tick=1,
        detections=[
            DetectedObject(
                label="person", confidence=0.9, bbox=BBox(x=0.1, y=0.2, w=0.3, h=0.4)
            )
        ],
        scene_summary="1 object — person",
        significance=0.5,
        tags=["person"],
    )
    agent_router._memory_store.store(obs)

    r = app_client.get("/agent/memory", params={"limit": 10})
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["tick"] == 1


# ── POST /agent/recall ───────────────────────────────────────────────


def test_recall_empty(app_client):
    r = app_client.post("/agent/recall", json={"query": "person", "limit": 5})
    assert r.status_code == 200
    data = r.json()
    assert data["total_matches"] == 0


# ── GET /agent/stream content type ──────────────────────────────────


def test_stream_content_type(app_client):
    """SSE endpoint should return text/event-stream."""
    agent_router._agent_state["running"] = False  # ensure generator exits fast
    r = app_client.get("/agent/stream")
    assert r.headers["content-type"].startswith("text/event-stream")


# ── The loop actually runs ────────────────────────────────────────────


def _wait_for(cond, timeout=5.0):
    import time

    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_start_runs_ticks_and_stop_releases_camera(app_client, _fake_camera):
    # `with` keeps one event loop alive across requests, as uvicorn does.
    with app_client:
        r = app_client.post("/agent/start", json={"goal": "watch", "hz": 5})
        assert r.status_code == 200, r.text
        assert _wait_for(lambda: agent_router._agent_state["tick_count"] >= 2)
        events = agent_router._agent_state["events"]
        assert events and all(e["phase"] == "act" for e in events)
        assert app_client.get("/agent/memory").json()  # first tick is always stored

        r = app_client.post("/agent/stop")
        assert r.json()["ticks"] >= 2
        assert _wait_for(lambda: _fake_camera[0].released)


def test_start_without_camera_is_503(app_client, monkeypatch):
    def _no_camera(index):
        raise RuntimeError("Cannot open camera 0")

    monkeypatch.setattr(agent_router, "_open_camera", _no_camera)
    r = app_client.post("/agent/start", json={})
    assert r.status_code == 503
    assert "No camera" in r.json()["error"]
    assert app_client.get("/agent/status").json()["running"] is False


def test_stream_delivers_ticks_then_done(app_client):
    with app_client:
        app_client.post("/agent/start", json={"hz": 5})
        assert _wait_for(lambda: agent_router._agent_state["tick_count"] >= 1)
        agent_router._agent_state["task"].stop()
        agent_router._agent_state["running"] = False
        body = app_client.get("/agent/stream").text
    assert '"phase": "act"' in body or '"phase":"act"' in body
    assert body.rstrip().endswith('data: {"done": true}')
