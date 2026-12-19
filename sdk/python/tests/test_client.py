"""Unit tests with httpx.MockTransport: no network."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from openeye_client import (
    AsyncOpenEye,
    AuthenticationError,
    BadRequestError,
    ConflictError,
    InsufficientCreditsError,
    NotAvailableError,
    OpenEye,
    RateLimitError,
    ServerError,
)
from openeye_client import ConnectionError as OEConnectionError

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16

DETECT = {
    "model": "rfdetr-nano",
    "objects": [{"label": "cat", "confidence": 0.9, "bbox": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}}],
    "image": {"width": 640, "height": 480},
    "inference_ms": 12.5,
    "credits_used": 1,
}


class Recorder:
    """A MockTransport handler that records requests and replays queued responses."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if callable(r):
            return r(request)
        if isinstance(r, Exception):
            raise r
        status, body, *rest = r
        headers = rest[0] if rest else {}
        return httpx.Response(status, json=body, headers=headers)


def client(rec: Recorder, **kw) -> OpenEye:
    c = OpenEye(api_key="oe_test", http_client=httpx.Client(transport=httpx.MockTransport(rec)), **kw)
    c._sleep = lambda s: None
    return c


def aclient(rec: Recorder, **kw) -> AsyncOpenEye:
    async def nosleep(s):
        return None

    c = AsyncOpenEye(api_key="oe_test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(rec)), **kw)
    c._sleep = nosleep
    return c


def body(req: httpx.Request):
    return json.loads(req.content)


# ── request shapes ───────────────────────────────────────────


def test_detect_multipart_bytes_and_headers():
    rec = Recorder((200, DETECT))
    res = client(rec).detect(PNG, confidence=0.5, model="rfdetr-small")
    req = rec.requests[0]
    assert req.method == "POST" and req.url == "https://openeye.sh/v1/detect"
    assert req.headers["authorization"] == "Bearer oe_test"
    assert req.headers["user-agent"].startswith("openeye-client-python/")
    assert req.headers["content-type"].startswith("multipart/form-data")
    raw = req.content
    assert b'name="file"' in raw and b"image/png" in raw
    assert b'name="confidence"\r\n\r\n0.5' in raw and b'name="model"\r\n\r\nrfdetr-small' in raw
    assert b"prompt" not in raw
    assert "idempotency-key" not in req.headers
    assert res.model == "rfdetr-nano" and res.objects[0].label == "cat"
    assert res.objects[0].bbox.w == 0.3 and res.image.width == 640 and res.credits_used == 1
    assert res.raw is not None and res.raw["inference_ms"] == 12.5


def test_detect_from_path_and_file(tmp_path):
    p = tmp_path / "cat.jpg"
    p.write_bytes(JPEG)
    rec = Recorder((200, DETECT))
    c = client(rec)
    c.detect(str(p))
    with open(p, "rb") as fh:
        c.detect(fh)
    for req in rec.requests:
        assert b'filename="cat.jpg"' in req.content and b"image/jpeg" in req.content


def test_detect_url_json_with_prompt():
    rec = Recorder((200, {**DETECT, "model": "owlv2", "prompt": "red car, dog", "classes": ["red car", "dog"]}))
    res = client(rec).detect(image_url="https://example.com/a.jpg", prompt="red car, dog")
    assert body(rec.requests[0]) == {"image_url": "https://example.com/a.jpg", "prompt": "red car, dog"}
    assert res.classes == ["red car", "dog"] and res.prompt == "red car, dog"


def test_image_source_validation():
    c = client(Recorder((200, DETECT)))
    with pytest.raises(ValueError):
        c.detect()
    with pytest.raises(ValueError):
        c.detect(PNG, image_url="https://x/y.png")
    with pytest.raises(ValueError):
        c.detect("https://x/y.png")


def test_depth_parses_stats_and_png():
    png = base64.b64encode(PNG).decode()
    rec = Recorder(
        (
            200,
            {
                "model": "depth-anything-v2",
                "depth_map": png,
                "depth_map_format": "png",
                "depth_map_width": 1024,
                "depth_map_height": 768,
                "stats": {"min": 0.1, "max": 9, "mean": 3, "median": 2.5, "p5": 0.2, "p95": 8},
                "image": {"width": 4000, "height": 3000},
                "width": 4000,
                "height": 3000,
                "inference_ms": 80,
                "credits_used": 2,
                "future_field": True,
            },
        )
    )
    res = client(rec).depth(upload_id="v1-uploads/u/abc.jpg")
    assert body(rec.requests[0]) == {"upload_id": "v1-uploads/u/abc.jpg"}
    assert res.depth_png_bytes() == PNG and res.stats.p95 == 8 and res.depth_map_width == 1024
    assert res.raw["future_field"] is True


def test_describe_prompt():
    rec = Recorder((200, {"model": "qwen", "description": "a cat", "credits_used": 3}))
    res = client(rec).describe(image_url="https://e.com/c.png", prompt="what?")
    assert body(rec.requests[0])["prompt"] == "what?" and res.description == "a cat"


def test_segment_boxes_from_detect_bbox_and_points_multipart():
    det = client(Recorder((200, DETECT))).detect(PNG)
    mask = base64.b64encode(PNG).decode()
    rec = Recorder((200, {"model": "sam2", "masks": [{"bbox": {"x": 0, "y": 0, "w": 1, "h": 1}, "area": 0.5, "score": 0.97, "mask": mask}]}))
    res = client(rec).segment(PNG, boxes=[det.objects[0].bbox], points=[{"x": 0.5, "y": 0.5, "label": 1}])
    raw = rec.requests[0].content
    assert b'name="boxes"\r\n\r\n[{"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}]' in raw
    assert b'name="points"\r\n\r\n[{"x": 0.5, "y": 0.5, "label": 1}]' in raw
    assert res.masks[0].png_bytes() == PNG and res.masks[0].score == 0.97


def test_segment_json_boxes():
    rec = Recorder((200, {"model": "sam2", "masks": []}))
    client(rec).segment(image_url="https://e.com/a.png", boxes=[{"x": 0, "y": 0, "w": 1, "h": 1}])
    assert body(rec.requests[0])["boxes"] == [{"x": 0, "y": 0, "w": 1, "h": 1}]


def test_ocr():
    rec = Recorder((200, {"model": "rapidocr", "text": "a\nb", "lines": [{"text": "a", "confidence": 0.9, "bbox": None}, {"text": "b", "confidence": None, "bbox": {"x": 0, "y": 0, "w": 1, "h": 1}}]}))
    res = client(rec).ocr(image_url="https://e.com/a.png")
    assert rec.requests[0].url.path == "/v1/ocr"
    assert res.text == "a\nb" and res.lines[0].bbox is None and res.lines[1].confidence is None


def test_embed_texts_only_and_with_image():
    emb = {"model": "clip-vit-b-32", "dimensions": 2, "embeddings": [{"type": "image", "index": 0, "embedding": [1, 0]}, {"type": "text", "index": 0, "embedding": [0, 1]}], "credits_used": 2}
    rec = Recorder((200, emb))
    c = client(rec)
    c.embed(texts=["a cat"])
    assert body(rec.requests[0]) == {"texts": ["a cat"]}
    res = c.embed(PNG, texts=["a cat"])
    assert b'name="texts"\r\n\r\n["a cat"]' in rec.requests[1].content
    assert res.image_embedding == [1.0, 0.0] and res.text_embeddings == [[0.0, 1.0]]
    with pytest.raises(ValueError):
        c.embed()
    with pytest.raises(TypeError):
        c.embed(texts="oops")  # type: ignore[arg-type]


def test_batch_items_and_parsing():
    rec = Recorder(
        (
            200,
            {
                "task": "detect",
                "results": [
                    {"index": 0, "ok": True, "status": 200, "result": DETECT},
                    {"index": 1, "ok": False, "status": 400, "error": "bad image"},
                    {"index": 2, "ok": True, "status": 200, "result": DETECT},
                ],
                "succeeded": 2,
                "failed": 1,
                "credits_used": 2,
                "credits_full_price": 3,
            },
        )
    )
    res = client(rec).batch("detect", ["https://e.com/a.jpg", PNG, {"upload_id": "v1-uploads/u/x.png", "confidence": 0.7}], confidence=0.3, idempotency_key="k1")
    sent = body(rec.requests[0])
    assert sent["task"] == "detect" and sent["confidence"] == 0.3
    assert sent["items"][0] == {"image_url": "https://e.com/a.jpg"}
    assert base64.b64decode(sent["items"][1]["image_base64"]) == PNG
    assert sent["items"][2] == {"upload_id": "v1-uploads/u/x.png", "confidence": 0.7}
    assert rec.requests[0].headers["idempotency-key"] == "k1"
    assert res.succeeded == 2 and res.results[0].result.objects[0].label == "cat"
    assert not res.results[1].ok and res.results[1].error == "bad image"


def test_models_and_usage_get():
    rec = Recorder(
        (200, [{"id": "rfdetr-nano", "name": "RF-DETR Nano", "task": "detection", "endpoint": "/v1/detect", "credits_per_call": 1, "available": True, "default": True}]),
        (
            200,
            {
                "balance": 10,
                "total_requests": 3,
                "total_credits_used": 4,
                "by_endpoint": {"/v1/detect": 3},
                "endpoints": {"/v1/detect": {"requests": 3, "credits": 3, "errors": 1}},
                "by_api_key": [{"api_key_id": "k", "name": "ci", "key_prefix": "oe_ab", "requests": 3, "credits": 3, "errors": 1, "by_endpoint": {"/v1/detect": {"requests": 3, "credits": 3}}}],
                "current_api_key_id": "k",
            },
        ),
    )
    c = client(rec)
    models = c.models()
    assert models[0].default and models[0].endpoint == "/v1/detect"
    u = c.usage(days=7)
    assert rec.requests[1].url.params["days"] == "7"
    assert u.endpoints["/v1/detect"].errors == 1 and u.by_api_key[0].by_endpoint["/v1/detect"].credits == 3
    assert u.current_api_key_id == "k" and u.balance == 10


def test_api_key_from_env(monkeypatch):
    monkeypatch.setenv("OPENEYE_API_KEY", "oe_env")
    rec = Recorder((200, []))
    c = OpenEye(http_client=httpx.Client(transport=httpx.MockTransport(rec)), base_url="http://localhost:8000/")
    c.models()
    assert rec.requests[0].headers["authorization"] == "Bearer oe_env"
    assert str(rec.requests[0].url) == "http://localhost:8000/v1/models"


# ── errors ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "status,cls",
    [(400, BadRequestError), (401, AuthenticationError), (402, InsufficientCreditsError), (409, ConflictError), (413, BadRequestError), (422, BadRequestError), (429, RateLimitError), (500, ServerError), (501, NotAvailableError), (503, NotAvailableError)],
)
def test_error_mapping(status, cls):
    rec = Recorder((status, {"error": "nope"}, {"Retry-After": "7"}))
    with pytest.raises(cls) as ei:
        client(rec).detect(PNG)
    assert ei.value.status == status and ei.value.message == "nope"
    if cls is RateLimitError:
        assert ei.value.retry_after == 7.0
    assert len(rec.requests) == 1  # unkeyed POSTs never retry


