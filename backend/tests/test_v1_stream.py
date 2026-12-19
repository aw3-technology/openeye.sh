"""/v1/stream runs the model the client configured, billed and logged as that model."""

from __future__ import annotations

import base64
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from fleet.app import create_fleet_app
from fleet.deps import (
    ApiKeyContext,
    get_credits_service,
    get_db,
    get_inference_service,
)
from fleet.routers import v1_stream


def _frame() -> str:
    buf = BytesIO()
    Image.new("RGB", (4, 4), "blue").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


class _Credits:
    def __init__(self):
        self.charges: list[int] = []

    async def charge(self, user_id, cost):
        self.charges.append(cost)
        return object()

    async def refund(self, *a, **kw):
        pass


class _Inference:
    def __init__(self):
        self.calls: list[tuple] = []

    async def detect(self, image, confidence=0.25):
        self.calls.append(("detect", confidence))
        return {"objects": [], "inference_ms": 1.0}

    async def depth(self, image):
        self.calls.append(("depth",))
        return {"depth_map": "x", "inference_ms": 1.0}

    async def describe(self, image, prompt="Describe what you see in this image."):
        self.calls.append(("describe", prompt))
        return {"description": "blue", "inference_ms": 1.0}


class _RateLimit:
    logged: list[str] = []

    def __init__(self, db):
        pass

    async def check_rate_limit(self, *a):
        return True, 59, 60

    async def log_usage(self, **kw):
        _RateLimit.logged.append(kw["model"])


@pytest.fixture()
def env(monkeypatch):
    app = create_fleet_app()
    credits, inference = _Credits(), _Inference()
    _RateLimit.logged = []
    monkeypatch.setattr(v1_stream, "RateLimitService", _RateLimit)
    monkeypatch.setattr(
        v1_stream,
        "lookup_api_key",
        lambda db, key: ApiKeyContext(user_id="u1", api_key_id="k1", key_prefix="oe_t"),
    )
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_credits_service] = lambda: credits
    app.dependency_overrides[get_inference_service] = lambda: inference
    yield TestClient(app), credits, inference
    app.dependency_overrides.clear()


def test_stream_dispatches_on_configured_model(env):
    client, credits, inference = env
    with client.websocket_connect("/v1/stream") as ws:
        ws.send_json({"api_key": "oe_testkey"})
        assert ws.receive_json() == {"status": "authenticated"}

        ws.send_text(_frame())
        assert "objects" in ws.receive_json()

        ws.send_text('{"model": "depth"}')
        assert ws.receive_json()["model"] == "depth"
        ws.send_text(_frame())
        assert ws.receive_json()["depth_map"] == "x"

        ws.send_text('{"model": "describe", "prompt": "what colour?"}')
        ws.receive_json()
        ws.send_text(_frame())
        assert ws.receive_json()["description"] == "blue"

    assert inference.calls == [
        ("detect", 0.25),
        ("depth",),
        ("describe", "what colour?"),
    ]
    assert credits.charges == [1, 2, 3]
    assert _RateLimit.logged == ["rfdetr-nano", "depth-anything-v2", "gpt-4o"]


def test_stream_rejects_bad_config(env):
    client, credits, _ = env
    with client.websocket_connect("/v1/stream") as ws:
        ws.send_json({"api_key": "oe_testkey"})
        ws.receive_json()
        ws.send_text('{"confidence": 5}')
        assert "Invalid config" in ws.receive_json()["error"]
        ws.send_text('{"model": "sam"}')
        assert "Unsupported model" in ws.receive_json()["error"]
    assert credits.charges == []
