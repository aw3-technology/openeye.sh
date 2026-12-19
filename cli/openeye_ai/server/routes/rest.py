"""REST API routes for the OpenEye server."""

from __future__ import annotations

import io
import logging
import time
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from PIL import Image, UnidentifiedImageError
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from openeye_ai.schema import ImageInfo, PredictionResult
from openeye_ai.server.api_models import ConfigApplied, ErrorResponse, HealthResponse
from openeye_ai.server.inference import (
    ModelLoadError,
    UnknownModelError,
    build_result,
    predict_image,
)
from openeye_ai.server.metrics import INFERENCE_LATENCY
from openeye_ai.server.queue import QueueFullError
from openeye_ai.server.rate_limit import PREDICT_LIMIT, limiter
from openeye_ai.server.state import get_state, nebius_stats

logger = logging.getLogger(__name__)

_DASHBOARD_PATH = Path(__file__).resolve().parents[1] / "dashboard.html"

# Max upload size: 20 MB
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def dashboard():
    return _DASHBOARD_PATH.read_text(encoding="utf-8")


@router.get("/health", response_model=HealthResponse)
async def health(request: Request):
    state = get_state(request)
    mm = state.models
    return {
        "status": "ok",
        "model": state.model_name,
        "model_display_name": state.model_info.get("name", state.model_name),
        "task": state.model_info.get("task", "unknown"),
        "model_loaded": state.adapter._loaded
        if hasattr(state.adapter, "_loaded")
        else True,
        "uptime_seconds": round(time.time() - state.start_time, 1),
        "queue": {
            "active": state.inference_queue.active_count,
            "queued": state.inference_queue.queue_size,
        },
        "models": mm.names if mm is not None else [state.model_name],
        "loaded_models": mm.loaded_names() if mm is not None else [state.model_name],
        "auth_required": bool(state.api_key),
    }


_PREDICT_ERRORS = {
    400: {"model": ErrorResponse, "description": "Image can't be decoded"},
    404: {"model": ErrorResponse, "description": "Model not served"},
    413: {"model": ErrorResponse, "description": "Upload too large"},
    500: {"model": ErrorResponse, "description": "Inference failed"},
    503: {"model": ErrorResponse, "description": "Queue full or model failed to load"},
}


@router.post(
    "/predict",
    response_model=PredictionResult,
    responses=_PREDICT_ERRORS,
    summary="Run inference on an uploaded image",
)
@limiter.limit(PREDICT_LIMIT)
async def predict(
    request: Request,
    file: UploadFile = File(..., description="Image (JPEG, PNG, WebP...)"),
    prompt: Optional[str] = Query(None, description="Text prompt (for grounding-dino)"),
    model: Optional[str] = Query(
        None,
        description="Served model to use (see GET /models). Default: the primary model.",
    ),
):
    state = get_state(request)
    contents = await file.read()
    if len(contents) > _MAX_UPLOAD_BYTES:
        return JSONResponse(
            {
                "error": f"File too large ({len(contents)} bytes). Max: {_MAX_UPLOAD_BYTES}."
            },
            status_code=413,
        )

    try:
        img = Image.open(io.BytesIO(contents)).convert("RGB")
    except (UnidentifiedImageError, Exception):
        return JSONResponse({"error": "Cannot decode image."}, status_code=400)

    w, h = img.size

    try:
        result_data, name, info = await predict_image(
            state, img, model=model, prompt=prompt
        )
    except UnknownModelError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    except ModelLoadError as e:
        return JSONResponse({"error": str(e)}, status_code=503)
    except QueueFullError:
        return JSONResponse(
            {"error": "Server busy. Try again later."},
            status_code=503,
            headers={"Retry-After": "5"},
        )
    except Exception as e:
        logger.error("Inference failed: %s", e)
        return JSONResponse(
            {"error": "Inference failed. Please try again."}, status_code=500
        )

    result = build_result(result_data, name, info, w, h, file.filename or "upload")
    return JSONResponse(result.model_dump())


