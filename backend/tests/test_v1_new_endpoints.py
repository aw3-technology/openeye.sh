"""/v1 model choice, grounded detection, segment, ocr and embed; the internal
GPU-host router; and the inference helpers. All models are faked: no weights,
no network."""

from __future__ import annotations

import asyncio
import base64
import json
from io import BytesIO
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from fleet.app import create_fleet_app
from fleet.deps import (
    ApiKeyContext,
    get_api_key_auth,
    get_credits_service,
    get_db,
    get_inference_service,
)
from fleet.routers import v1_api
from fleet.services import inference_service as inf
from fleet.services.inference_service import InferenceService, ModelUnavailable
from fleet.services.rate_limit_service import RateLimitService


def _png(size=(8, 6)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, "red").save(buf, format="PNG")
    return buf.getvalue()


PNG = _png()
B64 = base64.b64encode(PNG).decode()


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
        self.unavailable: set[str] = set()
        self.fail_with: Exception | None = None

    def ensure_available(self, task):
        if task in self.unavailable:
            raise ModelUnavailable(f"{task} isn't available on this server")

    async def _ret(self, name, kw, result):
        self.calls.append((name, kw))
        if self.fail_with:
            raise self.fail_with
        return {**result, "inference_ms": 1.0}

    async def detect(self, image, confidence=0.25, model="rfdetr-nano"):
        return await self._ret(
            "detect",
            {"confidence": confidence, "model": model},
            {"model": model, "objects": []},
        )

    async def detect_grounded(self, image, classes, confidence=0.1):
        return await self._ret(
            "grounded",
            {"classes": classes, "confidence": confidence},
            {"model": "owlv2", "objects": [], "classes": classes},
        )

    async def depth(self, image):
        return await self._ret(
            "depth", {}, {"model": "depth-anything-v2", "depth_map": ""}
        )

    async def segment(self, image, boxes=None, points=None, model="sam2"):
        return await self._ret(
            "segment", {"boxes": boxes, "points": points}, {"model": model, "masks": []}
        )

    async def ocr(self, image):
        return await self._ret(
            "ocr", {}, {"model": "rapidocr", "text": "hi", "lines": []}
        )

    async def embed(self, image=None, texts=None):
        return await self._ret(
            "embed",
            {"image": image is not None, "texts": texts},
            {"model": "clip-vit-b-32", "embeddings": []},
        )


class _RateLimit:
    logged: list[dict] = []

    def __init__(self, db):
        pass

    async def check_rate_limit(self, api_key_id, limit):
        return True, limit, 60

    async def log_usage(self, **kw):
        _RateLimit.logged.append(kw)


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


# ── /v1/detect model + prompt ─────────────────────────────────


def test_detect_model_choice(env):
    client, credits, inference = env
    r = client.post("/v1/detect", json={"image_base64": B64, "model": "rfdetr-small"})
    assert r.status_code == 200, r.text
    assert inference.calls == [
        ("detect", {"confidence": 0.25, "model": "rfdetr-small"})
    ]
    assert r.json()["credits_used"] == 1 and credits.charged == 1
    assert _RateLimit.logged[-1]["model"] == "rfdetr-small"


def test_detect_default_model_unchanged(env):
    client, _, inference = env
    client.post("/v1/detect", files={"file": ("a.png", PNG, "image/png")})
    assert inference.calls[0][1]["model"] == "rfdetr-nano"


def test_detect_unknown_model_is_400_and_uncharged(env):
    client, credits, inference = env
    r = client.post("/v1/detect", json={"image_base64": B64, "model": "yolov99"})
    assert r.status_code == 400
    assert "rfdetr-nano" in r.json()["detail"]
    assert credits.charged == 0 and not inference.calls


def test_grounded_detect_cost_and_classes(env):
    client, credits, inference = env
    r = client.post(
        "/v1/detect", json={"image_base64": B64, "prompt": "red car. dog, dog"}
    )
    assert r.status_code == 200, r.text
    assert inference.calls == [
        ("grounded", {"classes": ["red car", "dog"], "confidence": 0.1})
    ]
    assert r.json()["credits_used"] == 3 and credits.charged == 3


