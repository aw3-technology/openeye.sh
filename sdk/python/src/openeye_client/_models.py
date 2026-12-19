"""Typed results. Every model keeps the raw response dict in ``.raw`` so fields
added to the API later are still reachable."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


def _f(v: Any) -> Optional[float]:
    return None if v is None else float(v)


def _i(v: Any, default: int = 0) -> int:
    return default if v is None else int(v)


@dataclass
class BBox:
    """Normalized 0-1, top-left origin."""

    x: float
    y: float
    w: float
    h: float

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> Optional["BBox"]:
        if not d:
            return None
        return cls(float(d.get("x", 0)), float(d.get("y", 0)), float(d.get("w", 0)), float(d.get("h", 0)))

    def to_dict(self) -> Dict[str, float]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}


@dataclass
class ImageSize:
    width: int
    height: int

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> Optional["ImageSize"]:
        if not d:
            return None
        return cls(_i(d.get("width")), _i(d.get("height")))


@dataclass
class Detection:
    label: str
    confidence: float
    bbox: Optional[BBox]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Detection":
        return cls(str(d.get("label", "")), float(d.get("confidence", 0)), BBox.from_dict(d.get("bbox")), d)


@dataclass
class DetectResult:
    model: str
    objects: List[Detection]
    image: Optional[ImageSize]
    inference_ms: Optional[float]
    credits_used: Optional[int]
    prompt: Optional[str] = None
    classes: Optional[List[str]] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DetectResult":
        return cls(
            model=str(d.get("model", "")),
            objects=[Detection.from_dict(o) for o in d.get("objects") or []],
            image=ImageSize.from_dict(d.get("image")),
            inference_ms=_f(d.get("inference_ms")),
            credits_used=d.get("credits_used"),
            prompt=d.get("prompt"),
            classes=d.get("classes"),
            raw=d,
        )


@dataclass
class DepthStats:
    min: float
    max: float
    mean: float
    median: float
    p5: float
    p95: float

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> Optional["DepthStats"]:
        if not d:
            return None
        return cls(*(float(d.get(k, 0)) for k in ("min", "max", "mean", "median", "p5", "p95")))


@dataclass
class DepthResult:
    model: str
    depth_map: str
    depth_map_format: str
    stats: Optional[DepthStats]
    image: Optional[ImageSize]
    inference_ms: Optional[float]
    credits_used: Optional[int]
    encoding: Optional[str] = None
    depth_map_width: Optional[int] = None
    """Pixel size of the PNG (longest side capped at 1024, input aspect ratio kept)."""
    depth_map_height: Optional[int] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DepthResult":
        return cls(
            model=str(d.get("model", "")),
            depth_map=str(d.get("depth_map", "")),
            depth_map_format=str(d.get("depth_map_format", "png")),
            stats=DepthStats.from_dict(d.get("stats")),
            image=ImageSize.from_dict(d.get("image")),
            inference_ms=_f(d.get("inference_ms")),
            credits_used=d.get("credits_used"),
            encoding=d.get("encoding"),
            depth_map_width=d.get("depth_map_width"),
            depth_map_height=d.get("depth_map_height"),
            raw=d,
        )

    def depth_png_bytes(self) -> bytes:
        """The depth map as PNG bytes (8-bit grayscale, brighter = closer)."""
        return base64.b64decode(self.depth_map)

    def save_depth_png(self, path: str) -> None:
        with open(path, "wb") as fh:
            fh.write(self.depth_png_bytes())


@dataclass
class DescribeResult:
    model: str
    description: str
    image: Optional[ImageSize]
    inference_ms: Optional[float]
    credits_used: Optional[int]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DescribeResult":
        return cls(
            str(d.get("model", "")),
            str(d.get("description", "")),
            ImageSize.from_dict(d.get("image")),
            _f(d.get("inference_ms")),
            d.get("credits_used"),
            d,
        )


@dataclass
class Mask:
    bbox: Optional[BBox]
    area: float
    score: Optional[float]
    mask: str
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Mask":
        return cls(BBox.from_dict(d.get("bbox")), float(d.get("area", 0)), _f(d.get("score")), str(d.get("mask", "")), d)

    def png_bytes(self) -> bytes:
        """The mask as PNG bytes (0/255 grayscale, image aspect ratio, longest side <= 1024 px)."""
        return base64.b64decode(self.mask)


@dataclass
class SegmentResult:
    model: str
    masks: List[Mask]
    image: Optional[ImageSize]
    inference_ms: Optional[float]
    credits_used: Optional[int]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SegmentResult":
        return cls(
            str(d.get("model", "")),
            [Mask.from_dict(m) for m in d.get("masks") or []],
            ImageSize.from_dict(d.get("image")),
            _f(d.get("inference_ms")),
            d.get("credits_used"),
            d,
        )


@dataclass
class OcrLine:
    text: str
    confidence: Optional[float]
    bbox: Optional[BBox]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "OcrLine":
        return cls(str(d.get("text", "")), _f(d.get("confidence")), BBox.from_dict(d.get("bbox")), d)


@dataclass
class OcrResult:
    model: str
    text: str
    lines: List[OcrLine]
    image: Optional[ImageSize]
    inference_ms: Optional[float]
    credits_used: Optional[int]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "OcrResult":
        return cls(
            str(d.get("model", "")),
            str(d.get("text", "")),
            [OcrLine.from_dict(x) for x in d.get("lines") or []],
            ImageSize.from_dict(d.get("image")),
            _f(d.get("inference_ms")),
            d.get("credits_used"),
            d,
        )


@dataclass
class Embedding:
    type: str
    index: int
    embedding: List[float]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Embedding":
        return cls(str(d.get("type", "")), _i(d.get("index")), [float(x) for x in d.get("embedding") or []], d)


@dataclass
class EmbedResult:
    model: str
    dimensions: int
    embeddings: List[Embedding]
    inference_ms: Optional[float]
    credits_used: Optional[int]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "EmbedResult":
        return cls(
            str(d.get("model", "")),
            _i(d.get("dimensions")),
            [Embedding.from_dict(e) for e in d.get("embeddings") or []],
            _f(d.get("inference_ms")),
            d.get("credits_used"),
            d,
        )

    @property
    def image_embedding(self) -> Optional[List[float]]:
        return next((e.embedding for e in self.embeddings if e.type == "image"), None)

    @property
    def text_embeddings(self) -> List[List[float]]:
        return [e.embedding for e in self.embeddings if e.type == "text"]


_RESULT_TYPES = {
    "detect": DetectResult,
    "depth": DepthResult,
    "describe": DescribeResult,
    "segment": SegmentResult,
    "ocr": OcrResult,
    "embed": EmbedResult,
}


@dataclass
class BatchItemResult:
    index: int
    ok: bool
    status: int
    result: Any = None
    """The task's typed result (DetectResult, ...) when ``ok``."""
    error: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any], task: str) -> "BatchItemResult":
        ok = bool(d.get("ok"))
        result = d.get("result")
        parser = _RESULT_TYPES.get(task)
        if ok and isinstance(result, dict) and parser is not None:
            result = parser.from_dict(result)
        return cls(_i(d.get("index")), ok, _i(d.get("status"), 200 if ok else 0), result, d.get("error"), d)


