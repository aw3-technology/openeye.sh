"""WebSocket streaming inference endpoint — extracted from v1_api."""

import base64
import json
import logging
from io import BytesIO

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from PIL import Image

from ..deps import get_credits_service, get_db, get_inference_service, lookup_api_key
from ..services.credits_service import CREDIT_COSTS, CreditsService
from ..services.inference_service import InferenceService
from ..services.rate_limit_service import RateLimitService

logger = logging.getLogger(__name__)

_DEFAULT_PROMPT = "Describe what you see in this image."
_MAX_PROMPT_LENGTH = 2000
# Stream model -> (model id logged to api_usage_log, credits per frame), the
# same ids and costs as the one-shot /v1/detect, /v1/depth and /v1/describe.
_STREAM_MODELS = {
    "rfdetr-nano": ("rfdetr-nano", CREDIT_COSTS["stream_frame"]),
    "depth": ("depth-anything-v2", CREDIT_COSTS["depth"]),
    "describe": ("gpt-4o", CREDIT_COSTS["describe"]),
}

stream_router = APIRouter(tags=["Hosted API"])


@stream_router.websocket("/stream")
async def stream(
    websocket: WebSocket,
    db=Depends(get_db),
    credits_svc: CreditsService = Depends(get_credits_service),
    inference_svc: InferenceService = Depends(get_inference_service),
):
    """Real-time streaming inference over WebSocket.

    Protocol:
    1. Client connects and sends auth JSON: {"api_key": "oe_xxx"}
    2. Server validates and sends: {"status": "authenticated"}
    3. Client sends config (optional, any time):
       {"model": "rfdetr-nano" | "depth" | "describe", "confidence": 0.3, "prompt": "..."}
    4. Client sends base64-encoded image frames as text messages
    5. Server responds per frame with the configured model's result, charged
       at that model's rate (rfdetr-nano 1 credit, depth 2, describe 3)
    """
    # Step 1: Authenticate BEFORE accepting to avoid resource leaks
    try:
        # Accept first to receive the auth message (WebSocket protocol requires it)
        await websocket.accept()
        auth_msg = await websocket.receive_json()
    except Exception:
        try:
            await websocket.close(code=4001, reason="Expected JSON auth message")
        except Exception:
            pass
        return

    raw_key = auth_msg.get("api_key", "")
    if not raw_key or not raw_key.startswith("oe_"):
        await websocket.close(code=4001, reason="Invalid API key format")
        return

    ctx = lookup_api_key(db, raw_key)
    if ctx is None:
        await websocket.close(code=4001, reason="Invalid API key")
        return

    await websocket.send_json({"status": "authenticated"})

    # Step 2: Optionally receive config
    model = "rfdetr-nano"
    confidence = 0.25
    prompt = _DEFAULT_PROMPT

    # Step 3: Process frames
    rate_svc = RateLimitService(db)

    try:
        while True:
            msg = await websocket.receive_text()

            # Check if it's a config message
            if msg.startswith("{") and msg.endswith("}"):
                try:
                    config = json.loads(msg)
                    if isinstance(config, dict) and any(
                        k in config for k in ("model", "confidence", "prompt")
                    ):
                        if "model" in config:
                            if config["model"] not in _STREAM_MODELS:
                                await websocket.send_json(
                                    {
                                        "error": f"Unsupported model: {config['model']}. Use: {', '.join(sorted(_STREAM_MODELS))}"
                                    }
                                )
                                continue
                            model = config["model"]
                        if "confidence" in config:
                            value = float(config["confidence"])
                            if not 0.0 <= value <= 1.0:
                                raise ValueError("confidence out of range")
                            confidence = value
                        if "prompt" in config:
                            if (
                                not isinstance(config["prompt"], str)
                                or len(config["prompt"]) > _MAX_PROMPT_LENGTH
                            ):
                                raise ValueError("bad prompt")
                            prompt = config["prompt"] or _DEFAULT_PROMPT
                        await websocket.send_json(
                            {"status": "configured", "model": model}
                        )
                        continue
                except json.JSONDecodeError:
                    pass
                except (TypeError, ValueError):
                    await websocket.send_json(
                        {
                            "error": "Invalid config: confidence must be 0-1, "
                            f"prompt a string up to {_MAX_PROMPT_LENGTH} characters"
                        }
                    )
                    continue

            # It's a frame — decode base64 image
            try:
                img_bytes = base64.b64decode(msg)
                image = Image.open(BytesIO(img_bytes)).convert("RGB")
            except Exception:
                await websocket.send_json({"error": "Cannot decode image frame"})
                continue

            usage_model, cost = _STREAM_MODELS[model]

            # Rate limit check
            allowed, remaining, reset = await rate_svc.check_rate_limit(
                ctx.api_key_id, ctx.rate_limit
            )
            if not allowed:
                await websocket.send_json({"error": "Rate limit exceeded"})
                continue

            # Credit check
            charge = await credits_svc.charge(ctx.user_id, cost)
            if charge is None:
                await websocket.send_json({"error": "Insufficient credits"})
                continue

            # Run inference — refund credits on failure
            try:
                if model == "depth":
                    result = await inference_svc.depth(image)
                elif model == "describe":
                    result = await inference_svc.describe(image, prompt=prompt)
                else:
                    result = await inference_svc.detect(image, confidence=confidence)
            except Exception:
                await credits_svc.refund(ctx.user_id, cost, charge=charge)
                await websocket.send_json({"error": "Inference failed"})
                continue

            await rate_svc.log_usage(
                api_key_id=ctx.api_key_id,
                user_id=ctx.user_id,
                endpoint="/v1/stream",
                model=usage_model,
                credits_used=cost,
                inference_ms=result["inference_ms"],
                status_code=200,
            )

            await websocket.send_json({**result, "credits_used": cost})

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected: %s", ctx.key_prefix)
    except Exception as exc:
        logger.error("WebSocket error: %s", exc)
        await websocket.close(code=1011, reason="Internal error")