_PROM_RESPONSES = {
    200: {
        "description": "Prometheus text exposition format (default) or a JSON summary",
        "content": {"text/plain": {}, "application/json": {}},
    }
}


def _refresh_gauges(state) -> None:
    from openeye_ai.server import metrics as m

    q = state.inference_queue
    m.QUEUE_DEPTH.set(q.queue_size)
    m.QUEUE_ACTIVE.set(q.active_count)
    if state.models is not None:
        m.MODELS_LOADED.set(state.models.loaded_count)
    if state.jobs is not None:
        m.JOBS_PENDING.set(state.jobs.pending)
    if state.streams is not None:
        m.STREAMS_ACTIVE.set(len(state.streams.list()))


def _prometheus_response() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _metrics_json(state) -> dict:
    from openeye_ai.server.metrics import INFERENCE_LATENCY, REQUEST_COUNT

    requests_total = 0.0
    for metric in REQUEST_COUNT.collect():
        for sample in metric.samples:
            if sample.name.endswith("_total"):
                requests_total += sample.value
    inference: dict[str, dict] = {}
    for metric in INFERENCE_LATENCY.collect():
        for sample in metric.samples:
            model = sample.labels.get("model")
            if sample.name.endswith("_count"):
                inference.setdefault(model, {})["count"] = int(sample.value)
            elif sample.name.endswith("_sum"):
                inference.setdefault(model, {})["total_seconds"] = sample.value
    for v in inference.values():
        n = v.get("count", 0)
        v["avg_ms"] = round(v.get("total_seconds", 0.0) / n * 1000, 2) if n else None
    q = state.inference_queue
    return {
        "uptime_seconds": round(time.time() - state.start_time, 1),
        "requests_total": int(requests_total),
        "inference": inference,
        "queue": {
            "active": q.active_count,
            "queued": q.queue_size,
            "max_queue_size": q.max_queue_size,
            "max_batch": q.max_batch,
            "batch_window_ms": q.batch_window_ms,
            "batches_run": q.batches_run,
            "items_batched": q.items_batched,
        },
        "models": {
            "served": state.models.names if state.models else [state.model_name],
            "loaded": state.models.loaded_names()
            if state.models
            else [state.model_name],
        },
        "jobs": {"pending": state.jobs.pending if state.jobs else 0},
        "streams": {
            "active": len(state.streams.list()) if state.streams else 0,
            "subscribers": state.streams.hub.count if state.streams else 0,
        },
    }


@router.get("/metrics", responses=_PROM_RESPONSES)
async def metrics(
    request: Request,
    format: Literal["prometheus", "json"] = Query(
        "prometheus", description="prometheus (text exposition) or json"
    ),
):
    """Prometheus metrics (scrape this), or ``?format=json`` for a summary."""
    state = get_state(request)
    _refresh_gauges(state)
    if format == "json":
        return JSONResponse(_metrics_json(state))
    return _prometheus_response()


@router.get("/metrics/prometheus", responses=_PROM_RESPONSES)
async def metrics_prometheus(request: Request):
    """Prometheus text exposition format (same as ``/metrics``)."""
    _refresh_gauges(get_state(request))
    return _prometheus_response()


@router.get("/queue/status")
async def queue_status(request: Request):
    state = get_state(request)
    active = state.inference_queue.active_count
    queued = state.inference_queue.queue_size
    max_size = state.inference_queue.max_queue_size
    capacity_pct = round((queued / max_size) * 100, 1) if max_size else 0.0
    if active == 0 and queued == 0:
        status = "idle"
    elif queued >= max_size:
        status = "overloaded"
    elif capacity_pct > 50:
        status = "busy"
    else:
        status = "processing"
    return {
        "status": status,
        "active": active,
        "queued": queued,
        "max_queue_size": max_size,
        "capacity_percent": capacity_pct,
    }


