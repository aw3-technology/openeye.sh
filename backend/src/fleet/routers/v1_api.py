"""Hosted inference API — v1 REST endpoints authenticated by user API keys."""

import logging
import os
from dataclasses import dataclass, field
from io import BytesIO
from typing import Awaitable, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from PIL import Image

from ..deps import (
    ApiKeyContext,
    get_api_key_auth,
    get_credits_service,
    get_db,
    get_inference_service,
)
from ..image_input import read_image_request, request_body_schema
from ..inference_options import (
    DEFAULT_DETECTION_MODEL,
    DEFAULT_GROUNDED_CONFIDENCE,
    DETECTION_MODELS,
    MAX_PROMPT_LENGTH,
    OCR_MODELS,
    SEGMENTATION_MODELS,
    parse_boxes,
    parse_choice,
    parse_confidence,
    parse_detection_model,
    parse_points,
    parse_prompt_classes,
    parse_texts,
)
from ..models import (
    DepthResponse,
    DescribeResponse,
    DetectResponse,
    EmbedResponse,
    ErrorResponse,
    ModelInfo,
    OcrResponse,
    SegmentResponse,
    UsageResponse,
)
from ..services.credits_service import CREDIT_COSTS, Charge, CreditsService
from ..services.inference_service import (
    InferenceService,
    ModelUnavailable,
    missing_packages,
)
from ..services.rate_limit_service import RateLimitService
from .v1_stream import stream_router

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Hosted API"])
router.include_router(stream_router)

def _catalog_entry(id, name, task, endpoint, cost_key, description, avail_task, **kw):
    return {
        "id": id,
        "name": name,
        "task": task,
        "endpoint": endpoint,
        "credits_per_call": CREDIT_COSTS[cost_key],
        "description": description,
        "_avail_task": avail_task,
        **kw,
    }


_YOLO_NAMES = {
    "yolov8n": "YOLOv8 Nano",
    "yolov8s": "YOLOv8 Small",
    "yolov8m": "YOLOv8 Medium",
    "yolo11n": "YOLO11 Nano",
    "yolo11s": "YOLO11 Small",
    "yolo11m": "YOLO11 Medium",
}

# Catalog, same ids as the hosted API (api/_lib/inference.ts). "yolov8" is the
# original id, kept as an alias of yolov8n.
_CATALOG = [
    _catalog_entry(
        "yolov8",
        "YOLOv8 Nano",
        "detection",
        "/v1/detect",
        "detect",
        "Alias of yolov8n: real-time object detection with 80 COCO classes.",
        "detect",
    ),
    *[
        _catalog_entry(
            mid,
            name,
            "detection",
            "/v1/detect",
            "detect",
            "Object detection with 80 COCO classes.",
            "detect",
            default=mid == DEFAULT_DETECTION_MODEL,
        )
        for mid, name in _YOLO_NAMES.items()
    ],
    _catalog_entry(
        "owlv2",
        "OWLv2",
        "grounded-detection",
        "/v1/detect",
        "detect_grounded",
        "Open-vocabulary detection: POST /v1/detect with a prompt naming the classes.",
        "grounded_detect",
    ),
    _catalog_entry(
        "gpt-4o",
        "GPT-4o Vision",
        "description",
        "/v1/describe",
        "describe",
        "Scene description and visual Q&A powered by GPT-4o.",
        "describe",
        default=True,
    ),
    _catalog_entry(
        "depth-anything-v2",
        "Depth Anything V2 Small",
        "depth",
        "/v1/depth",
        "depth",
        "Monocular depth estimation: PNG depth map plus depth stats.",
        "depth",
        default=True,
    ),
    _catalog_entry(
        "sam2",
        "SAM 2.1 (hiera tiny)",
        "segmentation",
        "/v1/segment",
        "segment",
        "Box- or point-prompted segmentation masks, or segment everything.",
        "segment",
        default=True,
    ),
    _catalog_entry(
        "rapidocr",
        "RapidOCR (PP-OCRv4)",
        "ocr",
        "/v1/ocr",
        "ocr",
        "Text detection and recognition with per-line boxes.",
        "ocr",
        default=True,
    ),
    _catalog_entry(
        "clip-vit-b-32",
        "CLIP ViT-B/32",
        "embedding",
        "/v1/embed",
        "embed",
        "512-d image and text embeddings in one space (1 credit per input).",
        "embed",
        default=True,
    ),
]


