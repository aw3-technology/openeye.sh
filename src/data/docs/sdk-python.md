---
title: Python
description: Call OpenEye from Python with requests: object detection and scene description on the hosted API, plus a self-hosted openeye serve.
---

### Official client: openeye-client

The repo ships a typed Python client for every hosted endpoint in `sdk/python` (package `openeye-client`, sync and async, built on httpx). It isn't on PyPI yet, so install it from a clone of the repo:

```bash
pip install ./sdk/python
```

```python
from openeye_client import OpenEye, InsufficientCreditsError

client = OpenEye()  # reads OPENEYE_API_KEY

result = client.detect("photo.jpg", confidence=0.3)
for obj in result.objects:
    print(obj.label, obj.confidence)

client.detect(image_url="https://example.com/street.jpg", prompt="red car, dog")
client.depth("scene.jpg")
client.ocr("receipt.jpg")
client.embed("dog.jpg", texts=["a dog", "a cat"])
client.batch("detect", [{"image_url": "https://example.com/a.jpg"}, {"image_url": "https://example.com/b.jpg"}])
client.detect("photo.jpg", idempotency_key="photo-0001")  # safe to retry, charged once
print(client.usage(days=7).raw["by_api_key"])
```

Images over 4 MB are uploaded through POST /v1/uploads automatically. `AsyncOpenEye` has the same methods with `await`. Errors raise `OpenEyeError` subclasses (`AuthenticationError`, `InsufficientCreditsError`, `RateLimitError`, `NotAvailableError`). See `sdk/python/README.md` for the full reference.

The examples below use plain `requests` and `httpx` instead.

### Object Detection (hosted API)

```python
import os
import requests

resp = requests.post(
    "https://openeye.sh/v1/detect",
    headers={"Authorization": f"Bearer {os.environ['OPENEYE_API_KEY']}"},
    files={"file": open("photo.jpg", "rb")},
    data={"confidence": 0.3},
)
if resp.status_code == 402:
    raise SystemExit("Out of credits: buy more in Dashboard → Settings → Credits")
resp.raise_for_status()
data = resp.json()
print(f'{len(data["objects"])} objects, {data["credits_used"]} credit(s)')
```

Usage and balance:

```python
usage = requests.get(
    "https://openeye.sh/v1/usage",
    headers={"Authorization": f"Bearer {os.environ['OPENEYE_API_KEY']}"},
    params={"days": 7},
).json()
print(usage["balance"], usage["total_requests"])
```

### Object Detection (self-hosted)

```python
import requests

resp = requests.post(
    "http://localhost:8000/predict",
    files={"file": open("photo.jpg", "rb")},
)
resp.raise_for_status()
data = resp.json()

for obj in data["objects"]:
    print(f'{obj["label"]}: {obj["confidence"]:.0%}')
```

### Async Detection (httpx)

```python
import httpx
import asyncio

async def detect(image_path: str):
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "http://localhost:8000/predict",
            files={"file": open(image_path, "rb")},
        )
        resp.raise_for_status()
        return resp.json()

result = asyncio.run(detect("photo.jpg"))
print(f'Found {len(result["objects"])} objects')
```

### WebSocket Streaming

```python
import asyncio, base64, json, websockets

async def stream():
    async with websockets.connect("ws://localhost:8000/ws") as ws:
        with open("frame.jpg", "rb") as f:
            await ws.send(base64.b64encode(f.read()).decode())
        print(json.loads(await ws.recv()))

asyncio.run(stream())
```