def test_fastapi_detail_errors():
    rec = Recorder((402, {"detail": "Insufficient credits"}))
    with pytest.raises(InsufficientCreditsError, match="Insufficient credits"):
        client(rec).detect(PNG)


# ── retries ──────────────────────────────────────────────────


def test_get_retries_on_503_then_succeeds_honoring_retry_after():
    rec = Recorder((503, {"error": "busy"}, {"Retry-After": "2"}), (200, []))
    c = client(rec)
    slept = []
    c._sleep = slept.append
    assert c.models() == []
    assert len(rec.requests) == 2 and slept == [2.0]


def test_keyed_post_retries_with_same_key():
    rec = Recorder((429, {"error": "slow"}), (502, {"error": "bad gw"}), (200, DETECT))
    res = client(rec).detect(PNG, idempotency_key="abc")
    assert res.objects and len(rec.requests) == 3
    assert {r.headers["idempotency-key"] for r in rec.requests} == {"abc"}


def test_retries_give_up_after_max_retries():
    rec = Recorder((504, {"error": "timeout"}))
    with pytest.raises(ServerError):
        client(rec, max_retries=1).models()
    assert len(rec.requests) == 2


def test_connection_error_retry_only_when_safe():
    rec = Recorder(httpx.ConnectError("down"))
    with pytest.raises(OEConnectionError):
        client(rec).detect(PNG)
    assert len(rec.requests) == 1
    rec2 = Recorder(httpx.ConnectError("down"), (200, []))
    assert client(rec2).models() == [] and len(rec2.requests) == 2