def _task_available(task: str) -> bool:
    if missing_packages(task):
        return False
    if task == "describe":
        return bool(os.environ.get("OPENAI_API_KEY"))
    return True


def list_catalog() -> list[dict]:
    """The model catalog with each entry's availability on this server."""
    out = []
    for entry in _CATALOG:
        item = {k: v for k, v in entry.items() if k != "_avail_task"}
        item["available"] = _task_available(entry["_avail_task"])
        item.setdefault("default", False)
        out.append(item)
    return out


def _rate_limit_headers(remaining: int, limit: int, reset: int) -> dict[str, str]:
    return {
        "X-RateLimit-Limit": str(limit),
        "X-RateLimit-Remaining": str(remaining),
        "X-RateLimit-Reset": str(reset),
    }


_MAX_PROMPT_LENGTH = MAX_PROMPT_LENGTH
_DEFAULT_PROMPT = "Describe what you see in this image."


def _decode_image(contents: bytes) -> Image.Image:
    """Decode image bytes, answering 400 for anything PIL can't read."""
    try:
        return Image.open(BytesIO(contents)).convert("RGB")
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Cannot decode image. Supported formats: JPEG, PNG, WebP.",
        )


def _field(fields: dict, request: Request, name: str):
    """A request option from the form/JSON body, falling back to the query string."""
    value = fields.get(name)
    return value if value is not None else request.query_params.get(name)


def _confidence(fields: dict, request: Request, default: float = 0.25) -> float:
    return parse_confidence(_field(fields, request, "confidence"), default)


def _prompt(fields: dict, request: Request) -> str:
    raw = _field(fields, request, "prompt")
    if raw is None or raw == "":
        return _DEFAULT_PROMPT
    if not isinstance(raw, str):
        raise HTTPException(status_code=400, detail="prompt must be a string")
    if len(raw) > _MAX_PROMPT_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Prompt too long. Maximum length is {_MAX_PROMPT_LENGTH} characters.",
        )
    return raw


async def _enforce_rate_limit(
    rate_svc: RateLimitService, ctx: ApiKeyContext
) -> tuple[int, int]:
    """Check rate limit, raise 429 if exceeded. Returns (remaining, reset)."""
    allowed, remaining, reset = await rate_svc.check_rate_limit(
        ctx.api_key_id, ctx.rate_limit
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Try again later.",
            headers=_rate_limit_headers(0, ctx.rate_limit, reset),
        )
    return remaining, reset


async def _enforce_credits(
    credits_svc: CreditsService, user_id: str, cost: int
) -> Optional[Charge]:
    """Charge credits, raise 402 if insufficient. Returns the charge (who paid)."""
    if cost <= 0:
        return None
    charge = await credits_svc.charge(user_id, cost)
    if charge is None:
        raise HTTPException(
            status_code=402,
            detail=f"Insufficient credits. This request costs {cost} credit(s).",
        )
    return charge


@dataclass
class Plan:
    """What a validated request will run: model (logged), cost, the task whose
    packages must be installed, and ``run(image, **options)``."""

    model: str
    cost: int
    task: str
    run: Callable[..., Awaitable[dict]]
    options: dict = field(default_factory=dict)


def _unavailable(exc: ModelUnavailable) -> HTTPException:
    return HTTPException(status_code=503, detail=str(exc))


async def _metered(
    db,
    credits_svc: CreditsService,
    ctx: ApiKeyContext,
    *,
    endpoint: str,
    model: str,
    request: Request,
    plan: Callable[[dict, bool], Plan],
    inference_svc: InferenceService,
    require_image: bool = True,
) -> JSONResponse:
    """Rate limit, read and validate the request, charge, run, and log the call.

    ``plan(fields, has_image)`` validates the request's other fields
    (multipart form, JSON body, or {} for a raw image body; the query string
    is the fallback) into a Plan. The image is decoded and the task's packages
    checked before charging, so a bad upload or a missing model costs nothing;
    failed calls are logged (uncharged) so they count toward the rate limit,
    matching the hosted API in api/v1.ts. ``model`` is logged when the request
    fails before it is planned.
    """
    rate_svc = RateLimitService(db)
    try:
        remaining, reset = await _enforce_rate_limit(rate_svc, ctx)
        contents, fields, _source = await read_image_request(
            request, require_image=require_image
        )
        p = plan(fields, contents is not None)
        model = p.model
        image = _decode_image(contents) if contents is not None else None
        try:
            inference_svc.ensure_available(p.task)
        except ModelUnavailable as exc:
            raise _unavailable(exc)
        charge = await _enforce_credits(credits_svc, ctx.user_id, p.cost)
        try:
            result = await p.run(image, **p.options)
        except Exception as exc:
            await credits_svc.refund(ctx.user_id, p.cost, charge=charge)
            if isinstance(exc, ModelUnavailable):
                raise _unavailable(exc)
            raise
    except Exception as exc:
        status = exc.status_code if isinstance(exc, HTTPException) else 500
        await rate_svc.log_usage(
            api_key_id=ctx.api_key_id,
            user_id=ctx.user_id,
            endpoint=endpoint,
            model=model,
            credits_used=0,
            inference_ms=None,
            status_code=status,
        )
        raise

    await rate_svc.log_usage(
        api_key_id=ctx.api_key_id,
        user_id=ctx.user_id,
        endpoint=endpoint,
        model=p.model,
        credits_used=p.cost,
        inference_ms=result.get("inference_ms"),
        status_code=200,
    )
    return JSONResponse(
        content={**result, "credits_used": p.cost},
        headers=_rate_limit_headers(remaining - 1, ctx.rate_limit, reset),
    )