@router.get("/nebius/stats")
async def nebius_stats_endpoint(request: Request):
    """Return Nebius Token Factory VLM usage statistics."""
    state = get_state(request)
    stats = dict(nebius_stats)
    stats["uptime_seconds"] = round(time.time() - state.start_time, 1)
    # Estimate cost based on token usage (rough per-1K-token pricing)
    tokens = stats.get("total_tokens_estimated", 0)
    stats["estimated_cost_usd"] = round(tokens * 0.0002, 4)  # ~$0.20 per 1K tokens
    return JSONResponse(stats)


@router.get("/config")
async def get_config(request: Request):
    state = get_state(request)
    return JSONResponse(state.runtime_config)


@router.put("/config", response_model=ConfigApplied)
async def put_config(request: Request):
    """Replace the runtime config (vlm_model, cortex_llm, governance_config...).

    An optional ``server`` object changes serving settings live:
    ``models`` (served set), ``max_loaded``, ``max_batch``, ``batch_window_ms``.
    """
    state = get_state(request)
    config = await request.json()
    try:
        applied = state.apply_config(config)
    except KeyError as e:
        return JSONResponse({"error": f"Unknown model: {e}"}, status_code=404)
    except (ValueError, TypeError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"status": "ok", "applied": applied}


@router.post("/config/reload", response_model=ConfigApplied)
async def reload_config(request: Request):
    """Re-read the ``--config`` file (same as sending the server SIGHUP)."""
    state = get_state(request)
    if not state.config_path:
        return JSONResponse(
            {"error": "Server was started without --config"}, status_code=409
        )
    try:
        applied = state.reload_config_file()
    except Exception as e:
        return JSONResponse({"error": f"Config reload failed: {e}"}, status_code=400)
    return {"status": "ok", "applied": applied}


# ────────────────────────────────────────────────────────────────────────
#  Viziera integration endpoints — REST wrappers for VLM analysis.
#  These let Viziera's testing engine send screenshots for structured
#  visual analysis without needing a WebSocket connection.
# ────────────────────────────────────────────────────────────────────────


@router.post("/vlm/analyze")
async def vlm_analyze(
    request: Request,
    file: UploadFile,
    prompt: Optional[str] = Query(
        None,
        description="Custom analysis prompt. If omitted, performs general visual bug detection.",
    ),
):
    """Run VLM analysis on an uploaded image and return structured JSON.

    Used by Viziera for visual bug detection, accessibility checks, and
    scene understanding. The VLM is prompted to return JSON so the result
    can be programmatically consumed.
    """
    import asyncio
    import base64

    from openeye_ai.vlm import create_async_vlm_client

    state = get_state(request)
    contents = await file.read()
    if len(contents) > _MAX_UPLOAD_BYTES:
        return JSONResponse({"error": "File too large."}, status_code=413)

    try:
        img = Image.open(io.BytesIO(contents)).convert("RGB")
    except (UnidentifiedImageError, Exception):
        return JSONResponse({"error": "Cannot decode image."}, status_code=400)

    # Resolve VLM provider
    nebius_key, nebius_base, nebius_model = state.resolve_vlm_model()
    vlm_client, _ = create_async_vlm_client(nebius_key, nebius_base, nebius_model)
    if not vlm_client:
        return JSONResponse(
            {"error": "VLM not configured. Set NEBIUS_API_KEY or OPENROUTER_API_KEY."},
            status_code=503,
        )

    # Encode as JPEG for VLM
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    img_b64 = base64.b64encode(buf.getvalue()).decode()

    default_prompt = (
        "Analyze this web page screenshot for visual bugs. Check for:\n"
        "1. Layout shifts or overlapping elements\n"
        "2. Text truncation or overflow\n"
        "3. Broken images\n"
        "4. Responsive issues (overflow)\n"
        "5. Contrast issues\n"
        "6. Missing content (stuck spinners, blank areas)\n"
        "7. Misaligned elements\n\n"
        'Return JSON: {"bugs": [{"type": "string", "description": "string", '
        '"severity": "high|medium|low", "region": {"x":0,"y":0,"width":0,"height":0}}]}\n'
        'If no bugs found, return: {"bugs": []}'
    )

    t0 = time.time()
    try:
        resp = await asyncio.wait_for(
            vlm_client.chat.completions.create(
                model=nebius_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{img_b64}"
                                },
                            },
                            {"type": "text", "text": prompt or default_prompt},
                        ],
                    },
                ],
                max_tokens=1024,
            ),
            timeout=30.0,
        )
        latency_ms = (time.time() - t0) * 1000
        content = resp.choices[0].message.content or ""

        # Track stats
        nebius_stats["total_calls"] += 1
        nebius_stats["total_latency_ms"] += latency_ms
        nebius_stats["avg_latency_ms"] = (
            nebius_stats["total_latency_ms"] / nebius_stats["total_calls"]
        )
        nebius_stats["last_call_at"] = time.time()

        # Try to extract JSON from the response
        import json as _json

        result: dict = {"raw": content, "inference_ms": round(latency_ms, 1)}
        try:
            # Find JSON in the response (may be wrapped in markdown code blocks)
            json_start = content.find("{")
            json_end = content.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                parsed = _json.loads(content[json_start:json_end])
                result.update(parsed)
        except _json.JSONDecodeError:
            pass

        return JSONResponse(result)

    except asyncio.TimeoutError:
        nebius_stats["errors"] += 1
        return JSONResponse(
            {"error": "VLM analysis timed out after 30s."},
            status_code=504,
        )
    except Exception as e:
        nebius_stats["errors"] += 1
        logger.error("VLM analyze failed: %s", e)
        return JSONResponse(
            {"error": f"VLM analysis failed: {e}"},
            status_code=500,
        )