def test_grounded_detect_rejects_detector_model(env):
    client, credits, _ = env
    r = client.post(
        "/v1/detect",
        json={"image_base64": B64, "prompt": "cat", "model": "rfdetr-small"},
    )
    assert r.status_code == 400 and credits.charged == 0


def test_too_many_prompt_classes(env):
    client, credits, _ = env
    prompt = ",".join(f"c{i}" for i in range(33))
    r = client.post("/v1/detect", json={"image_base64": B64, "prompt": prompt})
    assert r.status_code == 400 and credits.charged == 0


def test_unavailable_task_is_503_before_charging(env):
    client, credits, inference = env
    inference.unavailable.add("grounded_detect")
    r = client.post("/v1/detect", json={"image_base64": B64, "prompt": "cat"})
    assert r.status_code == 503
    assert credits.charged == 0 and not inference.calls
    assert _RateLimit.logged[-1]["status_code"] == 503


def test_model_unavailable_while_running_is_refunded(env):
    client, credits, inference = env
    inference.fail_with = ModelUnavailable("weights missing")
    r = client.post("/v1/ocr", json={"image_base64": B64})
    assert r.status_code == 503
    assert credits.charged == 2 and credits.refunded == 2


# ── /v1/segment ───────────────────────────────────────────────


def test_segment_boxes_and_points(env):
    client, credits, inference = env
    r = client.post(
        "/v1/segment",
        json={
            "image_base64": B64,
            "boxes": [{"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}],
            "points": [{"x": 0.3, "y": 0.3, "label": 1}],
        },
    )
    assert r.status_code == 200, r.text
    assert inference.calls[0][1]["boxes"] == [{"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}]
    assert inference.calls[0][1]["points"] == [{"x": 0.3, "y": 0.3, "label": 1}]
    assert credits.charged == 4


def test_segment_multipart_json_fields(env):
    client, _, inference = env
    r = client.post(
        "/v1/segment",
        files={"file": ("a.png", PNG, "image/png")},
        data={"points": json.dumps([{"x": 0.5, "y": 0.5, "label": 0}])},
    )
    assert r.status_code == 200, r.text
    assert inference.calls[0][1]["points"][0]["label"] == 0


@pytest.mark.parametrize(
    "body",
    [
        {"boxes": [{"x": 0.5, "y": 0.5, "w": 0.8, "h": 0.1}]},  # past the edge
        {"boxes": [{"x": 0, "y": 0}]},
        {"boxes": [{"x": 0, "y": 0, "w": 0.1, "h": 0.1}] * 17},
        {"points": [{"x": 2, "y": 0.5, "label": 1}]},
        {"points": [{"x": 0.2, "y": 0.5, "label": 3}]},
        {"model": "sam9"},
    ],
)
def test_segment_validation(env, body):
    client, credits, inference = env
    r = client.post("/v1/segment", json={"image_base64": B64, **body})
    assert r.status_code == 400, r.text
    assert credits.charged == 0 and not inference.calls


# ── /v1/ocr and /v1/embed ─────────────────────────────────────


def test_ocr(env):
    client, credits, _ = env
    r = client.post("/v1/ocr", content=PNG, headers={"content-type": "image/png"})
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "hi" and credits.charged == 2


def test_embed_text_only(env):
    client, credits, inference = env
    r = client.post("/v1/embed", json={"texts": ["a cat", "a dog"], "text": "a car"})
    assert r.status_code == 200, r.text
    assert inference.calls == [
        ("embed", {"image": False, "texts": ["a cat", "a dog", "a car"]})
    ]
    assert r.json()["credits_used"] == 3 and credits.charged == 3


def test_embed_image_and_text_multipart(env):
    client, credits, inference = env
    r = client.post(
        "/v1/embed",
        files={"file": ("a.png", PNG, "image/png")},
        data={"texts": json.dumps(["a red square"])},
    )
    assert r.status_code == 200, r.text
    assert inference.calls == [("embed", {"image": True, "texts": ["a red square"]})]
    assert credits.charged == 2


def test_embed_needs_an_input(env):
    client, credits, _ = env
    assert client.post("/v1/embed", json={}).status_code == 400
    assert client.post("/v1/embed", json={"texts": ["x" * 1001]}).status_code == 400
    assert client.post("/v1/embed", json={"texts": ["a"] * 33}).status_code == 400
    assert credits.charged == 0


# ── /v1/models and /v1/usage ──────────────────────────────────


def test_models_catalog(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr(
        v1_api, "missing_packages", lambda task: ["x"] if task == "ocr" else []
    )
    models = {m["id"]: m for m in client.get("/v1/models").json()}
    for mid in (
        "rfdetr-nano",
        "rfdetr-small",
        "rfdetr-medium",
        "rfdetr-base",
        "owlv2",
        "depth-anything-v2",
        "sam2",
        "rapidocr",
        "clip-vit-b-32",
    ):
        assert mid in models
    assert not any("yolo" in mid for mid in models)
    assert (
        models["rfdetr-nano"]["default"] is True
        and models["rfdetr-small"]["default"] is False
    )
    assert models["owlv2"]["credits_per_call"] == 3
    assert models["owlv2"]["endpoint"] == "/v1/detect"
    assert models["sam2"]["task"] == "segmentation"
    assert models["rapidocr"]["available"] is False
    assert models["clip-vit-b-32"]["available"] is True


class _Query:
    def __init__(self, rows):
        self.rows = rows

    def __getattr__(self, name):
        return lambda *a, **k: self

    def execute(self):
        return SimpleNamespace(data=self.rows, count=len(self.rows))


class _FakeDb:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _Query(self.tables[name])


def test_usage_breakdown_per_key_and_endpoint():
    db = _FakeDb(
        {
            "api_usage_log": [
                {
                    "api_key_id": "k1",
                    "endpoint": "/v1/detect",
                    "credits_used": 1,
                    "status_code": 200,
                },
                {
                    "api_key_id": "k1",
                    "endpoint": "/v1/detect",
                    "credits_used": 0,
                    "status_code": 400,
                },
                {
                    "api_key_id": "k2",
                    "endpoint": "/v1/ocr",
                    "credits_used": 2,
                    "status_code": 200,
                },
                {
                    "api_key_id": None,
                    "endpoint": "/mcp/detect",
                    "credits_used": 1,
                    "status_code": 200,
                },
            ],
            "api_keys": [{"id": "k1", "name": "CI", "key_prefix": "oe_ab"}],
        }
    )
    out = asyncio.run(RateLimitService(db).get_usage_breakdown("u1"))
    assert out["endpoints"]["/v1/detect"] == {"requests": 1, "credits": 1, "errors": 1}
    keys = {k["api_key_id"]: k for k in out["by_api_key"]}
    assert keys["k1"]["name"] == "CI" and keys["k1"]["errors"] == 1
    assert keys["k2"]["by_endpoint"] == {"/v1/ocr": {"requests": 1, "credits": 2}}
    assert keys[None]["requests"] == 1
    assert out["by_api_key"][0]["api_key_id"] == "k2"  # most credits first


# ── /internal/infer ───────────────────────────────────────────


@pytest.fixture()
def internal(monkeypatch):
    app = create_fleet_app()
    inference = _Inference()
    app.dependency_overrides[get_inference_service] = lambda: inference
    yield TestClient(app, raise_server_exceptions=False), inference, monkeypatch
    app.dependency_overrides.clear()


AUTH = {"Authorization": "Bearer s3cret"}


def test_internal_is_404_without_token(internal):
    client, inference, monkeypatch = internal
    monkeypatch.delenv("OPENEYE_INTERNAL_TOKEN", raising=False)
    r = client.post("/internal/infer/detect", json={"image_base64": B64}, headers=AUTH)
    assert r.status_code == 404 and not inference.calls


def test_internal_rejects_bad_token(internal):
    client, inference, monkeypatch = internal
    monkeypatch.setenv("OPENEYE_INTERNAL_TOKEN", "s3cret")
    r = client.post(
        "/internal/infer/detect",
        json={"image_base64": B64},
        headers={"Authorization": "Bearer no"},
    )
    assert r.status_code == 401 and not inference.calls


def test_internal_dispatch(internal):
    client, inference, monkeypatch = internal
    monkeypatch.setenv("OPENEYE_INTERNAL_TOKEN", "s3cret")
    r = client.post(
        "/internal/infer/grounded_detect",
        json={
            "image_base64": B64,
            "options": {"classes": ["cat", "dog"], "confidence": 0.2},
        },
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert "credits_used" not in r.json()
    assert inference.calls == [
        ("grounded", {"classes": ["cat", "dog"], "confidence": 0.2})
    ]

    r = client.post(
        "/internal/infer/detect",
        json={"image_base64": B64, "options": {"model": "rfdetr-medium"}},
        headers=AUTH,
    )
    assert r.json()["model"] == "rfdetr-medium"

    r = client.post(
        "/internal/infer/embed", json={"options": {"texts": ["hi"]}}, headers=AUTH
    )
    assert r.status_code == 200
    assert inference.calls[-1] == ("embed", {"image": False, "texts": ["hi"]})


def test_internal_errors(internal):
    client, inference, monkeypatch = internal
    monkeypatch.setenv("OPENEYE_INTERNAL_TOKEN", "s3cret")
    r = client.post("/internal/infer/nope", json={}, headers=AUTH)
    assert r.status_code == 404
    r = client.post("/internal/infer/depth", json={}, headers=AUTH)
    assert r.status_code == 400 and r.json()["detail"]
    r = client.post(
        "/internal/infer/segment",
        json={"image_base64": B64, "options": {"points": [{"x": 5, "y": 0}]}},
        headers=AUTH,
    )
    assert r.status_code == 400
    inference.unavailable.add("ocr")
    r = client.post("/internal/infer/ocr", json={"image_base64": B64}, headers=AUTH)
    assert r.status_code == 503 and "ocr" in r.json()["error"]


# ── Inference helpers and service with faked models ───────────


def test_ensure_available_names_missing_packages(monkeypatch):
    monkeypatch.setattr(inf, "missing_packages", lambda task: ["rapidocr_onnxruntime"])
    with pytest.raises(ModelUnavailable, match="rapidocr_onnxruntime"):
        inf.ensure_available("ocr")


def test_png_size_caps_longest_side():
    assert inf.png_size(4000, 2000) == (1024, 512)
    assert inf.png_size(640, 480) == (640, 480)


def test_encode_mask():
    m = np.zeros((6, 8), bool)
    m[1:3, 2:6] = True
    entry = inf.encode_mask(m, (8, 6))
    assert entry["bbox"] == {"x": 0.25, "y": 0.1667, "w": 0.5, "h": 0.3333}
    assert entry["area"] == round(8 / 48, 4)
    png = Image.open(BytesIO(base64.b64decode(entry["mask"])))
    assert png.size == (8, 6) and set(np.unique(np.asarray(png))) == {0, 255}
    assert inf.encode_mask(np.zeros((6, 8), bool), (8, 6)) is None


def test_depth_result_resizes_and_reports_stats():
    image = Image.new("RGB", (2048, 1024))
    raw = np.linspace(0, 10, 64 * 32, dtype=np.float32).reshape(32, 64)
    out = inf.depth_result(raw, image, 0.0)
    assert out["stats"]["min"] == 0 and out["stats"]["max"] == 10
    assert (out["depth_map_width"], out["depth_map_height"]) == (1024, 512)
    png = Image.open(BytesIO(base64.b64decode(out["depth_map"])))
    assert png.size == (1024, 512) and png.mode == "L"
    arr = np.asarray(png)
    assert arr[0, 0] < arr[-1, -1]  # larger raw (closer) is brighter
    assert out["width"] == 2048 and out["depth_map_format"] == "png"


def _with_fake(monkeypatch, getter, model):
    monkeypatch.setattr(inf, "ensure_available", lambda task: None)
    monkeypatch.setattr(inf, getter, lambda *a: model)


def test_service_ocr(monkeypatch):
    engine = lambda arr: ([[[[0, 0], [4, 0], [4, 3], [0, 3]], "HELLO", 0.98]], 0.01)  # noqa: E731
    _with_fake(monkeypatch, "_get_ocr", engine)
    out = asyncio.run(InferenceService().ocr(Image.new("RGB", (8, 6))))
    assert out["text"] == "HELLO"
    assert out["lines"][0]["bbox"] == {"x": 0.0, "y": 0.0, "w": 0.5, "h": 0.5}


def test_service_segment_box_prompt(monkeypatch):
    seen = {}
    mask = np.zeros((6, 8), bool)
    mask[:3, :4] = True

    def sam(image, boxes=None, points=None, labels=None):
        seen.update(boxes=boxes, points=points)
        return [(mask, 0.9)]

    _with_fake(monkeypatch, "_get_sam", sam)
    out = asyncio.run(
        InferenceService().segment(
            Image.new("RGB", (8, 6)), boxes=[{"x": 0, "y": 0, "w": 0.5, "h": 0.5}]
        )
    )
    assert seen["boxes"] == [[0, 0, 4.0, 3.0]] and seen["points"] is None
    assert out["masks"][0]["score"] == 0.9 and out["masks"][0]["area"] == 0.25


def test_service_segment_everything_dedupes_grid(monkeypatch):
    a = np.zeros((6, 8), bool)
    a[:3, :4] = True
    b = np.zeros((6, 8), bool)
    b[3:, 4:] = True

    def sam(image, boxes=None, points=None, labels=None):
        assert boxes is None and len(points) == inf.SAM_GRID**2
        # duplicates of a, one b, one low-confidence and one empty mask
        return [
            (a, 0.95),
            (a.copy(), 0.9),
            (b, 0.8),
            (b, 0.5),
            (np.zeros_like(a), 0.99),
        ]

    _with_fake(monkeypatch, "_get_sam", sam)
    out = asyncio.run(InferenceService().segment(Image.new("RGB", (8, 6))))
    assert [m["score"] for m in out["masks"]] == [0.95, 0.8]


def test_segment_does_not_use_ultralytics():
    assert inf._REQUIREMENTS["segment"] == ("transformers", "torch")
    import inspect

    assert "ultralytics" not in inspect.getsource(inf._get_sam)


def test_service_detect_maps_rfdetr_output(monkeypatch):
    monkeypatch.setattr(inf, "ensure_available", lambda task: None)
    seen = {}

    class FakeDetector:
        def predict(self, image, threshold):
            seen["threshold"] = threshold
            return SimpleNamespace(
                xyxy=np.array([[0.0, 0.0, 2.0, 2.0], [1.0, 1.0, 5.0, 4.0]]),
                class_id=np.array([90, 1]),
                confidence=np.array([0.6, 0.9]),
            )

    monkeypatch.setattr(inf, "_get_detector", lambda model: FakeDetector())
    out = asyncio.run(
        InferenceService().detect(
            Image.new("RGB", (4, 4)), confidence=0.4, model="rfdetr-small"
        )
    )
    assert seen["threshold"] == 0.4
    assert out["model"] == "rfdetr-small"
    # COCO category ids -> names, sorted by confidence, boxes clipped and normalized.
    assert [o["label"] for o in out["objects"]] == ["person", "toothbrush"]
    assert out["objects"][0]["bbox"] == {"x": 0.25, "y": 0.25, "w": 0.75, "h": 0.75}


def test_service_detect_unknown_model_never_loads(monkeypatch):
    monkeypatch.setattr(inf, "ensure_available", lambda task: None)
    with pytest.raises(ValueError):
        asyncio.run(
            InferenceService().detect(Image.new("RGB", (4, 4)), model="yolov99")
        )


def test_model_load_failure_is_unavailable():
    def boom():
        raise OSError("no weights")

    with pytest.raises(ModelUnavailable, match="no weights"):
        inf._cached("test:boom", boom)