# ── Endpoints ─────────────────────────────────────────────────


_ERRORS = {
    400: {"model": ErrorResponse},
    401: {"model": ErrorResponse},
    402: {"model": ErrorResponse},
    413: {"model": ErrorResponse},
    415: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}
_CONFIDENCE = {
    "confidence": {"type": "number", "minimum": 0, "maximum": 1, "default": 0.25}
}
_PROMPT = {
    "prompt": {
        "type": "string",
        "maxLength": _MAX_PROMPT_LENGTH,
        "default": _DEFAULT_PROMPT,
    }
}
_DETECT_OPTIONS = {
    **_CONFIDENCE,
    "model": {"type": "string", "enum": list(DETECTION_MODELS) + ["yolov8"]},
    "prompt": {
        "type": "string",
        "maxLength": _MAX_PROMPT_LENGTH,
        "description": "Open-vocabulary classes, e.g. 'red car, dog' (OWLv2, "
        f"{CREDIT_COSTS['detect_grounded']} credits)",
    },
}
_BOX = {
    "type": "object",
    "properties": {k: {"type": "number"} for k in ("x", "y", "w", "h")},
}
_SEGMENT_OPTIONS = {
    "boxes": {"type": "array", "items": _BOX, "maxItems": 16},
    "points": {
        "type": "array",
        "maxItems": 16,
        "items": {
            "type": "object",
            "properties": {
                "x": {"type": "number"},
                "y": {"type": "number"},
                "label": {"type": "integer", "enum": [0, 1]},
            },
        },
    },
    "model": {"type": "string", "enum": list(SEGMENTATION_MODELS)},
}
_EMBED_OPTIONS = {
    "texts": {"type": "array", "items": {"type": "string"}, "maxItems": 32},
    "text": {"type": "string"},
}


@router.post(
    "/detect",
    response_model=DetectResponse,
    responses=_ERRORS,
    openapi_extra=request_body_schema(_DETECT_OPTIONS),
)
async def detect(
    request: Request,
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """Object detection with a YOLO `model`, or open-vocabulary detection with a `prompt`."""

    def plan(fields: dict, _has_image: bool) -> Plan:
        raw_model = _field(fields, request, "model")
        classes = parse_prompt_classes(_field(fields, request, "prompt"))
        if classes:
            if raw_model not in (None, "", "owlv2"):
                raise HTTPException(
                    400, "Prompted (open-vocabulary) detection uses model owlv2"
                )
            return Plan(
                model="owlv2",
                cost=CREDIT_COSTS["detect_grounded"],
                task="grounded_detect",
                run=inference_svc.detect_grounded,
                options={
                    "classes": classes,
                    "confidence": _confidence(
                        fields, request, DEFAULT_GROUNDED_CONFIDENCE
                    ),
                },
            )
        model = parse_detection_model(raw_model)
        return Plan(
            model=model,
            cost=CREDIT_COSTS["detect"],
            task="detect",
            run=inference_svc.detect,
            options={"confidence": _confidence(fields, request), "model": model},
        )

    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/detect",
        model=DEFAULT_DETECTION_MODEL,
        request=request,
        inference_svc=inference_svc,
        plan=plan,
    )


