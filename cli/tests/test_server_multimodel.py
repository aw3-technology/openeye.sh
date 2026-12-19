"""Multi-model serving, /models, hot reload, auth, Prometheus, config reload,
OpenAPI docs (features 18, 19, 22, 23, 26)."""

from __future__ import annotations

import asyncio
import json
import threading

import pytest
from serving_helpers import Loader, NamedAdapter, jpeg, make_app
from starlette.testclient import TestClient


def _predict(client, model=None, headers=None):
    params = {"model": model} if model else None
    return client.post(
        "/predict",
        params=params,
        files={"file": ("a.jpg", jpeg(), "image/jpeg")},
        headers=headers or {},
    )


# ── 18/19: lazy loading, model param, /models ───────────────────────


def test_lazy_load_on_first_request():
    app, loader, _ = make_app()
    client = TestClient(app)
    body = client.get("/models").json()
    assert body["default"] == "yolov8"
    assert body["served"] == ["yolov8", "sam2", "depth-anything"]
    assert body["loaded"] == ["yolov8"]
    assert loader.loaded == []

    r = _predict(client, "sam2")
    assert r.status_code == 200
    data = r.json()
    assert data["model"] == "sam2"
    assert data["task"] == "segmentation"
    assert data["objects"][0]["label"] == "sam2"
    assert loader.loaded == ["sam2"]

    # second request reuses the loaded instance
    _predict(client, "sam2")
    assert loader.loaded == ["sam2"]
    assert set(client.get("/models").json()["loaded"]) == {"yolov8", "sam2"}


def test_default_model_unchanged_without_param():
    app, loader, primary = make_app()
    r = _predict(TestClient(app))
    assert r.status_code == 200
    assert r.json()["model"] == "yolov8"
    assert primary.calls == 1
    assert loader.loaded == []


def test_unknown_model_404():
    app, _, _ = make_app()
    r = _predict(TestClient(app), "nope")
    assert r.status_code == 404
    assert "not served" in r.json()["error"]


def test_load_failure_503():
    app, _, _ = make_app(loader=Loader(fail={"sam2"}))
    client = TestClient(app)
    r = _predict(client, "sam2")
    assert r.status_code == 503
    entry = next(
        m for m in client.get("/models").json()["models"] if m["name"] == "sam2"
    )
    assert "boom" in entry["last_error"]


def test_lru_eviction_with_max_loaded():
    app, loader, primary = make_app(max_loaded=2)
    client = TestClient(app)
    _predict(client, "sam2")
    _predict(client, "depth-anything")  # evicts sam2 (LRU, primary is pinned)
    loaded = client.get("/models").json()["loaded"]
    assert set(loaded) == {"yolov8", "depth-anything"}
    assert loader.instances["sam2"][0].unloaded is True
    assert primary.unloaded is False
    _predict(client, "sam2")  # reloads, evicts depth-anything
    assert loader.loaded == ["sam2", "depth-anything", "sam2"]
    assert set(client.get("/models").json()["loaded"]) == {"yolov8", "sam2"}


def test_max_loaded_one_is_a_soft_cap():
    """The pinned primary can't go, so another model loads for its request
    and is released afterwards."""
    app, loader, _ = make_app(max_loaded=1)
    client = TestClient(app)
    assert _predict(client, "sam2").json()["model"] == "sam2"
    assert client.get("/models").json()["loaded"] == ["yolov8"]
    assert loader.instances["sam2"][0].unloaded is True


def test_load_unload_endpoints():
    app, loader, _ = make_app()
    client = TestClient(app)
    assert client.post("/models/sam2/load").json() == {"model": "sam2", "loaded": True}
    assert "sam2" in client.get("/models").json()["loaded"]
    assert client.delete("/models/sam2").json()["loaded"] is False
    assert loader.instances["sam2"][0].unloaded
    assert client.delete("/models/yolov8").status_code == 409
    assert client.post("/models/nope/load").status_code == 404


def test_single_model_app_has_models_endpoint(app_client):
    body = app_client.get("/models").json()
    assert body["served"] == ["fake-model"]
    assert body["loaded"] == ["fake-model"]


