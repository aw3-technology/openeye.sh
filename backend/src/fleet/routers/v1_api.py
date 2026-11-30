"""Hosted inference API — v1 REST endpoints authenticated by user API keys."""

import logging
from io import BytesIO
from typing import Optional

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
from ..models import (
    DepthResponse,
    DescribeResponse,
    DetectResponse,
    ErrorResponse,
    ModelInfo,
    UsageResponse,
)
from ..services.credits_service import CREDIT_COSTS, Charge, CreditsService
from ..services.inference_service import InferenceService
from ..services.rate_limit_service import RateLimitService
from .v1_stream import stream_router

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Hosted API"])
router.include_router(stream_router)

# Available models
MODELS = [
    ModelInfo(
        id="yolov8",
        name="YOLOv8 Nano",
        task="detection",
        credits_per_call=CREDIT_COSTS["detect"],
        description="Real-time object detection with 80 COCO classes.",
    ),
    ModelInfo(
        id="depth-anything-v2",
        name="Depth Anything V2",
        task="depth",
        credits_per_call=CREDIT_COSTS["depth"],
        description="Monocular depth estimation producing dense depth maps.",
    ),
    ModelInfo(
        id="gpt-4o",
        name="GPT-4o Vision",
        task="description",
        credits_per_call=CREDIT_COSTS["describe"],
        description="Scene description and visual Q&A powered by GPT-4o.",
    ),
]


def _rate_limit_headers(remaining: int, limit: int, reset: int) -> dict[str, str]:
    return {
        "X-RateLimit-Limit": str(limit),
        "X-RateLimit-Remaining": str(remaining),
        "X-RateLimit-Reset": str(reset),
    }


_MAX_PROMPT_LENGTH = 2000  # characters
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


def _confidence(fields: dict, request: Request) -> float:
    raw = _field(fields, request, "confidence")
    if raw is None or raw == "":
        return 0.25
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="confidence must be a number")
    if not 0.0 <= value <= 1.0:
        raise HTTPException(
            status_code=400, detail="confidence must be between 0 and 1"
        )
    return value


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


async def _metered(
    db,
    credits_svc: CreditsService,
    ctx: ApiKeyContext,
    *,
    endpoint: str,
    model: str,
    cost: int,
    request: Request,
    run,
    parse=lambda fields: {},
) -> JSONResponse:
    """Rate limit, read and validate the request, charge, run, and log the call.

    ``parse(fields)`` validates the request's other fields (multipart form,
    JSON body, or {} for a raw image body; the query string is the fallback)
    into keyword options for ``run(image, **options)``.
    The image is decoded before charging so a bad upload costs nothing, and
    failed calls are logged (uncharged) so they count toward the rate limit,
    matching the hosted API in api/v1.ts.
    """
    rate_svc = RateLimitService(db)
    try:
        remaining, reset = await _enforce_rate_limit(rate_svc, ctx)
        contents, fields, _source = await read_image_request(request)
        options = parse(fields)
        image = _decode_image(contents)
        charge = await _enforce_credits(credits_svc, ctx.user_id, cost)
        try:
            result = await run(image, **options)
        except Exception:
            await credits_svc.refund(ctx.user_id, cost, charge=charge)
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
        model=model,
        credits_used=cost,
        inference_ms=result["inference_ms"],
        status_code=200,
    )
    return JSONResponse(
        content={**result, "credits_used": cost},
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


@router.post(
    "/detect",
    response_model=DetectResponse,
    responses=_ERRORS,
    openapi_extra=request_body_schema(_CONFIDENCE),
)
async def detect(
    request: Request,
    ctx: ApiKeyContext = Depends(get_api_key_auth),
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """Run YOLOv8 object detection (multipart file, JSON image_url/image_base64, or raw image)."""
    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/detect",
        model="yolov8",
        cost=CREDIT_COSTS["detect"],
        request=request,
        parse=lambda fields: {"confidence": _confidence(fields, request)},
        run=inference_svc.detect,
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
    """Run depth estimation, same image input as /detect."""
    return await _metered(
        db,
        credits_svc,
        ctx,
        endpoint="/v1/depth",
        model="depth-anything-v2",
        cost=CREDIT_COSTS["depth"],
        request=request,
        run=inference_svc.depth,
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
        cost=CREDIT_COSTS["describe"],
        request=request,
        parse=lambda fields: {"prompt": _prompt(fields, request)},
        run=inference_svc.describe,
    )


@router.get("/models", response_model=list[ModelInfo])
async def list_models(ctx: ApiKeyContext = Depends(get_api_key_auth)):
    """List available models and their credit costs."""
    return [m.model_dump() for m in MODELS]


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

    return {
        "balance": balance,
        "electrum_balance": electrum,
        **stats,
    }