@router.post(
    "/depth",
    response_model=DepthResponse,
    responses=_ERRORS,
    openapi_extra=request_body_schema({}),
)
async def depth(
    request: Request,
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """Depth estimation (Depth Anything V2): PNG depth map + stats."""
    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/depth",
        model="depth-anything-v2",
        request=request,
        inference_svc=inference_svc,
        plan=lambda fields, _: Plan(
            "depth-anything-v2", CREDIT_COSTS["depth"], "depth", inference_svc.depth
        ),
    )


@router.post(
    "/describe",
    response_model=DescribeResponse,
    responses=_ERRORS,
    openapi_extra=request_body_schema(_PROMPT),
)
async def describe(
    request: Request,
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """Run scene description, same image input as /detect (+ prompt)."""
    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/describe",
        model="gpt-4o",
        request=request,
        inference_svc=inference_svc,
        plan=lambda fields, _: Plan(
            "gpt-4o",
            CREDIT_COSTS["describe"],
            "describe",
            inference_svc.describe,
            {"prompt": _prompt(fields, request)},
        ),
    )


@router.post(
    "/segment",
    response_model=SegmentResponse,
    responses=_ERRORS,
    openapi_extra=request_body_schema(_SEGMENT_OPTIONS),
)
async def segment(
    request: Request,
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """SAM 2 segmentation prompted by normalized `boxes` and/or `points`."""

    def plan(fields: dict, _has_image: bool) -> Plan:
        model = parse_choice(
            _field(fields, request, "model"), SEGMENTATION_MODELS, "segmentation"
        )
        return Plan(
            model,
            CREDIT_COSTS["segment"],
            "segment",
            inference_svc.segment,
            {
                "boxes": parse_boxes(_field(fields, request, "boxes")),
                "points": parse_points(_field(fields, request, "points")),
                "model": model,
            },
        )

    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/segment",
        model="sam2",
        request=request,
        inference_svc=inference_svc,
        plan=plan,
    )


@router.post(
    "/ocr",
    response_model=OcrResponse,
    responses=_ERRORS,
    openapi_extra=request_body_schema({"model": {"type": "string", "enum": list(OCR_MODELS)}}),
)
async def ocr(
    request: Request,
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """Text recognition (RapidOCR): full text plus lines with boxes."""

    def plan(fields: dict, _has_image: bool) -> Plan:
        model = parse_choice(_field(fields, request, "model"), OCR_MODELS, "ocr")
        return Plan(model, CREDIT_COSTS["ocr"], "ocr", inference_svc.ocr)

    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/ocr",
        model="rapidocr",
        request=request,
        inference_svc=inference_svc,
        plan=plan,
    )


@router.post(
    "/embed",
    response_model=EmbedResponse,
    responses=_ERRORS,
    openapi_extra=request_body_schema(_EMBED_OPTIONS),
)
async def embed(
    request: Request,
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """CLIP embeddings for an image and/or `texts` (1 credit per input)."""

    def plan(fields: dict, has_image: bool) -> Plan:
        texts = parse_texts(_field(fields, request, "texts"), fields.get("text"))
        inputs = len(texts) + (1 if has_image else 0)
        if inputs == 0:
            raise HTTPException(
                400, "Pass an image (file, image_url or image_base64) and/or texts"
            )
        return Plan(
            "clip-vit-b-32",
            CREDIT_COSTS["embed"] * inputs,
            "embed",
            lambda image, texts: inference_svc.embed(image, texts=texts),
            {"texts": texts},
        )

    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/embed",
        model="clip-vit-b-32",
        request=request,
        inference_svc=inference_svc,
        plan=plan,
        require_image=False,
    )


@router.get("/models", response_model=list[ModelInfo])
async def list_models(ctx: ApiKeyContext = Depends(get_api_key_auth)):
    """List the models, their credit costs and whether each runs here."""
    return list_catalog()


@router.get("/usage", response_model=UsageResponse)
async def get_usage(
    days: int = Query(default=30, ge=1, le=365),
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
):
    """Get credit balance and usage statistics."""
    balance, electrum = await credits_svc.get_balances(ctx.user_id)
    rate_svc = RateLimitService(db)
    stats = await rate_svc.get_usage_stats(ctx.user_id, days=days)
    try:
        breakdown = await rate_svc.get_usage_breakdown(ctx.user_id, days=days)
    except Exception as exc:  # the totals above still answer the call
        logger.warning("Usage breakdown failed: %s", exc)
        breakdown = {}

    return {
        "balance": balance,
        "electrum_balance": electrum,
        **stats,
        **breakdown,
        "current_api_key_id": ctx.api_key_id,
    }
