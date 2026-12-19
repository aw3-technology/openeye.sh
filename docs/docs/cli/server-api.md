# Server API Reference

The OpenEye server (`openeye serve`) exposes REST and WebSocket endpoints on port 8000 by default. It runs entirely on your machine; inference is free.

## Connect the openeye.sh dashboard

The web dashboard at [openeye.sh/dashboard](https://openeye.sh/dashboard) can drive a server running on your own computer:

1. Start a server: `openeye serve yolov8` (listens on `http://localhost:8000`).
2. Sign in at openeye.sh, open the dashboard **Overview**, and click **Server**.
3. In the **OpenEye Server URL** dialog enter `http://localhost:8000` (or the HTTPS URL of a server you host) and save. If the server was started with `--api-key`, enter the same key in the dialog's API key field; it is stored only in that browser and sent with every request (as `?token=` on WebSockets and event streams).

The browser talks to your server directly; images never pass through openeye.sh. Pages such as Inference, Live, Scene Graph, Metrics, Benchmark, Config, Governance, MLOps, and the live Agent loop need this connection. Overview, History, API Keys, Credits, and fleet records work without it.

This works because the server's CORS defaults allow `https://openeye.sh` and `https://www.openeye.sh` (plus `http://localhost:5173`, `:3000`, and `:8080` for local frontend development), and it answers Chrome's Private Network Access preflight with `Access-Control-Allow-Private-Network: true`. Override the allowed origins with `CORS_ORIGINS` (comma-separated); if you do, keep `https://openeye.sh` in the list to keep using the hosted dashboard. If your browser still blocks the connection, serve the API over HTTPS.

## REST Endpoints

### `GET /health`

Health check endpoint.

**Response:**
```json
{
  "status": "ok",
  "model": "yolov8",
  "model_display_name": "YOLOv8",
  "task": "detection",
  "model_loaded": true,
  "uptime_seconds": 123.4,
  "queue": {"active": 0, "queued": 0}
}
```

### `POST /predict`

Run inference on an uploaded image. Rate-limited.

**Request:** Multipart form with `file` field (JPEG/PNG, max 20MB).

**Query Parameters:**

- `prompt` (optional) — Text prompt for open-vocabulary models

**Response:**
```json
{
  "model": "yolov8",
  "task": "detection",
  "timestamp": "2026-01-15T10:30:00Z",
  "image": {"width": 640, "height": 480, "source": "upload.jpg"},
  "objects": [
    {"label": "person", "confidence": 0.95, "bbox": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}}
  ],
  "depth_map": null,
  "segmentation_masks": null,
  "vla_action": null,
  "inference_ms": 12.3
}
```

**Error Responses:**

- `400` — Cannot decode image
- `413` — File too large
- `429` — Rate limit exceeded (30 requests/minute per IP)
- `500` — Inference failed
- `503` — Server busy (queue full)

### `POST /perception`

Run the full perception pipeline on one uploaded image (multipart `file`, max 20 MB). Returns the same scene graph, safety alerts, and spatial relationships as `/ws/perception`.

### `POST /vlm/analyze`

Send an uploaded image (multipart `file`) to the configured VLM and get structured JSON back. Optional `prompt` query parameter. Returns `503` when no VLM provider is configured.

### `GET /config`

Get current runtime configuration (VLM model, cortex LLM, governance settings).

### `PUT /config`

Update runtime configuration. Body: JSON object with keys to update.

### `GET /nebius/stats`

Get VLM (Nebius Token Factory) usage statistics.

**Response:**
```json
{
  "total_calls": 42,
  "total_tokens_estimated": 12500,
  "total_latency_ms": 8400.0,
  "avg_latency_ms": 200.0,
  "errors": 1,
  "last_call_at": 1710500000.0,
  "model": "Qwen/Qwen2.5-VL-72B-Instruct",
  "provider": "Nebius Token Factory",
  "configured": true,
  "uptime_seconds": 3600.0
}
```

### `GET /metrics`

Prometheus metrics in text exposition format (also at `/metrics/prometheus` and `?format=prometheus`). `?format=json` returns a JSON summary. Series cover requests (labelled by route template), inference latency per model, models loaded, loads, evictions and reloads, queue depth, batch sizes, jobs, webhook deliveries, stream frames and reconnects, and auth failures.

### `GET /queue/status`

Inference queue status (pending items, capacity).

### `GET /`

Browser dashboard (HTML). Provides a built-in web UI for testing inference.

### `GET /docs`

Interactive OpenAPI docs (Swagger UI) with every route's parameters and response schemas; the spec is at `/openapi.json`. Use the Authorize button when the server has an API key.

## Authentication

Start the server with `--api-key <key>` (or set `OPENEYE_SERVER_API_KEY`) to require `Authorization: Bearer <key>` or `X-API-Key: <key>` on every route except `/health`, CORS preflights and the static pages `/`, `/docs`, `/redoc` and `/openapi.json`. WebSockets also accept `?token=<key>`. Without a key the server is open, and it binds `127.0.0.1` by default; it prints a warning if you bind `0.0.0.0` without a key.

## Models

`openeye serve yolov8,sam2,depth-anything` serves several models. The first is the default; the others load on their first request. `--max-loaded` evicts the least recently used idle model, but never the default one. Every inference route takes a `model` parameter (`/predict?model=sam2`, a `model` field on `/v1/*`, `ws://.../ws?model=sam2`).

| Method | Endpoint | Description |
|---|---|---|
| GET | /models | Served and loaded models, default model, in-flight counts, load errors |
| POST | /models/{name}/load | Load now instead of on first request |
| POST | /models/{name}/reload | Load a fresh instance, swap it in atomically, release the old one after its in-flight requests finish |
| DELETE | /models/{name} | Unload (409 for the default model) |

## Async jobs

| Method | Endpoint | Description |
|---|---|---|
| POST | /jobs | Multipart `file` (repeatable, images or videos) and/or `url`, or JSON `url`/`urls`/`image_base64`/`images_base64`; optional `model`, `webhook_url`, `frame_stride`, `max_frames`, `prompt`. Returns 202 `{id, status, model, status_url}`; 429 when 64 jobs are pending |
| GET | /jobs | Recent jobs, without results |
| GET | /jobs/{id} | Status (`queued`, `running`, `succeeded`, `failed`, `cancelled`), progress and per-input results (video inputs list per-frame results) |
| DELETE | /jobs/{id} | Cancel |

When a job finishes, `webhook_url` is POSTed `{"event": "job.succeeded", "job": {...}}`, retried 3 times. With `--webhook-secret`, the headers include `X-OpenEye-Timestamp` and `X-OpenEye-Signature: sha256=<HMAC-SHA256(secret, "<timestamp>.<raw body>")>`. URLs and webhooks to private addresses are refused unless you pass `--webhook-allow-private` (webhooks only). Videos need OpenCV (`openeye-sh[camera]`).

## Streams

| Method | Endpoint | Description |
|---|---|---|
| POST | /streams | `{source, model?, max_fps?, id?}`: an RTSP/RTMP URL, HTTP(S) MJPEG or HLS URL, video file or camera index (`"0"`) |
| GET | /streams, /streams/{id} | Status, frames read, processed and dropped, reconnects, last error |
| DELETE | /streams/{id} | Stop |

`--source` starts streams at startup. Sources reconnect with exponential backoff, and inference runs on the newest frame at up to `max_fps` (default 5). Results (`{"type": "stream_result", "stream_id", "frame", ...PredictionResult}`) go to `ws://host:port/ws/streams` and to `/ws` clients that subscribe. Ingest uses OpenCV's default backend for each OS (no backend is forced), with `openeye-sh[camera]`.

## Config reload

`PUT /config` replaces the runtime config as before, and an optional `server` object (`models`, `max_loaded`, `max_batch`, `batch_window_ms`) changes serving settings live. With `--config <file>`, `POST /config/reload` re-reads the file on every OS; on macOS and Linux, `kill -HUP <pid>` does the same. Windows has no SIGHUP.

## gRPC

`--grpc-port 50051` (needs `pip install 'openeye-sh[grpc]'`) serves `openeye.v1.Inference` with `Predict`, `Health` and bidirectional `StreamPredict`, on the same host and with the same API key (metadata `authorization: Bearer <key>`). The proto is `cli/openeye_ai/server/proto/openeye.proto`.

## `/v1` Endpoints (hosted-API compatible)

The server also mounts the same routes as the hosted API at `https://openeye.sh/v1`, so code written against one works against the other:

| Method | Endpoint | Notes |
|--------|----------|-------|
| POST | /v1/detect | Image as multipart `file`, JSON `image_url`/`image_base64`, or a raw `image/jpeg`/`image/png` body; `confidence` form/JSON field, or query parameter as a fallback (default `0.25`) |
| POST | /v1/depth | Same image input; use with `openeye serve depth-anything` |
| POST | /v1/describe | Same image input; `prompt` form/JSON field, or query parameter as a fallback |
| GET | /v1/models | The default served model and its nominal credit cost |
| GET | /v1/usage | Usage recorded by this server process |

Auth is `Authorization: Bearer <key>` (or `X-API-Key: <key>` when no Bearer token is sent). Any key starting with `oe_` is accepted unless the server has a key (`--api-key` or `OPENEYE_SERVER_API_KEY`), in which case only that exact key is. Pass `model` as a form/JSON field to pick a served model. Credits are tallied in memory for the life of the process (detect 1, depth 2, describe 3); nothing is charged. Max upload is 20 MB.

```bash
openeye serve yolov8
curl -X POST http://localhost:8000/v1/detect \
  -H "Authorization: Bearer oe_local" \
  -F "file=@photo.jpg" -F "confidence=0.3"
```

## WebSocket Endpoints

### `ws://host:port/ws`

Basic real-time inference over WebSocket.

**Send:** Base64-encoded image as text frame.

**Receive:** JSON prediction result (same schema as `/predict`).

**Error:** `{"error": "description"}` if inference fails.

### `ws://host:port/ws/perception`

Full perception pipeline with scene graph generation, object tracking, safety evaluation, and change detection.

**Send:** Base64-encoded image as text frame.

**Receive:** JSON with detections, scene graph, spatial relationships, safety zones, and alerts.

### `ws://host:port/ws/vlm`

VLM (Vision Language Model) reasoning on camera frames. Sends frames to a configured VLM provider (Nebius or OpenRouter) and returns natural language scene descriptions.

**Send:** Base64-encoded image as text frame.

**Receive:** JSON with VLM description, latency, and token usage.

Requires `NEBIUS_API_KEY`, or `OPENROUTER_API_KEY` together with an OpenRouter-style model ID (lowercase provider, e.g. `--vlm-model qwen/qwen3.5-9b`). Without `--vlm-model`, the model is `$NEBIUS_MODEL` (default `Qwen/Qwen2.5-VL-72B-Instruct`, served through Nebius).

### `ws://host:port/ws/agentic`

Continuous agentic loop combining detection, scene understanding, VLM reasoning, and action planning.

**Send:** JSON with `frame` (base64 image) and optional `goal` or `set_goal` fields.

**Receive:** JSON with detections, scene graph, scene description, VLM reasoning, action plan, safety zones/alerts, memory changes, and timeline events.

This endpoint maintains persistent object memory and a timeline of events across frames, enabling goal-directed autonomous behavior.

## Agent Endpoints

REST endpoints for controlling the agentic perception loop, prefixed with `/agent`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | /agent/start | Record the goal and mark the agent running (body: `{"goal": "..."}`; no loop is started server-side, so status/memory stay empty; use `openeye agent run` or `/ws/agentic` for a live loop) |
| POST | /agent/stop | Stop the agentic loop |
| GET | /agent/status | Get agent status (running, tick count, plan, goal) |
| GET | /agent/stream | SSE stream of AgentTickEvent objects |
| GET | /agent/memory | Get recent observations (query param: `limit`) |
| POST | /agent/recall | Query observation memory (RecallQuery body) |
| GET | /agent/demo/stream | Scripted demo data SSE stream for frontend dev |

## Governance Endpoints

Optional endpoints for safety policy management, prefixed with `/governance`. Returns 503 if the governance engine is not initialized.

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /governance/status | Engine status |
| GET | /governance/policies | List active policies |
| GET | /governance/policies/available | List available policy types |
| POST | /governance/policies/{name}/enable | Enable a policy |
| POST | /governance/policies/{name}/disable | Disable a policy |
| GET | /governance/presets | List governance presets |
| POST | /governance/presets/{name}/load | Load a preset |
| GET | /governance/config | Get config (YAML) |
| PUT | /governance/config | Update config (body: `{"yaml": "..."}`) |
| GET | /governance/audit | Audit log (params: `limit`, `offset`) |
| GET | /governance/violations | Policy violations (param: `limit`) |

## MLOps Endpoints

Model lifecycle management endpoints under `/mlops`. Covers model registry, stage promotion, A/B testing, retraining pipelines, batch inference, benchmarks, validation, lineage, export, shadow deployments, and feedback annotations. See the MLOps API section in the frontend docs for the full endpoint reference.