@router.post("/perception")
async def perception_rest(
    request: Request,
    file: UploadFile,
):
    """Run the full perception pipeline on an uploaded image (REST).

    Returns the same scene graph, safety alerts, and spatial relationships
    as the /ws/perception WebSocket, but via a single REST call.
    """
    import numpy as np

    state = get_state(request)
    contents = await file.read()
    if len(contents) > _MAX_UPLOAD_BYTES:
        return JSONResponse({"error": "File too large."}, status_code=413)

    try:
        img = Image.open(io.BytesIO(contents)).convert("RGB")
    except (UnidentifiedImageError, Exception):
        return JSONResponse({"error": "Cannot decode image."}, status_code=400)

    img_w, img_h = img.size
    pipeline = state.get_pipeline()

    if pipeline is not None:
        frame_np = np.array(img)

        def run_pipeline():
            t0 = time.time()
            result = pipeline.process_frame(frame=frame_np)
            INFERENCE_LATENCY.labels(model=state.model_name).observe(time.time() - t0)
            return result

        try:
            from openeye_ai.server.state import normalize_frame_bboxes

            perception_frame = await state.inference_queue.submit(run_pipeline)
            frame_dict = perception_frame.model_dump()
            frame_dict = normalize_frame_bboxes(frame_dict, img_w, img_h)
            return JSONResponse(frame_dict)
        except QueueFullError:
            return JSONResponse(
                {"error": "Server busy."},
                status_code=503,
                headers={"Retry-After": "5"},
            )
        except Exception as e:
            logger.error("Perception pipeline failed: %s", e)
            return JSONResponse({"error": "Pipeline failed."}, status_code=500)
    else:
        # No pipeline available — fall back to basic detection
        def run_basic():
            t0 = time.time()
            data = state.adapter.predict(img)
            INFERENCE_LATENCY.labels(model=state.model_name).observe(time.time() - t0)
            return data

        try:
            result_data = await state.inference_queue.submit(run_basic)
        except QueueFullError:
            return JSONResponse(
                {"error": "Server busy."},
                status_code=503,
                headers={"Retry-After": "5"},
            )
        except Exception as e:
            logger.error("Detection failed: %s", e)
            return JSONResponse({"error": "Detection failed."}, status_code=500)

        result = PredictionResult(
            model=state.model_name,
            task=state.model_info["task"],
            image=ImageInfo(
                width=img_w, height=img_h, source=file.filename or "upload"
            ),
            **result_data,
        )
        return JSONResponse(result.model_dump())
