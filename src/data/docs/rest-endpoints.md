---
title: REST Endpoints
---

The self-hosted server (`openeye serve <model>[,<model>...]`) binds 127.0.0.1 on port 8000 by default and exposes the following REST endpoints. The Agent, Governance, and MLOps sections document the /agent, /governance, and /mlops routes on the same server.

### CORS

By default the server accepts browser requests from https://openeye.sh, https://www.openeye.sh, http://localhost:5173, http://localhost:3000, and http://localhost:8080, and answers Chrome's Private Network Access preflight. That is what lets the openeye.sh dashboard talk to a server on your machine. Set CORS_ORIGINS to a comma-separated list to replace the defaults.

### GET /

A built-in browser page for trying the server.

### GET /health

Health check endpoint.

```json
{
  "status": "ok",
  "model": "yolov8",
  "model_display_name": "YOLOv8",
  "task": "detection",
  "model_loaded": true,
  "uptime_seconds": 123.4,
  "queue": { "active": 0, "queued": 0 }
}
```

### POST /predict

Run inference on an uploaded image. Request: multipart form with a `file` field (max 20 MB). Errors return `{"error": "..."}`. Rate limited to 30 requests per minute per client IP.

| Parameter | In | Default | Description |
|-----------|----|---------|-------------|
| prompt | query | null | Text prompt for open-vocabulary models (e.g. grounding-dino) |
| model | query | primary model | Served model to use (see GET /models); an unknown model gets 404 |

```json
{
  "model": "yolov8",
  "task": "detection",
  "timestamp": "2026-01-15T10:30:00Z",
  "image": {"width": 640, "height": 480, "source": "upload.jpg"},
  "objects": [
    {"label": "person", "confidence": 0.95,
     "bbox": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}}
  ],
  "depth_map": null,
  "segmentation_masks": null,
  "vla_action": null,
  "inference_ms": 12.3
}
```

### POST /perception

Runs one image through the full perception pipeline (scene graph, spatial relationships, safety zones) and returns a PerceptionFrame, the same shape as the /ws/perception stream.

### POST /vlm/analyze

Sends an uploaded image to the configured VLM (needs OPENROUTER_API_KEY or NEBIUS_API_KEY) and returns structured JSON. An optional `prompt` query parameter replaces the default visual bug-detection prompt.

### GET /config & PUT /config

Get or replace the runtime configuration. PUT takes a JSON object and replaces the whole config with it, so send every field you want to keep. From the CLI: `openeye server-config-get` and `openeye server-config-set <key> <value>`.

An optional `server` object in the PUT body changes serving settings live: `models` (served set), `max_loaded`, `max_batch` and `batch_window_ms`. `POST /config/reload` re-reads the `--config` file. That works on every OS; on macOS and Linux, SIGHUP does the same.

### GET /models

Served and loaded models (`default`, `served`, `loaded`, and per-model status). `POST /models/{name}/load` loads one now, `POST /models/{name}/reload` hot-swaps it without dropping in-flight requests, and `DELETE /models/{name}` unloads it (not the default). Pass `model` to `/predict`, `/v1/*` or `/ws` to pick a model.

### POST /jobs

Async inference on images or videos: multipart `file` fields and/or `url`, or JSON `url`/`urls`/`image_base64`/`images_base64`, plus optional `model`, `webhook_url`, `frame_stride`, `max_frames` and `prompt`. Returns 202 with an `id`. Poll `GET /jobs/{id}`, list with `GET /jobs`, and cancel with `DELETE /jobs/{id}`. The webhook receives the job JSON; with `--webhook-secret` it carries `X-OpenEye-Timestamp` and `X-OpenEye-Signature: sha256=HMAC(secret, "<timestamp>.<body>")`.

### POST /streams

`{source, model?, max_fps?, id?}` starts continuous inference on an RTSP/HTTP(S)/HLS URL, a video file or a camera index. `GET /streams` and `GET`/`DELETE /streams/{id}` show and stop streams. Results go to `ws://host:port/ws/streams`.

### GET /metrics

Prometheus-format metrics endpoint (also `/metrics/prometheus`). Returns counters and histograms for request counts, latencies, inference times per model, model loads and evictions, batch sizes, jobs and streams. `?format=json` returns a JSON summary.

### GET /queue/status

Inference queue status. The queue runs one inference at a time and holds up to 16 waiting requests; beyond that, requests get 503.

```json
{"status": "idle", "active": 0, "queued": 0, "max_queue_size": 16, "capacity_percent": 0.0}
```

`status` is one of idle, processing, busy (queue over half full), or overloaded.

### GET /nebius/stats

Nebius Token Factory VLM usage statistics (also `openeye nebius-stats`). `estimated_cost_usd` is a rough estimate at about $0.20 per 1K tokens.

```json
{
  "total_calls": 42,
  "total_tokens_estimated": 8400,
  "total_latency_ms": 21000.0,
  "avg_latency_ms": 500.0,
  "errors": 1,
  "last_call_at": 1710500000.0,
  "model": "Qwen/Qwen2.5-VL-72B-Instruct",
  "provider": "Nebius Token Factory",
  "configured": true,
  "uptime_seconds": 3600.0,
  "estimated_cost_usd": 1.68
}
```

### /v1 routes

The server also mounts the hosted API's routes so `openeye api --server http://localhost:8000` and hosted-API client code can point at it:

| Method | Path | Notes |
|--------|------|-------|
| POST | /v1/detect | Runs the served model; `confidence` from the multipart form field, else the query string (default 0.25) |
| POST | /v1/depth | Runs the served model; use `openeye serve depth-anything` |
| POST | /v1/describe | Uses the served model's prompt support; `prompt` from the multipart form field, else the query string |
| GET | /v1/models | Lists the default (first) served model |
| GET | /v1/usage | Calls and credits counted for your key since the server started |

Differences from the hosted API at https://openeye.sh/v1:

- Auth is `Authorization: Bearer <key>`, or `X-API-Key: <key>` when no Bearer token is sent (same as the hosted API). Any key starting with oe_ is accepted unless the server has a key (`--api-key` or OPENEYE_SERVER_API_KEY); then only that key is, and it's required on every route except /health.
- Credits are counted in memory (detect 1, depth 2, describe 3, from a notional 1,000) and reset on restart. Nothing is charged.
- The hosted API has more routes than this table: /v1/segment, /v1/ocr, /v1/embed, /v1/batch, /v1/uploads, the `model` and `prompt` options on /v1/detect, and `Idempotency-Key` support. See the Hosted API pages.
- Uploads up to 20 MB (larger or empty files get 400). Auth and validation errors use FastAPI's `{"detail": "..."}` body; queue-full (503) and inference failures (500) use `{"error": "..."}`.

### Error Responses

| Status | Description |
|--------|-------------|
| 400 | Cannot decode image (on /v1 routes, also empty or oversized files) |
| 401 | Missing or invalid API key (/v1 routes, or any route when the server has --api-key) |
| 404 | Unknown model in ?model= |
| 413 | File too large (over 20 MB) |
| 429 | Rate limit exceeded (30 requests/minute on /predict) |
| 500 | Inference failed |
| 503 | Server busy (queue full; /predict adds Retry-After: 5), a model failed to load, or VLM / perception pipeline not configured |
