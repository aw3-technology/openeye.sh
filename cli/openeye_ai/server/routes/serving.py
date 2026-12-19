"""Model management, async jobs and stream ingest routes.

GET  /models                      served + loaded models
POST /models/{name}/load          warm a model
POST /models/{name}/reload        hot swap (no dropped requests)
DELETE /models/{name}             unload (not the primary)
POST /jobs                        async job -> id (202)
GET  /jobs, /jobs/{id}            status + results
DELETE /jobs/{id}                 cancel
POST /streams, GET /streams, GET/DELETE /streams/{id}
WS   /ws/streams                  stream results
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile

from openeye_ai.server.api_models import (
    DetailError,
    JobList,
    JobResponse,
    JobSubmitted,
    LoadResponse,
    ModelsResponse,
    ReloadResponse,
    StreamCreate,
    StreamInfo,
    StreamList,
)
from openeye_ai.server.jobs import JobInput, JobInputError, JobQueueFullError
from openeye_ai.server.metrics import ACTIVE_CONNECTIONS
from openeye_ai.server.models import ModelLoadError, UnknownModelError
from openeye_ai.server.state import get_state

logger = logging.getLogger(__name__)

router = APIRouter()

_NOT_FOUND = {404: {"model": DetailError, "description": "Unknown model / id"}}


# ── Models ──────────────────────────────────────────────────────────


@router.get("/models", response_model=ModelsResponse, tags=["models"])
async def list_models(request: Request):
    """Models this server serves, which are loaded, and LRU state."""
    mm = get_state(request).models
    return {
        "default": mm.primary,
        "max_loaded": mm.max_loaded,
        "served": mm.names,
        "loaded": mm.loaded_names(),
        "models": mm.status(),
    }


def _resolve_or_404(mm, name: str) -> str:
    try:
        return mm.resolve(name)
    except UnknownModelError as exc:
        raise HTTPException(404, str(exc))


@router.post(
    "/models/{name}/load",
    response_model=LoadResponse,
    tags=["models"],
    responses={**_NOT_FOUND, 503: {"model": DetailError}},
)
async def load_model(name: str, request: Request):
    """Load a served model now instead of on its first request."""
    mm = get_state(request).models
    name = _resolve_or_404(mm, name)
    try:
        await mm.ensure_loaded(name)
    except ModelLoadError as exc:
        raise HTTPException(503, str(exc))
    return {"model": name, "loaded": True}


@router.post(
    "/models/{name}/reload",
    response_model=ReloadResponse,
    tags=["models"],
    responses={**_NOT_FOUND, 503: {"model": DetailError}},
)
async def reload_model(name: str, request: Request):
    """Load a fresh instance (e.g. new weights on disk), swap it in atomically
    and release the old one once its in-flight requests finish."""
    mm = get_state(request).models
    name = _resolve_or_404(mm, name)
    try:
        return await mm.reload(name)
    except ModelLoadError as exc:
        raise HTTPException(503, str(exc))


@router.delete(
    "/models/{name}",
    response_model=LoadResponse,
    tags=["models"],
    responses={**_NOT_FOUND, 409: {"model": DetailError}},
)
async def unload_model(name: str, request: Request):
    """Release a loaded model's memory. It reloads on its next request."""
    mm = get_state(request).models
    name = _resolve_or_404(mm, name)
    if name == mm.primary:
        raise HTTPException(409, "The primary model stays loaded")
    await mm.unload(name)
    return {"model": name, "loaded": False}


# ── Jobs ────────────────────────────────────────────────────────────

_JOB_FIELDS = {
    "model": {"type": "string", "description": "Served model (default: primary)"},
    "webhook_url": {
        "type": "string",
        "format": "uri",
        "description": "POSTed the job JSON when it finishes (signed with --webhook-secret)",
    },
    "frame_stride": {"type": "integer", "minimum": 1, "default": 1},
    "max_frames": {"type": "integer", "minimum": 1, "default": 300},
    "prompt": {
        "type": "string",
        "description": "Text prompt for prompt-capable models",
    },
}
JOB_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "file": {
                            "type": "array",
                            "items": {"type": "string", "format": "binary"},
                            "description": "Image(s) and/or video(s)",
                        },
                        "url": {
                            "type": "array",
                            "items": {"type": "string", "format": "uri"},
                        },
                        **_JOB_FIELDS,
                    },
                }
            },
            "application/json": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "format": "uri"},
                        "urls": {"type": "array", "items": {"type": "string"}},
                        "image_base64": {"type": "string"},
                        "images_base64": {"type": "array", "items": {"type": "string"}},
                        **_JOB_FIELDS,
                    },
                }
            },
        },
    }
}


async def _read_upload(file: UploadFile, limit: int) -> bytes:
    chunks, total = [], 0
    while chunk := await file.read(1024 * 1024):
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                413, f"{file.filename or 'upload'} is too large (max {limit} bytes)"
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _b64(data: str) -> bytes:
    try:
        raw = data.split(",", 1)[1] if data.startswith("data:") else data
        return base64.b64decode(raw)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "images_base64 entries must be base64")