# ── uploads ──────────────────────────────────────────────────


def _upload_flow():
    def handler(req: httpx.Request):
        if req.url.path == "/v1/uploads":
            return httpx.Response(
                200,
                json={
                    "upload_id": "v1-uploads/u/1.png",
                    "upload_url": "https://blob.example/put?sig=1",
                    "method": "PUT",
                    "headers": {"content-type": "image/png"},
                    "max_bytes": 20971520,
                    "expires_at": "2026-12-20T00:00:00Z",
                },
            )
        if req.url.host == "blob.example":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200, json=DETECT)

    return Recorder(handler)


BIG = PNG + b"\x00" * (4 * 1024 * 1024)


def test_large_image_auto_uploads():
    rec = _upload_flow()
    client(rec).detect(BIG, confidence=0.4)
    up, put, det = rec.requests
    assert body(up) == {"content_type": "image/png", "size": len(BIG)}
    assert put.method == "PUT" and put.url.host == "blob.example"
    assert "authorization" not in put.headers and put.headers["content-type"] == "image/png"
    assert put.content == BIG
    assert body(det) == {"confidence": 0.4, "upload_id": "v1-uploads/u/1.png"}


def test_explicit_upload_and_too_large():
    rec = _upload_flow()
    assert client(rec).upload(PNG) == "v1-uploads/u/1.png"
    with pytest.raises(ValueError):
        client(rec).detect(PNG + b"\x00" * (21 * 1024 * 1024))


