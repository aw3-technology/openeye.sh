---
title: Error Codes
---

### Hosted API

The hosted API at https://openeye.sh/v1 returns errors as JSON with a single `error` message:

```json
{"error": "Not enough credits (new accounts start with none). Buy credits at https://openeye.sh/dashboard/settings/credits"}
```

| Status | When |
|--------|------|
| 400 | Missing `file` (or `image_url` / `image_base64` / `upload_id` in JSON), an `image_url` that is private or can't be fetched, `confidence` outside 0–1, unknown `model`, prompt over 2,000 characters, malformed `boxes` / `points` / `texts`, a bad batch envelope, malformed multipart body, or an image that can't be decoded (including a JPEG over 25 megapixels) |
| 401 | Missing API key, key not starting with oe_, or unknown/deleted key |
| 402 | Not enough credits — including accounts that have never bought credits |
| 404 | Unknown endpoint (no key needed to get this; GET /v1 lists the real ones) |
| 405 | Wrong method for the endpoint; the `Allow` header lists the right one |
| 409 | A request with the same `Idempotency-Key` is still running; retry shortly |
| 413 | Uploaded image over 4 MB, an `image_url` / `upload_id` image over 20 MB, or a PNG over 25 megapixels |
| 415 | Not JPEG or PNG, an `image_url` that doesn't answer with an image content type, or a body that is not multipart/form-data, JSON, or a raw image/jpeg or image/png body |
| 422 | The `Idempotency-Key` was already used with a different request |
| 429 | Per-key rate limit exceeded (see Rate Limits) |
| 500 | Unexpected server error |
| 501 | `Idempotency-Key` sent while idempotency isn't enabled on the server (drop the header to call normally) |
| 502 | The upstream model (vision-language model or GPU host) failed |
| 503 | The model or feature isn't available right now: a model listed `"available": false` in GET /v1/models, scene description not configured, or POST /v1/uploads before uploads are enabled. Nothing is charged |

In POST /v1/batch, per-image failures don't use these statuses for the whole call: each item reports its own `status` and `error`.

Credits are only taken once a request passes validation and the rate limit, and they are refunded if inference fails, so 4xx responses and failed inferences cost nothing. Failed calls are still logged and count toward the per-key rate limit, but they are left out of the GET /v1/usage totals.

### Self-Hosted Server

The self-hosted server returns errors as JSON with an `error` field on its own routes:

```json
{"error": "Cannot decode image."}
```

| Status | Description |
|--------|-------------|
| 400 | Cannot decode image |
| 401 | Missing or wrong key when the server was started with --api-key (or OPENEYE_SERVER_API_KEY) |
| 404 | Unknown model in ?model= |
| 413 | File too large (max 20 MB) |
| 429 | Rate limit exceeded (30 requests/minute on /predict) |
| 500 | Inference failed |
| 503 | Server busy (inference queue full), a model failed to load, or VLM / perception pipeline not configured |

Its /v1 routes use FastAPI's format instead, `{"detail": "..."}`: 401 for a missing or invalid Bearer key, 400 for empty, oversized, or undecodable uploads.

### Fleet Control Plane

The fleet control plane uses FastAPI's `{"detail": "..."}` format: 400 for malformed IDs or values, 401 when no valid session token, API key, or device key is sent, 403 for a missing scope, 404 for resources you don't own, and 429 when rate limited.
