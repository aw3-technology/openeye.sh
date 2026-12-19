"""Pydantic response models so /docs (OpenAPI) documents the server's API."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    error: str = Field(description="Human-readable error message")


class DetailError(BaseModel):
    detail: str


class ServedModel(BaseModel):
    name: str = Field(description="Registry key, pass it as the `model` parameter")
    display_name: str
    task: str
    loaded: bool = Field(description="Resident in memory right now")
    primary: bool = Field(description="Default model; loaded at startup, never evicted")
    in_flight: int = Field(description="Requests currently using it")
    loaded_at: Optional[float] = None
    last_used: Optional[float] = None
    loads: int = Field(
        description="Times loaded (first request, after eviction, reload)"
    )
    requests: int
    last_error: Optional[str] = None


class ModelsResponse(BaseModel):
    default: str = Field(description="Model used when a request names none")
    max_loaded: Optional[int] = Field(
        description="LRU cap on resident models (null = no cap)"
    )
    served: list[str]
    loaded: list[str]
    models: list[ServedModel]


class ReloadResponse(BaseModel):
    model: str
    reloaded: bool
    in_flight_on_old: int = Field(
        description="Requests still finishing on the previous instance; it is released after them"
    )


class LoadResponse(BaseModel):
    model: str
    loaded: bool


class QueueInfo(BaseModel):
    active: int
    queued: int


class HealthResponse(BaseModel):
    status: str
    model: str
    model_display_name: str
    task: str
    model_loaded: bool
    uptime_seconds: float
    queue: QueueInfo
    models: list[str] = Field(default_factory=list, description="Served models")
    loaded_models: list[str] = Field(default_factory=list)
    auth_required: bool = False


class JobProgress(BaseModel):
    inputs_done: int
    inputs_total: int


class JobInputInfo(BaseModel):
    index: int
    source: str
    kind: Optional[Literal["image", "video"]] = None


class JobWebhook(BaseModel):
    url: str
    delivered: bool
    attempts: int
    last_status: Optional[int] = None
    last_error: Optional[str] = None


class JobResponse(BaseModel):
    id: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    model: str
    created_at: float
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    progress: JobProgress
    inputs: list[JobInputInfo]
    error: Optional[str] = None
    webhook: Optional[JobWebhook] = None
    results: Optional[list[dict[str, Any]]] = Field(
        default=None,
        description=(
            "One entry per input: {index, source, kind:'image', result: PredictionResult} "
            "or {index, source, kind:'video', fps, frame_count, frames_processed, "
            "frames:[{frame, timestamp_ms, result}]} or {index, source, error}"
        ),
    )


class JobSubmitted(BaseModel):
    id: str
    status: str
    model: str
    status_url: str


class JobList(BaseModel):
    jobs: list[JobResponse]


class StreamCreate(BaseModel):
    source: str = Field(
        description="rtsp://, rtmp://, http(s):// (MJPEG/HLS .m3u8), a video file path, or a camera index like '0'",
        examples=["rtsp://192.168.1.20:554/stream1", "0"],
    )
    model: Optional[str] = Field(
        default=None, description="Served model; default the primary"
    )
    max_fps: Optional[float] = Field(
        default=None, gt=0, description="Inference rate cap"
    )
    id: Optional[str] = Field(
        default=None, description="Stream id (generated if omitted)"
    )


class StreamInfo(BaseModel):
    id: str
    source: str | int
    model: str
    max_fps: float
    status: str = Field(
        description="starting | running | reconnecting | ended | stopped"
    )
    created_at: float
    frames_read: int
    frames_processed: int
    frames_dropped: int
    reconnects: int
    last_error: Optional[str] = None
    last_result_at: Optional[float] = None


class StreamList(BaseModel):
    streams: list[StreamInfo]
    subscribers: int


class ConfigApplied(BaseModel):
    status: str
    applied: dict[str, Any] = Field(default_factory=dict)
