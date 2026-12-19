from __future__ import annotations

import io
import logging

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError

from openeye_ai.schema import ImageInfo, PredictionResult
from openeye_ai.server.image_input import read_image_request, request_body_schema
from openeye_ai.server.inference import (
    ModelLoadError,
    UnknownModelError,
    predict_image,
)
from openeye_ai.server.queue import QueueFullError
from openeye_ai.server.state import get_state

from .v1_auth import _valid_api_key
from .v1_usage import _CREDITS, _get_ledger

logger = logging.getLogger(__name__)

_DEFAULT_CONFIDENCE = 0.25
_DEFAULT_PROMPT = "Describe what you see in this image."
_MAX_PROMPT_LENGTH = 2000

# OpenAPI request bodies (the handlers read the body themselves, see image_input).
_MODEL_FIELD = {
    "model": {
        "type": "string",
        "description": "Served model (see GET /models); default the primary model",
    }
}

DETECT_BODY = request_body_schema(
    {
        **_MODEL_FIELD,
        "confidence": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "default": _DEFAULT_CONFIDENCE,
        },
    }
)
DEPTH_BODY = request_body_schema({**_MODEL_FIELD})
DESCRIBE_BODY = request_body_schema(
    {
        **_MODEL_FIELD,
        "prompt": {
            "type": "string",
            "maxLength": _MAX_PROMPT_LENGTH,
            "default": _DEFAULT_PROMPT,
        },
    }
)


def _upload_error(detail: str) -> HTTPException:
    return HTTPException(status_code=400, detail=detail)


async def _read_image(request: Request) -> tuple[Image.Image, dict, str]:
    """Decode the request's image (multipart file, JSON image_url/image_base64,
    or raw body) and return it with the other fields and its source."""
    contents, fields, source = await read_image_request(request)
    if not contents:
        raise _upload_error("Empty file.")
    try:
        return Image.open(io.BytesIO(contents)).convert("RGB"), fields, source
    except (UnidentifiedImageError, Exception):
        raise _upload_error("Cannot decode image.")


def _option(fields: dict, request: Request, name: str):
    """A request option from the form/JSON body, falling back to the query string.

    Matches the hosted API (``fields.confidence ?? query.confidence``).
    """
    value = fields.get(name)
    return value if value not in (None, "") else request.query_params.get(name)


def _resolve_confidence(raw) -> float:
    if raw in (None, ""):
        return _DEFAULT_CONFIDENCE
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise _upload_error("confidence must be between 0 and 1")
    if not 0 <= value <= 1:
        raise _upload_error("confidence must be between 0 and 1")
    return value


async def detect(request: Request, api_key: str = Depends(_valid_api_key)):
    """Object detection, same contract as the hosted API.

    The image comes as multipart field ``file``, JSON ``image_url`` /
    ``image_base64``, or a raw image body. ``confidence`` may be a form or JSON
    field (as the ``openeye api`` CLI sends it) or a query parameter.
    """
    state = get_state(request)
    img, fields, source = await _read_image(request)
    confidence = _resolve_confidence(_option(fields, request, "confidence"))
    w, h = img.size

    try:
        result_data, model_name, info = await predict_image(
            state, img, model=_option(fields, request, "model")
        )
    except UnknownModelError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    except (QueueFullError, ModelLoadError):
        return JSONResponse({"error": "Server busy"}, status_code=503)
    except Exception as exc:
        logger.error("Inference failed: %s", exc)
        return JSONResponse({"error": "Inference failed"}, status_code=500)

    # Filter by confidence
    objects = [
        obj
        for obj in result_data.get("objects", [])
        if obj.get("confidence", 0) >= confidence
    ]
    result_data["objects"] = objects

    credits_used = _CREDITS.get("detect", 1)
    ledger = _get_ledger(request)
    ledger.record(api_key, model_name, "detect", credits_used)

    result = PredictionResult(
        model=model_name,
        task=info.get("task", "unknown"),
        image=ImageInfo(width=w, height=h, source=source),
        **result_data,
    )
    resp = result.model_dump()
    resp["credits_used"] = credits_used
    return JSONResponse(resp)


async def depth(request: Request, api_key: str = Depends(_valid_api_key)):
    """Depth estimation, same image input as /v1/detect."""
    state = get_state(request)
    img, fields, _source = await _read_image(request)
    w, h = img.size

    try:
        result_data, model_name, _info = await predict_image(
            state, img, model=_option(fields, request, "model")
        )
    except UnknownModelError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    except (QueueFullError, ModelLoadError):
        return JSONResponse({"error": "Server busy"}, status_code=503)
    except Exception as exc:
        logger.error("Depth estimation failed: %s", exc)
        return JSONResponse({"error": "Inference failed"}, status_code=500)

    credits_used = _CREDITS.get("depth", 2)
    ledger = _get_ledger(request)
    ledger.record(api_key, model_name, "depth", credits_used)

    return JSONResponse(
        {
            "model": model_name,
            "image": {"width": w, "height": h},
            # Top-level width/height kept for backwards compatibility.
            "width": w,
            "height": h,
            "credits_used": credits_used,
            "depth_map": result_data.get("depth_map"),
            "inference_ms": result_data.get("inference_ms", 0),
        }
    )


async def describe(request: Request, api_key: str = Depends(_valid_api_key)):
    """VLM scene description, same image input as /v1/detect.

    ``prompt`` may be a form or JSON field (as the hosted API and the
    ``openeye api`` CLI send it) or a query parameter.
    """
    state = get_state(request)
    img, fields, _source = await _read_image(request)
    prompt = _option(fields, request, "prompt") or _DEFAULT_PROMPT
    if not isinstance(prompt, str):
        raise _upload_error("prompt must be a string")
    if len(prompt) > _MAX_PROMPT_LENGTH:
        raise _upload_error(f"Prompt too long (max {_MAX_PROMPT_LENGTH} characters)")
    w, h = img.size

    try:
        result_data, model_name, _info = await predict_image(
            state, img, model=_option(fields, request, "model"), prompt=prompt
        )
    except UnknownModelError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    except (QueueFullError, ModelLoadError):
        return JSONResponse({"error": "Server busy"}, status_code=503)
    except Exception as exc:
        logger.error("Describe failed: %s", exc)
        return JSONResponse({"error": "Inference failed"}, status_code=500)

    credits_used = _CREDITS.get("describe", 3)
    ledger = _get_ledger(request)
    ledger.record(api_key, model_name, "describe", credits_used)

    description = result_data.get("description", result_data.get("text", ""))
    return JSONResponse(
        {
            "model": model_name,
            "description": description,
            "image": {"width": w, "height": h},
            "credits_used": credits_used,
            "inference_ms": result_data.get("inference_ms", 0),
        }
    )
