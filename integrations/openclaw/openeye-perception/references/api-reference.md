# OpenEye API Reference

Base URL: `https://openeye.sh` (configurable via `OPENEYE_API_URL`). All inference endpoints are under `/v1`.

The same `/v1` contract is also served by a local `openeye serve <model>` (`http://localhost:8000`) and by a self-hosted fleet control plane (`http://localhost:8001`); differences are noted below.

## Authentication

Inference and usage endpoints accept an API key via either header:

- `Authorization: Bearer oe_xxx`
- `X-API-Key: oe_xxx` (hosted: only when no `Authorization` header is sent)

Create keys at https://openeye.sh/dashboard/settings/api-keys. A key is shown once; only its SHA-256 hash is stored.

## Rate Limiting (hosted)

Default 60 requests per 60-second window per API key (set per key). Headers:

| Header | Description |
|---|---|
| `X-RateLimit-Limit` | Max requests per window |
| `X-RateLimit-Remaining` | Requests remaining |
| `Retry-After` | Seconds to wait (on 429) |

## Inference Endpoints

Every image endpoint takes the image as a multipart field `file`, a JSON body with `image_url` (public http(s), up to 20 MB), `image_base64` or `upload_id`, or a raw `image/jpeg` / `image/png` body. JPEG or PNG, under 4 MB when sent in the request, at most 25 megapixels.

Hosted models run only where a provider is configured (ONNX weights in the function, a GPU host, or OpenRouter for the VLM). `GET /v1/models` shows `available` for each model; an endpoint whose model isn't available answers **503 without charging**.

### POST /v1/detect

Object detection, YOLOv8n (80 COCO classes) by default.

| Field | Type | Default | Description |
|---|---|---|---|
| `file` / `image_url` / `image_base64` / `upload_id` | | (required) | The image |
| `confidence` | float | 0.25 | Minimum confidence (0.0-1.0). Form/JSON field or query parameter |
| `model` | string | `yolov8n` | Any detection model in `/v1/models`: `yolov8n`, `yolov8s`, `yolov8m`, `yolo11n`, `yolo11s`, `yolo11m` (`yolov8` is an alias of `yolov8n`) |
| `prompt` | string | — | Comma-separated things to find (e.g. `red car, dog`): open-vocabulary detection with OWLv2 |

**Cost**: 1 credit; 3 with `prompt`.

### POST /v1/describe

Scene description with a vision-language model (Qwen2.5-VL via OpenRouter).

| Field | Type | Default | Description |
|---|---|---|---|
| image | | (required) | As above |
| `prompt` | string | "Describe what you see in this image." | Max 2000 characters |

**Cost**: 3 credits. **Hosted status**: live; `GET /v1/models` shows `available: true` for `qwen2.5-vl`.

### POST /v1/depth

Depth Anything V2 Small. Returns `depth_map` (base64 8-bit grayscale PNG, brighter = closer, relative not metric), its size, and statistics. **Cost**: 2 credits, when `depth-anything-v2` is available (else 503). Self-hosted alternative: `openeye serve depth-anything`, then `http://localhost:8000/v1/depth`.

### POST /v1/segment

SAM 2.1. Optional `boxes` `[{x, y, w, h}]` and/or `points` `[{x, y, label}]` (normalized 0-1; label 1 = object, 0 = background; up to 16 each); with neither, segments everything. Returns base64 PNG masks with bboxes and scores. **Cost**: 4 credits.

### POST /v1/ocr

RapidOCR (PP-OCRv4): full text plus lines with boxes and confidences. **Cost**: 2 credits.

### POST /v1/embed

CLIP ViT-B/32: 512-d embeddings for the image and/or `texts` (up to 32) in one space. **Cost**: 1 credit per input.

### POST /v1/batch

JSON `{ "task": "detect", "items": [{ "image_url": "..." }, ...] }`: one task over up to 32 images, per-item results, 20% fewer credits (rounded up); failed items are refunded.

### POST /v1/uploads

JSON `{ "content_type": "image/jpeg", "size": 9000000 }` → presigned `upload_url` and `upload_id` for images over 4 MB (up to 20 MB, valid for a day). PUT the bytes, then pass `upload_id` to any image endpoint. Free. 503 while uploads aren't enabled.

### Idempotency-Key

Send `Idempotency-Key: <unique id>` on a POST to make retries safe: a repeat within 24 hours replays the first response and isn't charged again (409 while the first is still running, 422 if reused for a different request, 501 if idempotency isn't enabled on the server).

