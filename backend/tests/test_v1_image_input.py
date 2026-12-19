"""The self-hosted /v1 endpoints accept the same image input as the hosted API:
multipart ``file``, JSON ``image_url``/``image_base64``, or a raw image body."""

from __future__ import annotations

import asyncio
import base64
from io import BytesIO

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from fleet import image_input
from fleet.app import create_fleet_app
from fleet.deps import (
    ApiKeyContext,
    get_api_key_auth,
    get_credits_service,
    get_db,
    get_inference_service,
)
from fleet.routers import v1_api


def _png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, format="PNG")
    return buf.getvalue()


PNG = _png()


class _Credits:
    def __init__(self):
        self.charged = 0
        self.refunded = 0

    async def charge(self, user_id, cost):
        self.charged += cost
        return object()

    async def refund(self, user_id, cost, charge=None):
        self.refunded += cost


class _Inference:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def ensure_available(self, task):
        pass

    async def detect(self, image, confidence=0.25, model="rfdetr-nano"):
        self.calls.append(("detect", {"confidence": confidence, "size": image.size}))
        return {"objects": [], "inference_ms": 1.0, "model": "rfdetr-nano"}

    async def describe(self, image, prompt="Describe what you see in this image."):
        self.calls.append(("describe", {"prompt": prompt}))
        return {"description": "red", "inference_ms": 1.0, "model": "gpt-4o"}


class _RateLimit:
    logged: list[int] = []

    def __init__(self, db):
        pass

    async def check_rate_limit(self, api_key_id, limit):
        return True, limit, 60

    async def log_usage(self, **kw):
        _RateLimit.logged.append(kw["status_code"])


@pytest.fixture()
def env(monkeypatch):
    app = create_fleet_app()
    credits, inference = _Credits(), _Inference()
    _RateLimit.logged = []
    monkeypatch.setattr(v1_api, "RateLimitService", _RateLimit)
    app.dependency_overrides[get_api_key_auth] = lambda: ApiKeyContext(
        api_key_id="k1", user_id="u1", key_prefix="oe_test", rate_limit=60
    )
    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_credits_service] = lambda: credits
    app.dependency_overrides[get_inference_service] = lambda: inference
    yield TestClient(app, raise_server_exceptions=False), credits, inference
    app.dependency_overrides.clear()


def test_multipart_still_works(env):
    client, credits, inference = env
    r = client.post(
        "/v1/detect",
        files={"file": ("a.png", PNG, "image/png")},
        data={"confidence": "0.5"},
    )
    assert r.status_code == 200, r.text
    assert inference.calls == [("detect", {"confidence": 0.5, "size": (8, 8)})]
    assert credits.charged > 0


def test_json_base64(env):
    client, _, inference = env
    b64 = "data:image/png;base64," + base64.b64encode(PNG).decode()
    r = client.post("/v1/detect", json={"image_base64": b64, "confidence": 0.4})
    assert r.status_code == 200, r.text
    assert inference.calls[0][1]["confidence"] == 0.4


def test_raw_body_with_query_option(env):
    client, _, inference = env
    r = client.post(
        "/v1/detect?confidence=0.7", content=PNG, headers={"content-type": "image/png"}
    )
    assert r.status_code == 200, r.text
    assert inference.calls[0][1]["confidence"] == 0.7


def test_describe_json_prompt(env):
    client, _, inference = env
    r = client.post(
        "/v1/describe",
        json={"image_base64": base64.b64encode(PNG).decode(), "prompt": "colour?"},
    )
    assert r.status_code == 200, r.text
    assert inference.calls == [("describe", {"prompt": "colour?"})]


def test_bad_option_is_rejected_before_charging(env):
    client, credits, inference = env
    r = client.post(
        "/v1/detect",
        json={"image_base64": base64.b64encode(PNG).decode(), "confidence": 3},
    )
    assert r.status_code == 400
    assert credits.charged == 0 and not inference.calls
    assert _RateLimit.logged == [400]


@pytest.mark.parametrize(
    "kwargs,status",
    [
        ({"content": b"hello", "headers": {"content-type": "text/plain"}}, 415),
        ({"json": {}}, 400),
        ({"json": [1]}, 400),
        ({"content": b"{", "headers": {"content-type": "application/json"}}, 400),
        ({"json": {"image_url": "http://127.0.0.1/x.png"}}, 400),
        ({"content": b"notanimage", "headers": {"content-type": "image/png"}}, 400),
    ],
)
def test_rejections_cost_nothing(env, kwargs, status):
    client, credits, _ = env
    r = client.post("/v1/detect", **kwargs)
    assert r.status_code == status, r.text
    assert credits.charged == 0


@pytest.mark.parametrize(
    "host,private",
    [
        ("localhost", True),
        ("127.0.0.1", True),
        ("10.1.2.3", True),
        ("169.254.169.254", True),
        ("100.64.0.1", True),
        ("[::1]", True),
        ("::ffff:10.0.0.1", True),
        ("fd00::1", True),
        ("metadata.google.internal", True),
        ("8.8.8.8", False),
        ("example.com", False),
    ],
)
def test_is_private_host(host, private):
    assert image_input.is_private_host(host) is private


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _public(host):
    return ["93.184.216.34"]


def test_url_fetch_follows_public_redirects():
    def handler(req: httpx.Request):
        if req.url.path == "/a":
            return httpx.Response(302, headers={"location": "/b.png"})
        return httpx.Response(200, content=PNG)

    data = asyncio.run(
        image_input.load_image_args(
            {"image_url": "https://img.example/a"},
            client=_client(handler),
            resolve=_public,
        )
    )
    assert data == PNG


def test_url_fetch_refuses_redirect_to_private():
    def handler(req: httpx.Request):
        return httpx.Response(
            302, headers={"location": "http://169.254.169.254/latest/meta-data"}
        )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            image_input.load_image_args(
                {"image_url": "https://img.example/a"},
                client=_client(handler),
                resolve=_public,
            )
        )
    assert exc.value.status_code == 400


def test_url_fetch_refuses_host_resolving_to_private():
    async def private(host):
        return ["10.0.0.5"]

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            image_input.load_image_args(
                {"image_url": "https://rebind.example/x.png"},
                client=_client(lambda r: httpx.Response(200, content=PNG)),
                resolve=private,
            )
        )
    assert exc.value.status_code == 400


def test_url_fetch_caps_size(monkeypatch):
    monkeypatch.setattr(image_input, "MAX_IMAGE_BYTES", 10)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            image_input.load_image_args(
                {"image_url": "https://img.example/big.png"},
                client=_client(lambda r: httpx.Response(200, content=b"x" * 100)),
                resolve=_public,
            )
        )
    assert exc.value.status_code == 413


def test_url_fetch_connects_to_the_checked_address():
    """DNS rebinding: the connection goes to the address that passed the check,
    with the original Host header and TLS SNI, not to a fresh DNS answer."""
    seen = []

    def handler(req: httpx.Request):
        seen.append(
            (req.url.host, req.headers["host"], req.extensions.get("sni_hostname"))
        )
        return httpx.Response(200, content=PNG)

    data = asyncio.run(
        image_input.load_image_args(
            {"image_url": "https://img.example:8443/a.png"},
            client=_client(handler),
            resolve=_public,
        )
    )
    assert data == PNG
    assert seen == [("93.184.216.34", "img.example:8443", "img.example")]