def test_v1_detect_accepts_model(monkeypatch):
    app, _, _ = make_app()
    client = TestClient(app)
    r = client.post(
        "/v1/detect",
        files={"file": ("a.jpg", jpeg(), "image/jpeg")},
        data={"model": "depth-anything"},
        headers={"Authorization": "Bearer oe_test"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["model"] == "depth-anything"


def test_ws_model_query_param():
    app, _, _ = make_app()
    client = TestClient(app)
    import base64

    with client.websocket_connect("/ws?model=sam2") as ws:
        ws.send_text(base64.b64encode(jpeg()).decode())
        assert ws.receive_json()["model"] == "sam2"
        ws.send_text("ping")
        assert ws.receive_text() == "pong"
        ws.send_text(json.dumps({"action": "model", "model": "depth-anything"}))
        assert ws.receive_json() == {"model": "depth-anything"}
        ws.send_text(base64.b64encode(jpeg()).decode())
        assert ws.receive_json()["model"] == "depth-anything"


def test_health_lists_models():
    app, _, _ = make_app()
    body = TestClient(app).get("/health").json()
    assert body["model"] == "yolov8"
    assert body["models"] == ["yolov8", "sam2", "depth-anything"]
    assert body["loaded_models"] == ["yolov8"]
    assert body["auth_required"] is False


# ── OpenAPI ─────────────────────────────────────────────────────────


def test_openapi_documents_params_and_schemas():
    app, _, _ = make_app()
    spec = TestClient(app).get("/openapi.json").json()
    predict = spec["paths"]["/predict"]["post"]
    params = {p["name"] for p in predict["parameters"]}
    assert {"model", "prompt"} <= params
    ok = predict["responses"]["200"]["content"]["application/json"]["schema"]
    assert ok["$ref"].endswith("/PredictionResult")
    assert "404" in predict["responses"] and "503" in predict["responses"]
    assert spec["paths"]["/models"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].endswith("/ModelsResponse")
    assert "/jobs" in spec["paths"] and "/jobs/{job_id}" in spec["paths"]
    assert "/streams" in spec["paths"]
    assert "/models/{name}/reload" in spec["paths"]
    detect_props = spec["paths"]["/v1/detect"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]["schema"]["properties"]
    assert "model" in detect_props
    schemes = spec["components"]["securitySchemes"]
    assert schemes["BearerAuth"]["scheme"] == "bearer"
    assert schemes["ApiKeyHeader"]["name"] == "X-API-Key"
    for name in ("PredictionResult", "ModelsResponse", "JobResponse", "StreamInfo"):
        assert name in spec["components"]["schemas"]


# ── 26: hot reload ──────────────────────────────────────────────────


def test_reload_swaps_instance():
    app, loader, _ = make_app()
    client = TestClient(app)
    _predict(client, "sam2")
    old = loader.instances["sam2"][0]
    r = client.post("/models/sam2/reload")
    assert r.status_code == 200
    assert r.json()["reloaded"] is True
    assert old.unloaded
    new = loader.instances["sam2"][1]
    _predict(client, "sam2")
    assert new.calls == 1


def test_reload_primary_updates_state_adapter():
    app, loader, primary = make_app()
    client = TestClient(app)
    assert client.post("/models/yolov8/reload").status_code == 200
    assert app.state.server.adapter is loader.instances["yolov8"][0]
    assert primary.unloaded
    assert _predict(client).json()["model"] == "yolov8"


@pytest.mark.asyncio
async def test_reload_does_not_drop_in_flight_requests():
    """A request running on the old instance completes; the old instance is
    released only afterwards."""
    from openeye_ai.server.inference import predict_image
    from PIL import Image

    app, loader, _ = make_app()
    state = app.state.server
    await state.models.ensure_loaded("sam2")
    old = loader.instances["sam2"][0]
    started, release = threading.Event(), threading.Event()

    def slow_predict(img):
        started.set()
        release.wait(5)
        return {"objects": [], "inference_ms": 1.0, "tag": "old"}

    old.predict = slow_predict
    img = Image.new("RGB", (4, 4))
    in_flight = asyncio.create_task(predict_image(state, img, model="sam2"))
    await asyncio.to_thread(started.wait, 5)

    result = await state.models.reload("sam2")
    assert result["in_flight_on_old"] == 1
    assert old.unloaded is False  # still serving

    # new requests are routed to the new instance immediately
    assert state.models.current_adapter("sam2") is loader.instances["sam2"][1]

    release.set()
    data, name, _ = await in_flight
    assert data["tag"] == "old"
    assert old.unloaded is True


# ── 22: auth ────────────────────────────────────────────────────────


def test_auth_required_on_routes_but_not_health():
    app, _, _ = make_app(api_key="s3cret")
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/health").json()["auth_required"] is True
    assert client.get("/openapi.json").status_code == 200
    r = _predict(client)
    assert r.status_code == 401
    assert "Missing API key" in r.json()["detail"]
    assert _predict(client, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert (
        _predict(client, headers={"Authorization": "Bearer s3cret"}).status_code == 200
    )
    assert _predict(client, headers={"X-API-Key": "s3cret"}).status_code == 200
    assert client.get("/models").status_code == 401
    assert client.get("/metrics").status_code == 401
    assert client.get("/config", headers={"X-API-Key": "s3cret"}).status_code == 200


def test_auth_v1_uses_server_key():
    """With --api-key the /v1 routes accept that key even without the oe_ prefix."""
    app, _, _ = make_app(api_key="s3cret")
    client = TestClient(app)
    r = client.post(
        "/v1/detect",
        files={"file": ("a.jpg", jpeg(), "image/jpeg")},
        headers={"Authorization": "Bearer s3cret"},
    )
    assert r.status_code == 200, r.text


def test_auth_cors_preflight_and_401_has_cors_headers():
    app, _, _ = make_app(api_key="s3cret")
    client = TestClient(app)
    pre = client.options(
        "/predict",
        headers={
            "Origin": "https://openeye.sh",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == "https://openeye.sh"
    r = client.get("/models", headers={"Origin": "https://openeye.sh"})
    assert r.status_code == 401
    assert r.headers["access-control-allow-origin"] == "https://openeye.sh"


def test_auth_websocket_query_token():
    from starlette.websockets import WebSocketDisconnect

    app, _, _ = make_app(api_key="s3cret")
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws") as ws:
            ws.receive_text()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?token=wrong") as ws:
            ws.receive_text()
    with client.websocket_connect("/ws?token=s3cret") as ws:
        ws.send_text("ping")
        assert ws.receive_text() == "pong"
    with client.websocket_connect("/ws", headers={"X-API-Key": "s3cret"}) as ws:
        ws.send_text("ping")
        assert ws.receive_text() == "pong"


def test_no_key_means_open(app_client, tiny_image_bytes):
    r = app_client.post(
        "/predict", files={"file": ("a.jpg", tiny_image_bytes, "image/jpeg")}
    )
    assert r.status_code == 200


def test_serve_warns_on_public_bind_without_key(tmp_openeye_home, monkeypatch):
    import sys

    from openeye_ai.cli import app as cli_app
    from typer.testing import CliRunner

    serve_mod = sys.modules["openeye_ai.commands.inference.serve"]
    monkeypatch.setattr(
        serve_mod, "get_model_info", lambda m: {"name": m, "task": "detection"}
    )
    monkeypatch.setattr(serve_mod, "is_downloaded", lambda m: True)
    monkeypatch.setattr(serve_mod, "get_adapter", lambda m: NamedAdapter(m))
    monkeypatch.delenv("OPENEYE_SERVER_API_KEY", raising=False)
    runs = []
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: runs.append(kw))
    runner = CliRunner()
    r = runner.invoke(cli_app, ["serve", "yolov8", "--host", "0.0.0.0"])
    assert r.exit_code == 0, r.output
    assert "without an API key" in r.output
    assert runs[0]["host"] == "0.0.0.0"

    r = runner.invoke(cli_app, ["serve", "yolov8"])
    assert "without an API key" not in r.output
    assert runs[1]["host"] == "127.0.0.1"

    r = runner.invoke(
        cli_app, ["serve", "yolov8,sam2", "--host", "0.0.0.0", "--api-key", "k"]
    )
    assert r.exit_code == 0, r.output
    assert "without an API key" not in r.output


def test_serve_multi_model_rejects_unknown(tmp_openeye_home, monkeypatch):
    import sys

    from openeye_ai.cli import app as cli_app
    from typer.testing import CliRunner

    serve_mod = sys.modules["openeye_ai.commands.inference.serve"]

    def info(m):
        if m == "bogus":
            raise KeyError("Unknown model 'bogus'")
        return {"name": m, "task": "detection"}

    monkeypatch.setattr(serve_mod, "get_model_info", info)
    monkeypatch.setattr(serve_mod, "is_downloaded", lambda m: True)
    r = CliRunner().invoke(cli_app, ["serve", "yolov8,bogus"])
    assert r.exit_code == 1
    assert "bogus" in r.output


# ── 23: Prometheus ──────────────────────────────────────────────────


def test_metrics_prometheus_and_json():
    app, _, _ = make_app()
    client = TestClient(app)
    _predict(client, "sam2")
    prom = client.get("/metrics")
    assert prom.status_code == 200
    assert prom.headers["content-type"].startswith("text/plain")
    text = prom.text
    assert "openeye_requests_total" in text
    assert 'openeye_inference_duration_seconds_count{model="sam2"}' in text
    assert "openeye_models_loaded" in text
    assert "openeye_inference_queue_depth" in text
    assert 'endpoint="/predict"' in text
    assert client.get("/metrics?format=prometheus").text.startswith("#")
    assert "openeye_models_loaded" in client.get("/metrics/prometheus").text
    js = client.get("/metrics?format=json").json()
    assert js["models"]["served"] == ["yolov8", "sam2", "depth-anything"]
    assert js["inference"]["sam2"]["count"] >= 1
    assert "queue" in js and "jobs" in js and "streams" in js
    assert client.get("/metrics?format=xml").status_code == 422


def test_metrics_label_uses_route_template():
    app, _, _ = make_app()
    client = TestClient(app)
    client.get("/jobs/abc123")
    text = client.get("/metrics").text
    assert 'endpoint="/jobs/{job_id}"' in text
    assert "/jobs/abc123" not in text


# ── 26: config hot reload ───────────────────────────────────────────


def test_put_config_backward_compatible_and_server_section():
    app, _, _ = make_app()
    client = TestClient(app)
    r = client.put("/config", json={"vlm_model": "x/y"})
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert client.get("/config").json() == {"vlm_model": "x/y"}

    r = client.put(
        "/config",
        json={
            "vlm_model": "a/b",
            "server": {"max_batch": 4, "batch_window_ms": 2, "max_loaded": 2},
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["applied"]["server"]["max_batch"] == 4
    state = app.state.server
    assert state.inference_queue.max_batch == 4
    assert state.models.max_loaded == 2
    assert client.get("/config").json() == {"vlm_model": "a/b"}


def test_config_change_served_models():
    app, _, _ = make_app(models=("yolov8", "sam2"))
    app.state.server.model_info_fn = lambda n: {"name": n, "task": "depth"}
    client = TestClient(app)
    _predict(client, "sam2")
    r = client.put("/config", json={"server": {"models": ["yolov8", "depth-anything"]}})
    assert r.status_code == 200, r.text
    applied = r.json()["applied"]["server"]
    assert applied["models_added"] == ["depth-anything"]
    assert applied["models_removed"] == ["sam2"]
    assert _predict(client, "sam2").status_code == 404
    assert _predict(client, "depth-anything").status_code == 200


def test_config_file_reload(tmp_path):
    cfg = tmp_path / "serve.yaml"
    cfg.write_text("runtime:\n  vlm_model: one/model\nserver:\n  max_batch: 2\n")
    app, _, _ = make_app(config_path=str(cfg))
    client = TestClient(app)
    r = client.post("/config/reload")
    assert r.status_code == 200, r.text
    assert client.get("/config").json() == {"vlm_model": "one/model"}
    assert app.state.server.inference_queue.max_batch == 2

    cfg.write_text("vlm_model: two/model\n")
    app.state.server.reload_config_file()  # what SIGHUP does
    assert client.get("/config").json() == {"vlm_model": "two/model"}


def test_config_reload_without_file_409():
    app, _, _ = make_app()
    assert TestClient(app).post("/config/reload").status_code == 409


def test_governance_change_resets_pipeline():
    app, _, _ = make_app()
    state = app.state.server
    state.pipeline = object()
    state.governance_engine = object()
    state.apply_config({"governance_config": "/tmp/policy.yaml"})
    assert state.pipeline is None and state.governance_engine is None


def test_sighup_handler_reloads(tmp_path, monkeypatch):
    import signal
    import sys

    if not hasattr(signal, "SIGHUP"):
        pytest.skip("no SIGHUP on this platform")
    serve_mod = sys.modules["openeye_ai.commands.inference.serve"]
    cfg = tmp_path / "c.yaml"
    cfg.write_text("vlm_model: before\n")
    app, _, _ = make_app(config_path=str(cfg))
    state = app.state.server
    previous = signal.getsignal(signal.SIGHUP)
    try:
        serve_mod._install_sighup(state)
        cfg.write_text("vlm_model: after\n")
        signal.raise_signal(signal.SIGHUP)
        assert state.runtime_config == {"vlm_model": "after"}
    finally:
        signal.signal(signal.SIGHUP, previous)


def test_serve_passes_options_to_create_app(tmp_openeye_home, monkeypatch, tmp_path):
    import sys

    import openeye_ai.server.app as app_mod
    import uvicorn
    from openeye_ai.cli import app as cli_app
    from typer.testing import CliRunner

    serve_mod = sys.modules["openeye_ai.commands.inference.serve"]
    monkeypatch.setattr(
        serve_mod, "get_model_info", lambda m: {"name": m, "task": "detection"}
    )
    monkeypatch.setattr(serve_mod, "is_downloaded", lambda m: True)
    monkeypatch.setattr(serve_mod, "get_adapter", lambda m: NamedAdapter(m))
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: None)
    seen = {}
    real = app_mod.create_app

    def spy(*a, **kw):
        seen.update(kw)
        return real(*a, **kw)

    monkeypatch.setattr(app_mod, "create_app", spy)
    pytest.importorskip("grpc")
    r = CliRunner().invoke(
        cli_app,
        [
            "serve",
            "yolov8,sam2,depth-anything",
            "--max-loaded",
            "2",
            "--max-batch",
            "8",
            "--batch-window-ms",
            "3",
            "--grpc-port",
            "50999",
            "--source",
            "rtsp://cam/1",
            "--source",
            "0",
            "--webhook-secret",
            "w",
            "--job-workers",
            "3",
        ],
    )
    assert r.exit_code == 0, r.output
    assert seen["models"] == ["yolov8", "sam2", "depth-anything"]
    assert seen["max_loaded"] == 2 and seen["max_batch"] == 8
    assert seen["batch_window_ms"] == 3.0
    assert seen["grpc_port"] == 50999 and seen["grpc_host"] == "127.0.0.1"
    assert seen["sources"] == ["rtsp://cam/1", "0"]
    assert seen["webhook_secret"] == "w" and seen["job_workers"] == 3
    assert callable(seen["loader"])


def test_auth_query_token_only_on_ws_and_sse():
    """?token= works for SSE GET */stream routes (EventSource), not other HTTP."""
    app, _, _ = make_app(api_key="s3cret")
    client = TestClient(app)
    assert client.get("/models?token=s3cret").status_code == 401
    # Any status but 401 means auth passed (the route may 404 if not mounted).
    assert client.get("/agent/stream?token=wrong").status_code == 401
    assert client.get("/agent/stream?token=s3cret").status_code != 401


def test_no_sighup_platform_uses_http_reload(tmp_openeye_home, monkeypatch, tmp_path):
    """Windows has no signal.SIGHUP: serve must still start with --config, skip
    the handler, and point at POST /config/reload."""
    import signal
    import sys

    import uvicorn
    from openeye_ai.cli import app as cli_app
    from typer.testing import CliRunner

    serve_mod = sys.modules["openeye_ai.commands.inference.serve"]
    monkeypatch.setattr(
        serve_mod, "get_model_info", lambda m: {"name": m, "task": "detection"}
    )
    monkeypatch.setattr(serve_mod, "is_downloaded", lambda m: True)
    monkeypatch.setattr(serve_mod, "get_adapter", lambda m: NamedAdapter(m))
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: None)
    if hasattr(signal, "SIGHUP"):
        monkeypatch.delattr(signal, "SIGHUP")
    cfg = tmp_path / "c.yaml"
    cfg.write_text("vlm_model: x\n")
    r = CliRunner(env={"COLUMNS": "200"}).invoke(
        cli_app, ["serve", "yolov8", "--config", str(cfg)]
    )
    assert r.exit_code == 0, r.output
    assert "POST /config/reload" in r.output
    assert "kill -HUP" not in r.output


def test_v1_models_lists_every_served_model():
    app, _, _ = make_app(api_key="s3cret")
    client = TestClient(app)
    r = client.get("/v1/models", headers={"Authorization": "Bearer s3cret"})
    assert r.status_code == 200, r.text
    models = {m["name"]: m for m in r.json()["models"]}
    assert set(models) == {"yolov8", "sam2", "depth-anything"}
    assert models["yolov8"]["default"] and models["yolov8"]["loaded"]
    assert not models["sam2"]["loaded"]
    assert all("task" in m and "credits_per_call" in m for m in models.values())


def test_v1_models_still_needs_server_key_when_set():
    app, _, _ = make_app(api_key="s3cret")
    assert TestClient(app).get("/v1/models").status_code == 401