@dataclass
class BatchResult:
    task: str
    results: List[BatchItemResult]
    succeeded: int
    failed: int
    credits_used: int
    credits_full_price: Optional[int]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BatchResult":
        task = str(d.get("task", ""))
        return cls(
            task,
            [BatchItemResult.from_dict(r, task) for r in d.get("results") or []],
            _i(d.get("succeeded")),
            _i(d.get("failed")),
            _i(d.get("credits_used")),
            d.get("credits_full_price"),
            d,
        )


@dataclass
class Model:
    id: str
    name: str
    task: str
    credits_per_call: int
    available: bool
    description: str = ""
    endpoint: Optional[str] = None
    default: bool = False
    provider: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Model":
        return cls(
            id=str(d.get("id", "")),
            name=str(d.get("name", "")),
            task=str(d.get("task", "")),
            credits_per_call=_i(d.get("credits_per_call")),
            available=bool(d.get("available", False)),
            description=str(d.get("description", "")),
            endpoint=d.get("endpoint"),
            default=bool(d.get("default", False)),
            provider=d.get("provider"),
            raw=d,
        )


@dataclass
class EndpointUsage:
    requests: int
    credits: int
    errors: int = 0
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "EndpointUsage":
        return cls(_i(d.get("requests")), _i(d.get("credits")), _i(d.get("errors")), d)


@dataclass
class ApiKeyUsage:
    api_key_id: Optional[str]
    name: Optional[str]
    key_prefix: Optional[str]
    requests: int
    credits: int
    errors: int
    by_endpoint: Dict[str, EndpointUsage]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ApiKeyUsage":
        return cls(
            d.get("api_key_id"),
            d.get("name"),
            d.get("key_prefix"),
            _i(d.get("requests")),
            _i(d.get("credits")),
            _i(d.get("errors")),
            {k: EndpointUsage.from_dict(v) for k, v in (d.get("by_endpoint") or {}).items()},
            d,
        )


@dataclass
class Usage:
    balance: Optional[float]
    electrum_balance: Optional[float]
    total_requests: int
    total_credits_used: int
    by_endpoint: Dict[str, int]
    daily_credits: Dict[str, int]
    endpoints: Dict[str, EndpointUsage]
    by_api_key: List[ApiKeyUsage]
    current_api_key_id: Optional[str]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Usage":
        return cls(
            balance=d.get("balance"),
            electrum_balance=d.get("electrum_balance"),
            total_requests=_i(d.get("total_requests", d.get("total_calls"))),
            total_credits_used=_i(d.get("total_credits_used", d.get("credits_used"))),
            by_endpoint=dict(d.get("by_endpoint") or {}),
            daily_credits=dict(d.get("daily_credits") or {}),
            endpoints={k: EndpointUsage.from_dict(v) for k, v in (d.get("endpoints") or {}).items()},
            by_api_key=[ApiKeyUsage.from_dict(k) for k in d.get("by_api_key") or []],
            current_api_key_id=d.get("current_api_key_id"),
            raw=d,
        )


@dataclass
class Upload:
    upload_id: str
    upload_url: str
    method: str
    headers: Dict[str, str]
    max_bytes: int
    expires_at: Optional[str]
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Upload":
        return cls(
            str(d.get("upload_id", "")),
            str(d.get("upload_url", "")),
            str(d.get("method", "PUT")),
            dict(d.get("headers") or {}),
            _i(d.get("max_bytes")),
            d.get("expires_at"),
            d,
        )
