"""Async jobs + webhooks (feature 20) and stream ingest (feature 21)."""

from __future__ import annotations

import base64
import json
import threading
import time

import numpy as np
import pytest
from openeye_ai.server.jobs import sign_webhook
from serving_helpers import jpeg, make_app
from starlette.testclient import TestClient


def _wait_job(client, job_id, timeout=10.0, headers=None):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/jobs/{job_id}", headers=headers or {}).json()
        if body["status"] in ("succeeded", "failed", "cancelled"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish: {body}")


# ── Jobs ────────────────────────────────────────────────────────────


def test_job_with_uploaded_images():
    app, _, _ = make_app()
    with TestClient(app) as client:
        r = client.post(
            "/jobs",
            files=[
                ("file", ("a.jpg", jpeg(), "image/jpeg")),
                ("file", ("b.jpg", jpeg(color="blue"), "image/jpeg")),
            ],
            data={"model": "sam2"},
        )
        assert r.status_code == 202, r.text
        sub = r.json()
        assert sub["status_url"] == f"/jobs/{sub['id']}"
        assert sub["model"] == "sam2"
        job = _wait_job(client, sub["id"])
    assert job["status"] == "succeeded"
    assert job["progress"] == {"inputs_done": 2, "inputs_total": 2}
    assert [r["kind"] for r in job["results"]] == ["image", "image"]
    assert job["results"][0]["result"]["model"] == "sam2"
    assert job["results"][1]["source"] == "b.jpg"


def test_job_json_urls_and_base64(monkeypatch):
    app, _, _ = make_app()
    fetched = []

    async def fake_fetch(url):
        fetched.append(url)
        return jpeg()

    app.state.server.jobs._fetch = fake_fetch
    with TestClient(app) as client:
        r = client.post(
            "/jobs",
            json={
                "urls": ["https://example.com/a.jpg"],
                "images_base64": [base64.b64encode(jpeg()).decode()],
            },
        )
        assert r.status_code == 202, r.text
        job = _wait_job(client, r.json()["id"])
    assert fetched == ["https://example.com/a.jpg"]
    assert job["status"] == "succeeded"
    assert len(job["results"]) == 2
    assert job["model"] == "yolov8"


def test_job_partial_and_total_failure():
    app, _, _ = make_app()
    with TestClient(app) as client:
        r = client.post(
            "/jobs",
            files=[
                ("file", ("ok.jpg", jpeg(), "image/jpeg")),
                ("file", ("bad.jpg", b"not an image at all", "image/jpeg")),
            ],
        )
        job = _wait_job(client, r.json()["id"])
        assert job["status"] == "succeeded"
        assert "error" in job["results"][1]
        r = client.post("/jobs", files=[("file", ("bad.jpg", b"junk", "image/jpeg"))])
        job = _wait_job(client, r.json()["id"])
    assert job["status"] == "failed"
    assert job["error"] == "All inputs failed"


def test_job_validation_errors():
    app, _, _ = make_app()
    with TestClient(app) as client:
        assert client.post("/jobs", json={}).status_code == 400
        assert (
            client.post(
                "/jobs", json={"url": "https://x/a.jpg", "model": "nope"}
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/jobs", json={"url": "https://x/a.jpg", "webhook_url": "ftp://x"}
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/jobs", content=b"x", headers={"content-type": "text/plain"}
            ).status_code
            == 415
        )
        assert client.get("/jobs/does-not-exist").status_code == 404


def test_job_queue_bound():
    app, _, _ = make_app()
    jobs = app.state.server.jobs
    jobs.max_pending = 1
    gate = threading.Event()

    async def slow_fetch(url):
        import asyncio

        await asyncio.to_thread(gate.wait, 5)
        return jpeg()

    jobs._fetch = slow_fetch
    with TestClient(app) as client:
        first = client.post("/jobs", json={"url": "https://x/a.jpg"})
        assert first.status_code == 202
        second = client.post("/jobs", json={"url": "https://x/b.jpg"})
        assert second.status_code == 429
        gate.set()
        _wait_job(client, first.json()["id"])


def test_job_cancel_and_list():
    app, _, _ = make_app()
    gate = threading.Event()

    async def slow_fetch(url):
        import asyncio

        await asyncio.to_thread(gate.wait, 5)
        return jpeg()

    app.state.server.jobs._fetch = slow_fetch
    with TestClient(app) as client:
        jid = client.post("/jobs", json={"url": "https://x/a.jpg"}).json()["id"]
        r = client.delete(f"/jobs/{jid}")
        assert r.status_code == 200
        assert r.json()["status"] == "cancelled"
        gate.set()
        listed = client.get("/jobs").json()["jobs"]
        assert listed[0]["id"] == jid
        assert listed[0].get("results") is None


def test_job_webhook_signed():
    app, _, _ = make_app(webhook_secret="whsec")
    jobs = app.state.server.jobs
    jobs.webhook_backoff_s = 0
    calls = []

    async def sender(url, body, headers):
        calls.append((url, body, headers))
        return 500 if len(calls) == 1 else 200  # first attempt fails, retried

    jobs._send = sender
    with TestClient(app) as client:
        r = client.post(
            "/jobs",
            files=[("file", ("a.jpg", jpeg(), "image/jpeg"))],
            data={"webhook_url": "https://hooks.example.com/openeye"},
        )
        jid = r.json()["id"]
        deadline = time.time() + 5
        while time.time() < deadline:
            job = client.get(f"/jobs/{jid}").json()
            if job["webhook"] and job["webhook"]["delivered"]:
                break
            time.sleep(0.02)
    assert len(calls) == 2
    url, body, headers = calls[-1]
    assert url == "https://hooks.example.com/openeye"
    payload = json.loads(body)
    assert payload["event"] == "job.succeeded"
    assert payload["job"]["id"] == jid
    assert payload["job"]["results"][0]["kind"] == "image"
    assert headers["X-OpenEye-Job-Id"] == jid
    ts = headers["X-OpenEye-Timestamp"]
    assert headers["X-OpenEye-Signature"] == sign_webhook("whsec", ts, body)
    assert job["webhook"] == {
        "url": "https://hooks.example.com/openeye",
        "delivered": True,
        "attempts": 2,
        "last_status": 200,
        "last_error": None,
    }


def test_job_webhook_unsigned_without_secret():
    app, _, _ = make_app()
    calls = []

    async def sender(url, body, headers):
        calls.append(headers)
        return 204

    app.state.server.jobs._send = sender
    with TestClient(app) as client:
        r = client.post(
            "/jobs",
            json={
                "images_base64": [base64.b64encode(jpeg()).decode()],
                "webhook_url": "https://hooks.example.com/x",
            },
        )
        _wait_job(client, r.json()["id"])
        deadline = time.time() + 5
        while not calls and time.time() < deadline:
            time.sleep(0.02)
    assert "X-OpenEye-Signature" not in calls[0]


@pytest.mark.asyncio
async def test_default_webhook_sender_refuses_private_addresses():
    app, _, _ = make_app()
    with pytest.raises(ValueError, match="public address"):
        await app.state.server.jobs._http_post("http://127.0.0.1:9/hook", b"{}", {})


def test_job_video(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (32, 24))
    for i in range(7):
        writer.write(np.full((24, 32, 3), i * 30, dtype=np.uint8))
    writer.release()
    app, _, _ = make_app()
    with TestClient(app) as client:
        r = client.post(
            "/jobs",
            files=[("file", ("clip.avi", path.read_bytes(), "video/x-msvideo"))],
            data={"frame_stride": "3", "model": "depth-anything"},
        )
        assert r.status_code == 202, r.text
        job = _wait_job(client, r.json()["id"])
    assert job["status"] == "succeeded", job
    res = job["results"][0]
    assert res["kind"] == "video"
    assert [f["frame"] for f in res["frames"]] == [0, 3, 6]
    assert res["frames"][1]["timestamp_ms"] == 300.0
    assert res["frames"][0]["result"]["model"] == "depth-anything"


def test_jobs_require_auth():
    app, _, _ = make_app(api_key="k")
    with TestClient(app) as client:
        assert client.post("/jobs", json={"url": "https://x/a.jpg"}).status_code == 401
        assert client.get("/jobs").status_code == 401


# ── Streams ─────────────────────────────────────────────────────────


class FakeCap:
    def __init__(self, frames: int | None, opened: bool = True):
        self.frames = frames
        self.opened = opened
        self.n = 0

    def isOpened(self):
        return self.opened

    def read(self):
        if self.frames is not None and self.n >= self.frames:
            return False, None
        self.n += 1
        time.sleep(0.005)
        return True, np.zeros((8, 8, 3), dtype=np.uint8)

    def get(self, prop):
        return 0

    def release(self):
        pass


class FlakySource:
    """Fails to open, then delivers 2 frames and drops, then streams forever."""

    def __init__(self):
        self.opens = 0

    def __call__(self, source):
        self.opens += 1
        if self.opens == 1:
            return FakeCap(0, opened=False)
        if self.opens == 2:
            return FakeCap(2)
        return FakeCap(None)


def _stream_app(**kw):
    factory = FlakySource()
    app, _, _ = make_app(capture_factory=factory, **kw)
    app.state.server.streams.backoff_initial_s = 0.01
    return app, factory


def _wait(pred, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return False


def test_stream_reconnects_and_broadcasts():
    app, factory = _stream_app()
    with TestClient(app) as client:
        r = client.post(
            "/streams",
            json={
                "source": "rtsp://user:pw@cam.local/live",
                "model": "sam2",
                "max_fps": 50,
                "id": "cam1",
            },
        )
        assert r.status_code == 201, r.text
        info = r.json()
        assert info["id"] == "cam1"
        assert info["source"] == "rtsp://***@cam.local/live"  # credentials hidden
        with client.websocket_connect("/ws/streams") as ws:
            msg = ws.receive_json()
        assert msg["type"] == "stream_result"
        assert msg["stream_id"] == "cam1"
        assert msg["model"] == "sam2"
        assert msg["objects"][0]["label"] == "sam2"

        def recovered():
            st = client.get("/streams/cam1").json()
            return st["reconnects"] >= 2 and st["status"] == "running"

        assert _wait(recovered)
        st = client.get("/streams/cam1").json()
        assert st["status"] == "running"
        assert st["frames_processed"] >= 1
        assert factory.opens >= 3
        assert client.get("/streams").json()["streams"][0]["id"] == "cam1"
        assert client.delete("/streams/cam1").status_code == 204
        assert client.get("/streams/cam1").status_code == 404
        assert client.delete("/streams/cam1").status_code == 404


def test_ws_subscribe_receives_stream_results():
    app, _ = _stream_app()
    with TestClient(app) as client:
        client.post("/streams", json={"source": "0", "id": "c0", "max_fps": 50})
        with client.websocket_connect("/ws?subscribe=c0") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "stream_result" and msg["stream_id"] == "c0"
            # the same socket still answers its own frames
            ws.send_text(json.dumps({"action": "unsubscribe"}))
            # drain until the unsubscribe ack
            for _ in range(50):
                m = ws.receive_json()
                if m.get("subscribed", "x") is None:
                    break
            ws.send_text(base64.b64encode(jpeg()).decode())
            for _ in range(50):
                m = ws.receive_json()
                if m.get("type") != "stream_result":
                    break
            assert m["image"]["source"] == "websocket"
        client.delete("/streams/c0")


def test_stream_validation():
    app, _ = _stream_app()
    with TestClient(app) as client:
        assert (
            client.post("/streams", json={"source": "0", "model": "nope"}).status_code
            == 404
        )
        assert (
            client.post("/streams", json={"source": "0", "max_fps": 0}).status_code
            == 422
        )
        client.post("/streams", json={"source": "0", "id": "dup"})
        assert (
            client.post("/streams", json={"source": "0", "id": "dup"}).status_code
            == 400
        )


def test_sources_started_at_startup():
    app, _ = _stream_app(sources=["0"], source_fps=20)
    with TestClient(app) as client:
        streams = client.get("/streams").json()["streams"]
        assert len(streams) == 1
        assert streams[0]["source"] == 0
        assert streams[0]["max_fps"] == 20
        assert _wait(
            lambda: client.get("/streams").json()["streams"][0]["frames_processed"] > 0
        )
    # shutdown stopped it
    assert app.state.server.streams.list() == []


def test_streams_ws_requires_token():
    from starlette.websockets import WebSocketDisconnect

    app, _ = _stream_app(api_key="k")
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/streams") as ws:
                ws.receive_json()
        assert client.post("/streams", json={"source": "0"}).status_code == 401


def test_file_source_ends(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(
        str(path), cv2.VideoWriter_fourcc(*"MJPG"), 100.0, (16, 16)
    )
    for _ in range(5):
        writer.write(np.zeros((16, 16, 3), dtype=np.uint8))
    writer.release()
    app, _, _ = make_app()  # real OpenCV capture
    with TestClient(app) as client:
        client.post("/streams", json={"source": str(path), "id": "f", "max_fps": 100})
        assert _wait(lambda: client.get("/streams/f").json()["status"] == "ended")
        assert client.get("/streams/f").json()["frames_read"] == 5
