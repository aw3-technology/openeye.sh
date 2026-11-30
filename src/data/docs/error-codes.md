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
| 400 | Missing `file` (or `image_url` / `image_base64` in JSON), an `image_url` that is private or can't be fetched, `confidence` outside 0–1, prompt over 2,000 characters, malformed multipart body, or an image that can't be decoded (including a JPEG over 25 megapixels) |
| 401 | Missing API key, key not starting with oe_, or unknown/deleted key |
| 402 | Not enough credits — including accounts that have never bought credits |
| 404 | Unknown endpoint (no key needed to get this; GET /v1 lists the real ones) |
| 405 | Wrong method for the endpoint; the `Allow` header lists the right one |
| 413 | Image over 4 MB, or a PNG over 25 megapixels |
| 415 | Not JPEG or PNG, or the body is not multipart/form-data, JSON, or a raw image/jpeg or image/png body |
| 429 | Per-key rate limit exceeded (see Rate Limits) |
| 500 | Unexpected server error |
| 501 | POST /v1/depth — depth is self-hosted only |
| 502 | POST /v1/describe — the upstream vision model failed |
| 503 | POST /v1/describe — scene description isn't configured on the server (no OPENROUTER_API_KEY) |

Credits are only taken once a request passes validation and the rate limit, and they are refunded if inference fails, so 4xx responses and failed inferences cost nothing. Failed calls are still logged and count toward the per-key rate limit, but they are left out of the GET /v1/usage totals.

### Self-Hosted Server

The self-hosted server returns errors as JSON with an `error` field on its own routes:

```json
{"error": "Cannot decode image."}
```

| Status | Description |
|--------|-------------|
| 400 | Cannot decode image |
| 413 | File too large (max 20 MB) |
| 429 | Rate limit exceeded (30 requests/minute on /predict) |
| 500 | Inference failed |
| 503 | Server busy (inference queue full), or VLM / perception pipeline not configured |

Its /v1 routes use FastAPI's format instead, `{"detail": "..."}`: 401 for a missing or invalid Bearer key, 400 for empty, oversized, or undecodable uploads.

### Fleet Control Plane

The fleet control plane uses FastAPI's `{"detail": "..."}` format: 400 for malformed IDs or values, 401 when no valid session token, API key, or device key is sent, 403 for a missing scope, 404 for resources you don't own, and 429 when rate limited.
