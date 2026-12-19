"""Sync and async clients for https://openeye.sh/v1.

Both clients build requests with the same pure functions (``_Call``); only the
transport (``httpx.Client`` / ``httpx.AsyncClient``) and sleeping differ.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Callable, Dict, List, Optional, Sequence, Union

import httpx

from ._errors import ConnectionError as OpenEyeConnectionError
from ._errors import OpenEyeError, error_for
from ._models import (
    BatchResult,
    DepthResult,
    DescribeResult,
    DetectResult,
    EmbedResult,
    Model,
    OcrResult,
    SegmentResult,
    Upload,
    Usage,
)
from ._version import __version__

DEFAULT_BASE_URL = "https://openeye.sh"
#: Images at or above this size go through POST /v1/uploads instead of the request body.
MAX_INLINE_BYTES = 4 * 1024 * 1024
#: Largest image the API accepts through image_url / upload_id.
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
RETRY_STATUSES = frozenset({429, 502, 503, 504})
MAX_RETRY_DELAY = 30.0

ImageInput = Union[str, os.PathLike, bytes, bytearray, memoryview, IO[bytes]]
BatchTask = str  # "detect" | "depth" | "describe" | "segment" | "ocr" | "embed"


# ── request building (shared) ────────────────────────────────


@dataclass
class _Image:
    data: bytes
    filename: str
    content_type: str


@dataclass
class _Call:
    method: str
    path: str
    parse: Callable[[Any], Any]
    json: Optional[Any] = None
    data: Optional[Dict[str, str]] = None
    files: Optional[Dict[str, Any]] = None
    params: Optional[Dict[str, Any]] = None
    headers: Dict[str, str] = field(default_factory=dict)

    @property
    def retryable(self) -> bool:
        return self.method == "GET" or "Idempotency-Key" in self.headers


def _sniff(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def _read_image(image: ImageInput) -> _Image:
    """Bytes, a path, or a binary file-like object -> bytes + name + type."""
    name = "image"
    if isinstance(image, (bytes, bytearray, memoryview)):
        data = bytes(image)
    elif isinstance(image, (str, os.PathLike)):
        if isinstance(image, str) and image.startswith(("http://", "https://")):
            raise ValueError("Pass URLs as image_url=..., not image=...")
        p = Path(image)
        data = p.read_bytes()
        name = p.name
    elif hasattr(image, "read"):
        data = image.read()
        if isinstance(data, str):
            raise TypeError("Open image files in binary mode ('rb')")
        name = Path(getattr(image, "name", "image") or "image").name
    else:
        raise TypeError(f"Unsupported image type: {type(image).__name__}")
    if not data:
        raise ValueError("Image is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Image is {len(data)} bytes; the API accepts at most {MAX_UPLOAD_BYTES}")
    return _Image(data, name, _sniff(data))


def _form_value(v: Any) -> str:
    if isinstance(v, (list, dict, tuple)):
        return json.dumps(v)
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _clean(options: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in options.items() if v is not None}


def _headers(idempotency_key: Optional[str]) -> Dict[str, str]:
    return {"Idempotency-Key": idempotency_key} if idempotency_key else {}


def _image_call(
    path: str,
    parse: Callable[[Any], Any],
    *,
    image: Optional[_Image],
    image_url: Optional[str],
    upload_id: Optional[str],
    options: Dict[str, Any],
    idempotency_key: Optional[str],
    image_required: bool = True,
) -> _Call:
    sources = sum(x is not None for x in (image, image_url, upload_id))
    if sources > 1:
        raise ValueError("Pass only one of image, image_url or upload_id")
    if sources == 0 and image_required:
        raise ValueError("Pass image (path, bytes or file), image_url or upload_id")
    options = _clean(options)
    headers = _headers(idempotency_key)
    if image is not None:
        return _Call(
            "POST",
            path,
            parse,
            data={k: _form_value(v) for k, v in options.items()},
            files={"file": (image.filename, image.data, image.content_type)},
            headers=headers,
        )
    body = dict(options)
    if image_url is not None:
        body["image_url"] = image_url
    if upload_id is not None:
        body["upload_id"] = upload_id
    return _Call("POST", path, parse, json=body, headers=headers)


def _batch_item(item: Any) -> Any:
    """Normalizes one batch item. Returns a dict, or an _Image that still needs encoding/uploading."""
    if isinstance(item, dict):
        return dict(item)
    if isinstance(item, str) and item.startswith(("http://", "https://")):
        return {"image_url": item}
    return _read_image(item)


def _parse_models(data: Any) -> List[Model]:
    return [Model.from_dict(m) for m in data or []]


def _error_message(resp: httpx.Response) -> tuple:
    try:
        body = resp.json()
    except ValueError:
        body = resp.text
    msg = None
    if isinstance(body, dict):
        msg = body.get("error") or body.get("detail") or body.get("message")
    if not isinstance(msg, str):
        msg = json.dumps(msg) if msg is not None else (body if isinstance(body, str) and body else resp.reason_phrase)
    return msg or f"HTTP {resp.status_code}", body


class _Base:
    def __init__(
        self,
        api_key: Optional[str],
        base_url: Optional[str],
        timeout: float,
        max_retries: int,
    ):
        self.api_key = api_key if api_key is not None else os.environ.get("OPENEYE_API_KEY")
        self.base_url = (base_url or os.environ.get("OPENEYE_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.max_retries = max(0, int(max_retries))

    def _url(self, path: str) -> str:
        return f"{self.base_url}/v1{path}"

    def _request_headers(self, call: _Call) -> Dict[str, str]:
        h = {"User-Agent": f"openeye-client-python/{__version__}", "Accept": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        h.update(call.headers)
        return h

    def _delay(self, attempt: int, resp: Optional[httpx.Response]) -> float:
        if resp is not None:
            ra = resp.headers.get("retry-after")
            if ra:
                try:
                    return min(MAX_RETRY_DELAY, max(0.0, float(ra)))
                except ValueError:
                    pass
        return min(MAX_RETRY_DELAY, 0.5 * (2**attempt) + random.uniform(0, 0.1))

    def _finish(self, call: _Call, resp: httpx.Response) -> Any:
        if 200 <= resp.status_code < 300:
            return call.parse(resp.json())
        msg, body = _error_message(resp)
        raise error_for(resp.status_code, msg, body, dict(resp.headers))

    # Builders for every endpoint (pure: no I/O besides reading local files).

    def _upload_call(self, content_type: str, size: Optional[int]) -> _Call:
        return _Call("POST", "/uploads", Upload.from_dict, json=_clean({"content_type": content_type, "size": size}))

    def _batch_call(self, task: str, items: List[Dict[str, Any]], shared: Dict[str, Any], key: Optional[str]) -> _Call:
        if not items:
            raise ValueError("batch needs at least one item")
        return _Call("POST", "/batch", BatchResult.from_dict, json={"task": task, "items": items, **_clean(shared)}, headers=_headers(key))


def _needs_upload(img: Optional[_Image]) -> bool:
    return img is not None and len(img.data) >= MAX_INLINE_BYTES


# ── sync client ──────────────────────────────────────────────


class OpenEye(_Base):
    """Synchronous client.

    >>> client = OpenEye()  # reads OPENEYE_API_KEY
    >>> client.detect("photo.jpg").objects
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 2,
        http_client: Optional[httpx.Client] = None,
    ):
        super().__init__(api_key, base_url, timeout, max_retries)
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(timeout=timeout)
        self._sleep: Callable[[float], None] = time.sleep

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> "OpenEye":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _send(self, call: _Call) -> Any:
        attempt = 0
        while True:
            try:
                resp = self._http.request(
                    call.method,
                    self._url(call.path),
                    json=call.json,
                    data=call.data,
                    files=call.files,
                    params=call.params,
                    headers=self._request_headers(call),
                    timeout=self.timeout,
                )
            except httpx.TransportError as exc:
                if call.retryable and attempt < self.max_retries:
                    self._sleep(self._delay(attempt, None))
                    attempt += 1
                    continue
                raise OpenEyeConnectionError(0, f"Request to {call.path} failed: {exc}") from exc
            if resp.status_code in RETRY_STATUSES and call.retryable and attempt < self.max_retries:
                self._sleep(self._delay(attempt, resp))
                attempt += 1
                continue
            return self._finish(call, resp)

    # uploads

    def create_upload(self, content_type: str, size: Optional[int] = None) -> Upload:
        """POST /v1/uploads: a presigned URL for one image of up to 20 MB."""
        return self._send(self._upload_call(content_type, size))

    def upload(self, image: ImageInput, content_type: Optional[str] = None) -> str:
        """Uploads an image (up to 20 MB) and returns its ``upload_id``."""
        img = _read_image(image)
        return self._upload_image(img, content_type)

    def _upload_image(self, img: _Image, content_type: Optional[str] = None) -> str:
        ctype = content_type or img.content_type
        up = self.create_upload(ctype, len(img.data))
        headers = dict(up.headers) or {"content-type": ctype}
        try:
            resp = self._http.request(up.method or "PUT", up.upload_url, content=img.data, headers=headers, timeout=self.timeout)
        except httpx.TransportError as exc:
            raise OpenEyeConnectionError(0, f"Upload failed: {exc}") from exc
        if not 200 <= resp.status_code < 300:
            msg, body = _error_message(resp)
            raise error_for(resp.status_code, f"Upload failed: {msg}", body, dict(resp.headers))
        return up.upload_id

    def _image(self, image: Optional[ImageInput], upload_id: Optional[str]) -> tuple:
        img = _read_image(image) if image is not None else None
        if _needs_upload(img):
            return None, self._upload_image(img)  # type: ignore[arg-type]
        return img, upload_id

    # endpoints

    def detect(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        confidence: Optional[float] = None,
        model: Optional[str] = None,
        prompt: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> DetectResult:
        """Object detection; pass ``prompt`` for open-vocabulary (grounded) detection."""
        img, upload_id = self._image(image, upload_id)
        return self._send(
            _image_call(
                "/detect", DetectResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"confidence": confidence, "model": model, "prompt": prompt}, idempotency_key=idempotency_key,
            )
        )

    def depth(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> DepthResult:
        img, upload_id = self._image(image, upload_id)
        return self._send(
            _image_call("/depth", DepthResult.from_dict, image=img, image_url=image_url, upload_id=upload_id, options={}, idempotency_key=idempotency_key)
        )

    def describe(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        prompt: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> DescribeResult:
        img, upload_id = self._image(image, upload_id)
        return self._send(
            _image_call(
                "/describe", DescribeResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"prompt": prompt}, idempotency_key=idempotency_key,
            )
        )

    def segment(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        boxes: Optional[Sequence[Dict[str, float]]] = None,
        points: Optional[Sequence[Dict[str, float]]] = None,
        model: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> SegmentResult:
        """Segmentation. ``boxes``: [{x,y,w,h}], ``points``: [{x,y,label}], normalized 0-1."""
        img, upload_id = self._image(image, upload_id)
        return self._send(
            _image_call(
                "/segment", SegmentResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"boxes": _boxes(boxes), "points": list(points) if points is not None else None, "model": model},
                idempotency_key=idempotency_key,
            )
        )

    def ocr(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        model: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> OcrResult:
        img, upload_id = self._image(image, upload_id)
        return self._send(
            _image_call("/ocr", OcrResult.from_dict, image=img, image_url=image_url, upload_id=upload_id, options={"model": model}, idempotency_key=idempotency_key)
        )

    def embed(
        self,
        image: Optional[ImageInput] = None,
        *,
        texts: Optional[Sequence[str]] = None,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> EmbedResult:
        """CLIP embeddings for an image and/or texts (1 credit per input)."""
        _check_embed(image, texts, image_url, upload_id)
        img, upload_id = self._image(image, upload_id)
        return self._send(
            _image_call(
                "/embed", EmbedResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"texts": list(texts) if texts is not None else None}, idempotency_key=idempotency_key, image_required=False,
            )
        )

    def batch(self, task: BatchTask, items: Sequence[Any], *, idempotency_key: Optional[str] = None, **shared: Any) -> BatchResult:
        """Runs ``task`` over up to 32 images (URLs, paths, bytes or item dicts) at a discount."""
        wire: List[Dict[str, Any]] = []
        for item in items:
            norm = _batch_item(item)
            if isinstance(norm, dict):
                wire.append(norm)
            elif _needs_upload(norm):
                wire.append({"upload_id": self._upload_image(norm)})
            else:
                wire.append({"image_base64": base64.b64encode(norm.data).decode()})
        return self._send(self._batch_call(task, wire, _batch_shared(shared), idempotency_key))

    def models(self) -> List[Model]:
        return self._send(_Call("GET", "/models", _parse_models))

    def usage(self, days: int = 30) -> Usage:
        return self._send(_Call("GET", "/usage", Usage.from_dict, params={"days": days}))


# ── async client ─────────────────────────────────────────────


class AsyncOpenEye(_Base):
    """Asynchronous client with the same methods as :class:`OpenEye`, awaited."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 2,
        http_client: Optional[httpx.AsyncClient] = None,
    ):
        super().__init__(api_key, base_url, timeout, max_retries)
        self._owns_client = http_client is None
        self._http = http_client or httpx.AsyncClient(timeout=timeout)
        self._sleep: Callable[[float], Any] = asyncio.sleep

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def __aenter__(self) -> "AsyncOpenEye":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    async def _send(self, call: _Call) -> Any:
        attempt = 0
        while True:
            try:
                resp = await self._http.request(
                    call.method,
                    self._url(call.path),
                    json=call.json,
                    data=call.data,
                    files=call.files,
                    params=call.params,
                    headers=self._request_headers(call),
                    timeout=self.timeout,
                )
            except httpx.TransportError as exc:
                if call.retryable and attempt < self.max_retries:
                    await self._sleep(self._delay(attempt, None))
                    attempt += 1
                    continue
                raise OpenEyeConnectionError(0, f"Request to {call.path} failed: {exc}") from exc
            if resp.status_code in RETRY_STATUSES and call.retryable and attempt < self.max_retries:
                await self._sleep(self._delay(attempt, resp))
                attempt += 1
                continue
            return self._finish(call, resp)

    async def create_upload(self, content_type: str, size: Optional[int] = None) -> Upload:
        return await self._send(self._upload_call(content_type, size))

    async def upload(self, image: ImageInput, content_type: Optional[str] = None) -> str:
        return await self._upload_image(_read_image(image), content_type)

    async def _upload_image(self, img: _Image, content_type: Optional[str] = None) -> str:
        ctype = content_type or img.content_type
        up = await self.create_upload(ctype, len(img.data))
        headers = dict(up.headers) or {"content-type": ctype}
        try:
            resp = await self._http.request(up.method or "PUT", up.upload_url, content=img.data, headers=headers, timeout=self.timeout)
        except httpx.TransportError as exc:
            raise OpenEyeConnectionError(0, f"Upload failed: {exc}") from exc
        if not 200 <= resp.status_code < 300:
            msg, body = _error_message(resp)
            raise error_for(resp.status_code, f"Upload failed: {msg}", body, dict(resp.headers))
        return up.upload_id

    async def _image(self, image: Optional[ImageInput], upload_id: Optional[str]) -> tuple:
        img = _read_image(image) if image is not None else None
        if _needs_upload(img):
            return None, await self._upload_image(img)  # type: ignore[arg-type]
        return img, upload_id

    async def detect(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        confidence: Optional[float] = None,
        model: Optional[str] = None,
        prompt: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> DetectResult:
        img, upload_id = await self._image(image, upload_id)
        return await self._send(
            _image_call(
                "/detect", DetectResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"confidence": confidence, "model": model, "prompt": prompt}, idempotency_key=idempotency_key,
            )
        )

    async def depth(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> DepthResult:
        img, upload_id = await self._image(image, upload_id)
        return await self._send(
            _image_call("/depth", DepthResult.from_dict, image=img, image_url=image_url, upload_id=upload_id, options={}, idempotency_key=idempotency_key)
        )

    async def describe(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        prompt: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> DescribeResult:
        img, upload_id = await self._image(image, upload_id)
        return await self._send(
            _image_call(
                "/describe", DescribeResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"prompt": prompt}, idempotency_key=idempotency_key,
            )
        )

    async def segment(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        boxes: Optional[Sequence[Dict[str, float]]] = None,
        points: Optional[Sequence[Dict[str, float]]] = None,
        model: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> SegmentResult:
        img, upload_id = await self._image(image, upload_id)
        return await self._send(
            _image_call(
                "/segment", SegmentResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"boxes": _boxes(boxes), "points": list(points) if points is not None else None, "model": model},
                idempotency_key=idempotency_key,
            )
        )

    async def ocr(
        self,
        image: Optional[ImageInput] = None,
        *,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        model: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> OcrResult:
        img, upload_id = await self._image(image, upload_id)
        return await self._send(
            _image_call("/ocr", OcrResult.from_dict, image=img, image_url=image_url, upload_id=upload_id, options={"model": model}, idempotency_key=idempotency_key)
        )

    async def embed(
        self,
        image: Optional[ImageInput] = None,
        *,
        texts: Optional[Sequence[str]] = None,
        image_url: Optional[str] = None,
        upload_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> EmbedResult:
        _check_embed(image, texts, image_url, upload_id)
        img, upload_id = await self._image(image, upload_id)
        return await self._send(
            _image_call(
                "/embed", EmbedResult.from_dict, image=img, image_url=image_url, upload_id=upload_id,
                options={"texts": list(texts) if texts is not None else None}, idempotency_key=idempotency_key, image_required=False,
            )
        )

    async def batch(self, task: BatchTask, items: Sequence[Any], *, idempotency_key: Optional[str] = None, **shared: Any) -> BatchResult:
        wire: List[Dict[str, Any]] = []
        for item in items:
            norm = _batch_item(item)
            if isinstance(norm, dict):
                wire.append(norm)
            elif _needs_upload(norm):
                wire.append({"upload_id": await self._upload_image(norm)})
            else:
                wire.append({"image_base64": base64.b64encode(norm.data).decode()})
        return await self._send(self._batch_call(task, wire, _batch_shared(shared), idempotency_key))

    async def models(self) -> List[Model]:
        return await self._send(_Call("GET", "/models", _parse_models))

    async def usage(self, days: int = 30) -> Usage:
        return await self._send(_Call("GET", "/usage", Usage.from_dict, params={"days": days}))


# ── helpers ──────────────────────────────────────────────────


def _boxes(boxes: Optional[Sequence[Any]]) -> Optional[List[Dict[str, float]]]:
    """Accepts {x,y,w,h} dicts or BBox objects (e.g. straight from a detect result)."""
    if boxes is None:
        return None
    return [b.to_dict() if hasattr(b, "to_dict") else dict(b) for b in boxes]


def _batch_shared(shared: Dict[str, Any]) -> Dict[str, Any]:
    if "boxes" in shared:
        shared = {**shared, "boxes": _boxes(shared["boxes"])}
    return shared


def _check_embed(image: Any, texts: Optional[Sequence[str]], image_url: Optional[str], upload_id: Optional[str]) -> None:
    if isinstance(texts, str):
        raise TypeError("texts must be a list of strings")
    if image is None and image_url is None and upload_id is None and not texts:
        raise ValueError("embed needs an image (image, image_url or upload_id) and/or texts")


__all__ = ["OpenEye", "AsyncOpenEye", "OpenEyeError", "DEFAULT_BASE_URL", "MAX_INLINE_BYTES", "MAX_UPLOAD_BYTES"]
