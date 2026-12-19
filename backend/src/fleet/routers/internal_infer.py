"""Internal inference for the hosted API: this backend as its "GPU host".

The hosted API (Vercel, api/_lib) bills, rate limits and logs each call, then
forwards the tasks it can't run in a function here:

    POST /internal/infer/{task}
    Authorization: Bearer <OPENEYE_INTERNAL_TOKEN>
    {"image_base64": "<base64 JPEG/PNG/WebP>", "options": {...}}

task: detect | grounded_detect | depth | segment | ocr | embed. Options use the
public /v1 names: confidence, model, classes (or prompt), boxes, points,
texts / text. The response is the /v1 result without ``credits_used``. Errors
are ``{"error": msg, "detail": msg}`` with 400 / 401 / 404 / 413 / 503.

No billing, no rate limit, no database. Off (404) unless
OPENEYE_INTERNAL_TOKEN is set; the hosted API sends it as OPENEYE_GPU_TOKEN.
Only base64 images are accepted, so this host never fetches URLs.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import logging
import os
import re
from io import BytesIO
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from PIL import Image

from ..deps import get_inference_service
from ..image_input import MAX_IMAGE_BYTES
from ..inference_options import (
    DEFAULT_GROUNDED_CONFIDENCE,
    SEGMENTATION_MODELS,
    parse_boxes,
    parse_choice,
    parse_classes,
    parse_confidence,
    parse_detection_model,
    parse_points,
    parse_prompt_classes,
    parse_texts,
)
from ..services.inference_service import InferenceService, ModelUnavailable

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Internal"], include_in_schema=False)

TASKS = ("detect", "grounded_detect", "depth", "segment", "ocr", "embed")
_MAX_BODY_BYTES = MAX_IMAGE_BYTES * 4 // 3 + 256 * 1024


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"error": message, "detail": message}
    )


def _token() -> str:
    return os.environ.get("OPENEYE_INTERNAL_TOKEN", "")


def _authorized(request: Request) -> bool:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(
        value.strip().encode(), _token().encode()
    )


def _image(raw: Any, required: bool) -> Image.Image | None:
    if raw is None or raw == "":
        if required:
            raise HTTPException(400, "image_base64 is required for this task")
        return None
    if not isinstance(raw, str):
        raise HTTPException(400, "image_base64 must be a string")
    try:
        data = base64.b64decode(re.sub(r"^data:[^,]*,", "", raw), validate=False)
    except (binascii.Error, ValueError):
        data = b""
    if not data:
        raise HTTPException(400, "image_base64 is empty or not base64")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large (max 20 MB)")
    try:
        return Image.open(BytesIO(data)).convert("RGB")
    except Exception:
        raise HTTPException(400, "Cannot decode image. Supported: JPEG, PNG, WebP.")


async def _run(task: str, svc: InferenceService, body: dict) -> dict:
    options = body.get("options") or {}
    if not isinstance(options, dict):
        raise HTTPException(400, "options must be an object")
    image = _image(body.get("image_base64"), required=task != "embed")
    if task == "detect":
        model = parse_detection_model(options.get("model"))
        svc.ensure_available(task)
        return await svc.detect(
            image, confidence=parse_confidence(options.get("confidence")), model=model
        )
    if task == "grounded_detect":
        classes = (
            parse_classes(options["classes"])
            if options.get("classes") not in (None, "", [])
            else parse_prompt_classes(options.get("prompt"))
        )
        if not classes:
            raise HTTPException(400, "grounded_detect needs classes or a prompt")
        confidence = parse_confidence(
            options.get("confidence"), DEFAULT_GROUNDED_CONFIDENCE
        )
        svc.ensure_available(task)
        return await svc.detect_grounded(image, classes=classes, confidence=confidence)
    if task == "depth":
        svc.ensure_available(task)
        return await svc.depth(image)
    if task == "segment":
        kwargs = {
            "boxes": parse_boxes(options.get("boxes")),
            "points": parse_points(options.get("points")),
            "model": parse_choice(
                options.get("model"), SEGMENTATION_MODELS, "segmentation"
            ),
        }
        svc.ensure_available(task)
        return await svc.segment(image, **kwargs)
    if task == "ocr":
        svc.ensure_available(task)
        return await svc.ocr(image)
    # embed
    texts = parse_texts(options.get("texts"), options.get("text"))
    if image is None and not texts:
        raise HTTPException(400, "embed needs image_base64 and/or texts")
    svc.ensure_available(task)
    return await svc.embed(image, texts=texts)


@router.post("/infer/{task}")
async def infer(
    task: str,
    request: Request,
    svc: InferenceService = Depends(get_inference_service),
):
    if not _token():
        return _error(404, "Not found")
    if not _authorized(request):
        return _error(401, "Invalid internal token")
    if task not in TASKS:
        return _error(404, f"Unknown task {task!r}. Tasks: {', '.join(TASKS)}")
    if int(request.headers.get("content-length") or 0) > _MAX_BODY_BYTES:
        return _error(413, "Request body too large")
    try:
        body = json.loads(await request.body() or b"{}")
    except (ValueError, UnicodeDecodeError):
        return _error(400, "Invalid JSON body")
    if not isinstance(body, dict):
        return _error(400, "JSON body must be an object")
    try:
        result = await _run(task, svc, body)
    except HTTPException as exc:
        return _error(exc.status_code, str(exc.detail))
    except ModelUnavailable as exc:
        return _error(503, str(exc))
    except Exception:
        logger.exception("internal inference %s failed", task)
        return _error(500, f"{task} failed")
    result.pop("credits_used", None)
    return JSONResponse(content=result)