### GET /v1/models

Public, no key. Array of `{ id, name, task, endpoint, credits_per_call, description, default, available, provider }`.

### GET /v1/usage

Balance and usage statistics for the key's owner (by endpoint, by API key, per day).

| Param | Type | Default | Description |
|---|---|---|---|
| `days` | int | 30 | Usage window (1-365) |

### Streaming

There is no WebSocket streaming on the hosted API. A self-hosted fleet control plane offers `WS /v1/stream` (first message `{"api_key": "oe_xxx"}`, then base64 frames; 1 credit per frame), and `openeye serve` offers `ws://localhost:8000/ws`.

## Credits

Credits are bought at https://openeye.sh/dashboard/settings/credits. They are deducted before inference and refunded if inference fails. Users who have never bought credits get 402.

## Error Responses

Hosted errors are JSON `{ "error": "<message>" }` (self-hosted FastAPI servers use `{ "detail": "<message>" }`).

| Status | Meaning |
|---|---|
| 400 | Bad request (missing image, bad `confidence`, unknown `model`, undecodable image, prompt too long) |
| 401 | Invalid or missing API key |
| 402 | Not enough credits |
| 404 | Unknown endpoint |
| 413 | Image too large (hosted: 4 MB / 25 MP; fleet control plane: 20 MB) |
| 409 / 422 | `Idempotency-Key` still in progress / reused for a different request |
| 415 | Unsupported content type, or not JPEG/PNG |
| 429 | Rate limit exceeded |
| 501 | `Idempotency-Key` sent while idempotency isn't enabled |
| 502 | Upstream vision model failed |
| 503 | That task's model isn't configured on the server (see `GET /v1/models`), or uploads aren't enabled |

## Fleet Management Endpoints (self-hosted)

The fleet control plane (`backend/src/fleet`) runs wherever the user deploys it, usually `http://localhost:8001`. It is not available at openeye.sh. Auth: `Authorization: Bearer <OpenEye session token>` (or an `oe_` key); devices use `X-Device-API-Key: oek_xxx`.

### Devices

| Method | Endpoint | Description |
|---|---|---|
| POST | /devices | Register a new device |
| GET | /devices | List devices (filter by `status`, `device_type`, `tag_key`, `tag_value`) |
| GET | /devices/{id} | Get device details |
| PATCH | /devices/{id} | Update device |
| PUT | /devices/{id}/tags | Set device tags |
| PUT | /devices/{id}/config | Set config overrides |
| GET | /devices/{id}/resources | Resource usage history |
| POST | /devices/{id}/restart | Restart device |
| DELETE | /devices/{id} | Decommission device |
| POST | /devices/batch | Batch operation on tagged devices |

### Heartbeats and Commands

| Method | Endpoint | Description |
|---|---|---|
| POST | /heartbeats | Device heartbeat (returns pending commands; device key) |
| GET | /commands | List commands (filter by `device_id`, `status`) |
| POST | /commands/{id}/complete | Complete command |
| POST | /commands/{id}/device-complete | Device completes command (device key) |

### Deployments

| Method | Endpoint | Description |
|---|---|---|
| POST | /deployments | Create deployment |
| GET | /deployments | List deployments (filter by `status`) |
| GET | /deployments/{id} | Get deployment |
| GET | /deployments/{id}/devices | Device statuses for a deployment |
| POST | /deployments/{id}/advance | Advance stage |
| POST | /deployments/{id}/pause | Pause |
| POST | /deployments/{id}/rollback | Roll back |

### Device Groups

| Method | Endpoint | Description |
|---|---|---|
| POST | /groups | Create group |
| GET | /groups | List groups |
| GET | /groups/{id} | Get group |
| DELETE | /groups/{id} | Delete group |
| POST | /groups/{id}/members | Add device |
| DELETE | /groups/{id}/members/{device_id} | Remove device |
| GET | /groups/{id}/members | List members |
| PUT | /groups/{id}/scaling | Set auto-scaling policy |

### Maintenance, Alerts, OTA

| Method | Endpoint | Description |
|---|---|---|
| POST | /maintenance | Create maintenance window |
| GET | /maintenance | List windows (`active_only`) |
| GET / PATCH / DELETE | /maintenance/{id} | Get / update / delete window |
| GET | /alerts | List alerts (`severity`, `resolved`) |
| POST | /alerts/{id}/resolve | Resolve alert |
| POST | /ota/update | Push OTA update |
| GET | /health | Control-plane health |
