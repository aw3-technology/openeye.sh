# openeye-client

Official Python client for the [OpenEye](https://openeye.sh) hosted vision API (`https://openeye.sh/v1`):
object detection (RF-DETR, Apache 2.0, and open-vocabulary), depth, scene description, segmentation (SAM 2),
OCR, CLIP embeddings, batches, uploads up to 20 MB, and usage reporting. Sync and async, typed
results, one dependency (`httpx`).

## Install

The package isn't on PyPI yet. Install it from a checkout of the repo:

```bash
pip install ./sdk/python
# later: pip install openeye-client
```

Python 3.9+.

## Authenticate

Create a key at <https://openeye.sh/dashboard/settings/api-keys> and buy credits in
**Dashboard → Settings → Credits**.

```python
from openeye_client import OpenEye

client = OpenEye()                       # reads OPENEYE_API_KEY
client = OpenEye(api_key="oe_...")       # or pass it
client = OpenEye(base_url="http://localhost:8000")  # a self-hosted `openeye serve` / control plane
```

## Images

Every image method takes exactly one of:

- `image`: a path, `bytes`, or a binary file object. Images of 4 MB or more are uploaded first
  through `POST /v1/uploads` (up to 20 MB) automatically.
- `image_url=`: a public http(s) URL (the server fetches it; up to 20 MB).
- `upload_id=`: from `client.upload(...)`, reusable for a day.

## Endpoints

```python
# Object detection (1 credit). model: rfdetr-nano (default), rfdetr-small, rfdetr-medium, rfdetr-base
res = client.detect("street.jpg", confidence=0.3, model="rfdetr-small")
for obj in res.objects:
    print(obj.label, obj.confidence, obj.bbox)        # bbox normalized 0-1, top-left origin

# Open-vocabulary (grounded) detection (3 credits)
res = client.detect(image_url="https://example.com/a.jpg", prompt="red car, traffic cone")
print(res.classes)

# Depth (2 credits): 8-bit PNG, brighter = closer, plus raw stats
depth = client.depth("room.jpg")
print(depth.stats.median, depth.depth_map_width, depth.depth_map_height)
depth.save_depth_png("room-depth.png")

# Scene description / visual Q&A (3 credits)
print(client.describe("room.jpg", prompt="Is the door open?").description)

# Segmentation with SAM 2 (4 credits). Boxes and points are normalized 0-1.
seg = client.segment("street.jpg", boxes=[res.objects[0].bbox])
seg = client.segment("street.jpg", points=[{"x": 0.5, "y": 0.5, "label": 1}])
seg = client.segment("street.jpg")                    # segment everything
open("mask0.png", "wb").write(seg.masks[0].png_bytes())

# OCR (2 credits)
ocr = client.ocr("receipt.jpg")
print(ocr.text)
for line in ocr.lines:
    print(line.text, line.confidence, line.bbox)

# CLIP embeddings (1 credit per input), image and text in one 512-d space
emb = client.embed("cat.jpg", texts=["a cat", "a dog"])
image_vec, text_vecs = emb.image_embedding, emb.text_embeddings
client.embed(texts=["just text"])

# Batch: up to 32 images, 20% cheaper, per-item results (failures don't fail the call)
batch = client.batch("detect", ["https://example.com/1.jpg", "local.png", {"upload_id": up, "confidence": 0.6}],
                     confidence=0.3)
for item in batch.results:
    print(item.index, item.ok, item.result.objects if item.ok else item.error)

# Uploads (free): returns an upload_id for any image endpoint or batch item
up = client.upload("huge-photo.jpg")
client.detect(upload_id=up)

# Free / account
client.models()             # catalog with credit costs and availability
usage = client.usage(days=7)
print(usage.balance, usage.endpoints["/v1/detect"].credits)
for key in usage.by_api_key:
    print(key.name, key.key_prefix, key.requests, key.credits)
```

Every result also has `.raw`, the response dict, so fields added to the API later stay reachable.

## Errors

All API errors raise `OpenEyeError` (with `.status`, `.message`, `.body`) or a subclass:

| Status | Exception |
|--------|-----------|
| 400, 413, 415, 422 | `BadRequestError` |
| 401 | `AuthenticationError` |
| 402 | `InsufficientCreditsError` |
| 409 | `ConflictError` (same Idempotency-Key still running) |
| 429 | `RateLimitError` (`.retry_after` seconds) |
| 501, 503 | `NotAvailableError` (endpoint/model not enabled on this server) |
| 5xx | `ServerError` |
| no answer | `openeye_client.ConnectionError` (status 0) |

```python
from openeye_client import InsufficientCreditsError

try:
    client.detect("cat.jpg")
except InsufficientCreditsError:
    print("Top up at https://openeye.sh/dashboard/settings/credits")
```

## Idempotency and retries

Pass `idempotency_key=` on any paid call. Within 24 hours the server replays the stored response for
the same key instead of charging again, so the call is safe to retry:

```python
import uuid
res = client.detect("cat.jpg", idempotency_key=str(uuid.uuid4()))
```

The client retries 429, 502, 503, 504 and connection errors (up to `max_retries=2`, exponential
backoff, honoring `Retry-After`) only for GET requests and POSTs that carry an idempotency key, so
a retry can never double-charge you.

## Async

```python
import asyncio
from openeye_client import AsyncOpenEye

async def main():
    async with AsyncOpenEye() as client:
        res = await client.detect("cat.jpg")
        print(res.objects)

asyncio.run(main())
```

`AsyncOpenEye` has the same methods as `OpenEye`. Both accept `http_client=` (an `httpx.Client` /
`httpx.AsyncClient`) for proxies, custom transports or tests, plus `timeout=` (seconds) and
`max_retries=`.

## Development

```bash
cd sdk/python
uv run --no-project --with pytest --with pytest-asyncio --with httpx python -m pytest -q
```

Tests use `httpx.MockTransport`; they make no network calls.