def _int_field(value: Any, name: str, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise HTTPException(400, f"{name} must be an integer")


@router.post(
    "/jobs",
    status_code=202,
    response_model=JobSubmitted,
    tags=["jobs"],
    openapi_extra=JOB_BODY,
    responses={
        400: {"model": DetailError},
        404: {"model": DetailError},
        413: {"model": DetailError},
        429: {"model": DetailError, "description": "Too many pending jobs"},
    },
)
async def create_job(request: Request):
    """Queue images/videos (uploads or public URLs) for async inference.

    Poll ``GET /jobs/{id}`` or pass ``webhook_url`` to be called when done.
    """
    state = get_state(request)
    jobs = state.jobs
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    inputs: list[JobInput] = []
    if ctype == "multipart/form-data":
        form = await request.form()
        for key in ("file", "files"):
            for f in form.getlist(key):
                if isinstance(f, UploadFile):
                    inputs.append(
                        JobInput(
                            source=f.filename or "upload",
                            data=await _read_upload(f, jobs.max_fetch_bytes),
                            content_type=f.content_type,
                        )
                    )
        for key in ("url", "urls"):
            for u in form.getlist(key):
                if isinstance(u, str) and u:
                    inputs.append(JobInput(source=u, url=u))
        fields: dict[str, Any] = {k: v for k, v in form.items() if isinstance(v, str)}
    elif ctype == "application/json":
        try:
            fields = await request.json()
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400, "Invalid JSON body")
        if not isinstance(fields, dict):
            raise HTTPException(400, "JSON body must be an object")
        urls = list(fields.get("urls") or [])
        if fields.get("url"):
            urls.insert(0, fields["url"])
        inputs.extend(JobInput(source=str(u), url=str(u)) for u in urls if u)
        b64s = list(fields.get("images_base64") or [])
        if fields.get("image_base64"):
            b64s.insert(0, fields["image_base64"])
        inputs.extend(
            JobInput(source=f"base64[{i}]", data=_b64(b)) for i, b in enumerate(b64s)
        )
    else:
        raise HTTPException(415, "Send multipart/form-data (file, url fields) or JSON")

    try:
        job = jobs.submit(
            inputs,
            model=fields.get("model") or None,
            webhook_url=fields.get("webhook_url") or None,
            frame_stride=_int_field(fields.get("frame_stride"), "frame_stride", 1),
            max_frames=_int_field(fields.get("max_frames"), "max_frames", 300),
            prompt=fields.get("prompt") or None,
        )
    except UnknownModelError as exc:
        raise HTTPException(404, str(exc))
    except JobInputError as exc:
        raise HTTPException(400, str(exc))
    except JobQueueFullError as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": "5"})
    return JSONResponse(
        {
            "id": job.id,
            "status": job.status,
            "model": job.model,
            "status_url": f"/jobs/{job.id}",
        },
        status_code=202,
    )


@router.get("/jobs", response_model=JobList, tags=["jobs"])
async def list_jobs(request: Request):
    """Recent jobs (newest first), without results."""
    return {
        "jobs": [
            j.to_dict(include_results=False) for j in get_state(request).jobs.list()
        ]
    }


@router.get(
    "/jobs/{job_id}", response_model=JobResponse, tags=["jobs"], responses=_NOT_FOUND
)
async def get_job(job_id: str, request: Request):
    job = get_state(request).jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job.to_dict()


@router.delete(
    "/jobs/{job_id}", response_model=JobResponse, tags=["jobs"], responses=_NOT_FOUND
)
async def cancel_job(job_id: str, request: Request):
    """Cancel a queued or running job."""
    job = get_state(request).jobs.cancel(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job.to_dict(include_results=False)


# ── Streams ─────────────────────────────────────────────────────────


@router.post(
    "/streams",
    status_code=201,
    response_model=StreamInfo,
    tags=["streams"],
    responses={400: {"model": DetailError}, 404: {"model": DetailError}},
)
async def create_stream(body: StreamCreate, request: Request):
    """Start continuous inference on a video source; results go to
    ``/ws/streams`` and to ``/ws?subscribe=streams`` subscribers."""
    streams = get_state(request).streams
    try:
        stream = await streams.add(
            body.source, model=body.model, max_fps=body.max_fps, stream_id=body.id
        )
    except UnknownModelError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return stream.to_dict()


@router.get("/streams", response_model=StreamList, tags=["streams"])
async def list_streams(request: Request):
    streams = get_state(request).streams
    return {
        "streams": [s.to_dict() for s in streams.list()],
        "subscribers": streams.hub.count,
    }


@router.get(
    "/streams/{stream_id}",
    response_model=StreamInfo,
    tags=["streams"],
    responses=_NOT_FOUND,
)
async def get_stream(stream_id: str, request: Request):
    stream = get_state(request).streams.get(stream_id)
    if stream is None:
        raise HTTPException(404, "Stream not found")
    return stream.to_dict()


@router.delete(
    "/streams/{stream_id}", status_code=204, tags=["streams"], responses=_NOT_FOUND
)
async def delete_stream(stream_id: str, request: Request):
    if not await get_state(request).streams.remove(stream_id):
        raise HTTPException(404, "Stream not found")


def parse_subscription(value: str | None) -> set[str] | None | bool:
    """``"streams"``/``"all"``/``"*"`` -> None (every stream), ``"a,b"`` -> {"a","b"},
    empty -> False (no subscription)."""
    if not value:
        return False
    if value in ("streams", "all", "*"):
        return None
    return {s.strip() for s in value.split(",") if s.strip()}


async def websocket_streams(ws: WebSocket):
    """Receive every stream's results (or ``?stream=<id>,<id>``)."""
    await ws.accept()
    ACTIVE_CONNECTIONS.inc()
    hub = get_state(ws).streams.hub
    sub = (
        parse_subscription(ws.query_params.get("stream"))
        if ws.query_params.get("stream")
        else None
    )
    hub.subscribe(ws, sub if sub is not False else None)
    try:
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text("pong")
                continue
            try:
                data = json.loads(msg)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get("action") == "subscribe":
                streams = data.get("streams")
                hub.subscribe(ws, set(streams) if streams else None)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(ws)
        ACTIVE_CONNECTIONS.dec()


router.websocket("/ws/streams")(websocket_streams)