def test_upload_put_failure_raises():
    def handler(req):
        if req.url.path == "/v1/uploads":
            return httpx.Response(200, json={"upload_id": "x", "upload_url": "https://blob.example/p", "headers": {}})
        return httpx.Response(403, text="expired")

    with pytest.raises(BadRequestError, match="Upload failed"):
        client(Recorder(handler)).upload(PNG)


# ── async ────────────────────────────────────────────────────


async def test_async_detect_and_retry():
    rec = Recorder((503, {"error": "busy"}), (200, DETECT))
    c = aclient(rec)
    res = await c.detect(PNG, idempotency_key="k")
    assert res.objects[0].label == "cat" and len(rec.requests) == 2
    await c.aclose()


async def test_async_errors_and_auto_upload():
    c = aclient(Recorder((401, {"error": "Invalid API key"})))
    with pytest.raises(AuthenticationError):
        await c.usage()
    rec = _upload_flow()
    async with aclient(rec) as c2:
        await c2.ocr(BIG)
    assert [r.url.path for r in rec.requests] == ["/v1/uploads", "/put", "/v1/ocr"]


async def test_async_all_endpoints_paths():
    rec = Recorder(lambda req: httpx.Response(200, json=[] if req.method == "GET" and req.url.path.endswith("models") else {"task": "embed", "results": []}))
    c = aclient(rec)
    await c.depth(image_url="https://e/a.png")
    await c.describe(image_url="https://e/a.png")
    await c.segment(image_url="https://e/a.png")
    await c.embed(texts=["x"])
    await c.batch("embed", ["https://e/a.png"])
    await c.models()
    await c.usage()
    assert [r.url.path for r in rec.requests] == ["/v1/depth", "/v1/describe", "/v1/segment", "/v1/embed", "/v1/batch", "/v1/models", "/v1/usage"]
