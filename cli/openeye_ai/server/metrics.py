"""Prometheus metrics for the OpenEye inference server."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, Info

REQUEST_COUNT = Counter(
    "openeye_requests_total",
    "Total number of requests",
    ["method", "endpoint", "status"],
)

REQUEST_LATENCY = Histogram(
    "openeye_request_duration_seconds",
    "Request latency in seconds",
    ["method", "endpoint"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

INFERENCE_LATENCY = Histogram(
    "openeye_inference_duration_seconds",
    "Model inference latency in seconds",
    ["model"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

MODEL_INFO = Info(
    "openeye_model",
    "Information about the loaded model",
)

ACTIVE_CONNECTIONS = Gauge(
    "openeye_active_websocket_connections",
    "Number of active WebSocket connections",
)

# ── Multi-model serving, batching, jobs, streams ─────────────────────

MODELS_LOADED = Gauge(
    "openeye_models_loaded",
    "Number of models currently resident in memory",
)

MODEL_LOADS = Counter(
    "openeye_model_loads_total",
    "Model loads (including lazy first-request loads and reloads)",
    ["model"],
)

MODEL_EVICTIONS = Counter(
    "openeye_model_evictions_total",
    "Models evicted by the LRU policy (--max-loaded)",
    ["model"],
)

MODEL_RELOADS = Counter(
    "openeye_model_reloads_total",
    "Hot reloads (POST /models/{name}/reload)",
    ["model"],
)

MODEL_LOAD_LATENCY = Histogram(
    "openeye_model_load_duration_seconds",
    "Time to load a model",
    ["model"],
    buckets=(0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0),
)

QUEUE_DEPTH = Gauge(
    "openeye_inference_queue_depth",
    "Inference requests waiting for a worker",
)

QUEUE_ACTIVE = Gauge(
    "openeye_inference_active",
    "Inference calls (or batches) currently running",
)

BATCH_SIZE = Histogram(
    "openeye_batch_size",
    "Items per dynamic batch",
    buckets=(1, 2, 4, 8, 16, 32, 64),
)

JOBS_TOTAL = Counter(
    "openeye_jobs_total",
    "Async jobs by final status",
    ["status"],
)

JOBS_PENDING = Gauge(
    "openeye_jobs_pending",
    "Async jobs queued or running",
)

WEBHOOK_DELIVERIES = Counter(
    "openeye_webhook_deliveries_total",
    "Job webhook deliveries by outcome",
    ["outcome"],
)

STREAMS_ACTIVE = Gauge(
    "openeye_streams_active",
    "Ingest streams currently registered",
)

STREAM_FRAMES = Counter(
    "openeye_stream_frames_total",
    "Frames run through inference per ingest stream",
    ["stream"],
)

STREAM_RECONNECTS = Counter(
    "openeye_stream_reconnects_total",
    "Reconnect attempts per ingest stream",
    ["stream"],
)

AUTH_FAILURES = Counter(
    "openeye_auth_failures_total",
    "Requests rejected for a missing or invalid API key",
    ["transport"],
)
