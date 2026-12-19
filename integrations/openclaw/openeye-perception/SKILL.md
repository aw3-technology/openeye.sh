---
name: openeye-perception
description: Call the OpenEye hosted inference API (https://openeye.sh/v1) for object detection, scene description and depth, check credits and list models, or query a self-hosted OpenEye fleet. Use when the user asks about detecting objects in images, describing scenes, checking API credits, listing vision models, or querying a device fleet. Triggers on phrases like "detect objects", "what's in this image", "describe scene", "check credits", "list models", "fleet devices", "device alerts", "perception API", "vision API".
version: 0.2.0
env:
  OPENEYE_API_KEY:
    required: true
    description: API key starting with oe_, created at https://openeye.sh/dashboard/settings/api-keys
  OPENEYE_API_URL:
    required: false
    description: Base URL for the API (default https://openeye.sh; use http://localhost:8000 for a local `openeye serve`)
  OPENEYE_FLEET_URL:
    required: false
    description: Self-hosted fleet control plane URL (default http://localhost:8001)
  OPENEYE_TOKEN:
    required: false
    description: OpenEye (Better Auth) session token for the fleet control plane (same variable as the openeye CLI; OPENEYE_FLEET_TOKEN is also accepted)
bins:
  - python3
---

# OpenEye Hosted Perception API

Call OpenEye's hosted inference API at `https://openeye.sh/v1` — no local GPU, model downloads, or ML libraries. Needs an API key, credits, and Python 3 with `requests`. The examples use `python3`; on Windows run them with `python` (or `py`) instead. `scripts/usage.py models` works without a key.

The user gets a key at https://openeye.sh/dashboard/settings/api-keys and buys credits at https://openeye.sh/dashboard/settings/credits.

## Quick Start

```bash
export OPENEYE_API_KEY="oe_..."
python3 scripts/usage.py models      # what's available right now
python3 scripts/detect.py photo.jpg
```

If the OpenEye CLI is installed, the same calls are `openeye api models`, `openeye api detect photo.jpg`, and `openeye api usage`. With plain curl:

```bash
curl -s https://openeye.sh/v1/detect -H "Authorization: Bearer $OPENEYE_API_KEY" -F file=@photo.jpg
```

## Commands

### Detect Objects (1 credit)

```bash
python3 scripts/detect.py <image> [--confidence 0.3]
```

YOLOv8 (80 COCO classes). Returns JSON with `objects` (each has `label`, `confidence`, normalized `bbox {x,y,w,h}`), `image` dimensions, `inference_ms`, `credits_used`.

### Describe Scene (3 credits)

```bash
python3 scripts/describe.py <image> [--prompt "How many people are visible?"]
```

Vision-language model (Qwen2.5-VL via OpenRouter). Returns JSON with `model`, `description`, `image` dimensions, `inference_ms`, `credits_used`. Also works against a local `openeye serve` (set `OPENEYE_API_URL=http://localhost:8000`) when that server has a VLM key configured.

### Estimate Depth (2 credits, when available)

```bash
python3 scripts/depth.py <image> [--save-depth-map out.png]
```

Depth Anything V2: `depth_map` (base64 grayscale PNG, brighter = closer, relative) plus statistics. The hosted depth model runs only where it is configured: if `usage.py models` shows `depth-anything-v2` with `"available": false`, the call answers **503** and charges nothing. Then run `openeye serve depth-anything` locally and set `OPENEYE_API_URL=http://localhost:8000`.

### Other hosted endpoints (curl only)

The API also has `POST /v1/segment` (SAM 2, 4 credits), `/v1/ocr` (2), `/v1/embed` (CLIP, 1 per input), `/v1/batch` (up to 32 images of one task, 20% off) and `/v1/uploads` (images over 4 MB), and `/v1/detect` takes `model` (e.g. `yolo11n`) or `prompt` (open-vocabulary, 3 credits). These scripts don't wrap them; see `references/api-reference.md`.

### Check Usage & Models

```bash
python3 scripts/usage.py balance [--days 30]   # balance + usage stats
python3 scripts/usage.py models                 # models, credit costs, availability
```

### Query Fleet (self-hosted control plane)

The fleet control plane is not hosted at openeye.sh. Use this only if the user runs one; set `OPENEYE_FLEET_URL` (default `http://localhost:8001`) and `OPENEYE_TOKEN` (the same variable `openeye fleet` uses; `OPENEYE_FLEET_TOKEN` also works).

```bash
python3 scripts/fleet_query.py list [--status online] [--type camera]
python3 scripts/fleet_query.py get <device-id>
python3 scripts/fleet_query.py alerts [--severity critical] [--unresolved]
```

## Limits and costs

| Endpoint | Credits | Hosted status |
|---|---|---|
| `POST /v1/detect` | 1 (3 with `prompt`) | live (YOLOv8n; `prompt` needs OWLv2 available) |
| `POST /v1/describe` | 3 | live |
| `POST /v1/depth` | 2 | when listed available |
| `POST /v1/segment`, `/v1/ocr`, `/v1/embed` | 4, 2, 1 per input | when listed available |
| `GET /v1/models`, `GET /v1/usage` | 0 | live |

"When listed available" means `GET /v1/models` shows the model with `"available": true`; otherwise the endpoint returns 503 without charging.

- Images: JPEG or PNG, under 4 MB.
- Rate limit: 60 requests/minute per key by default.
- No WebSocket streaming on the hosted API.

## Error Handling

Scripts print JSON to stdout on success and `{"error": "..."}` to stderr on failure. Exit codes:

| Exit Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Client error (bad args, missing env, file not found, 413 too large, 415 not JPEG/PNG) |
| 2 | Auth error (401 — invalid API key) |
| 3 | Payment error (402 — not enough credits) |
| 4 | Rate limit (429 — wait and retry) |
| 5 | Server error (5xx, including 503 when the hosted model isn't configured and 502 if the describe model call fails) |

## Guardrails

- **Check credits first** — run `usage.py balance` before batch inference; warn if low.
- **Handle 402/429** — tell the user and stop; for 402 point them to the credits page.
- **Never log keys** — do not echo `OPENEYE_API_KEY` or `OPENEYE_TOKEN` / `OPENEYE_FLEET_TOKEN`.
- **Prompt length** — max 2000 characters for describe prompts.

## References

- `references/api-reference.md` — endpoint documentation
- `references/response-schemas.md` — example JSON responses
