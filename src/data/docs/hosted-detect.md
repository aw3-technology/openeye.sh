---
title: POST /v1/detect
---

Object detection with RF-DETR (80 COCO classes), run on CPU with ONNX Runtime. RF-DETR Nano is the default. Costs 1 credit per call, or 3 for open-vocabulary detection with a `prompt`.

### Request

The image (JPEG or PNG) can come in any of these ways:

- `multipart/form-data` with the image in a field named `file` (under 4 MB)
- a JSON body (`Content-Type: application/json`) with one of:
  - `image_url`: a public http(s) URL. Private, loopback and link-local addresses are refused (every redirect is checked), the server must answer within 10 seconds with an `image/*` content type (else 415), and the image can be up to 20 MB
  - `image_base64`: base64 bytes under 4 MB (a data: URL also works), the same arguments as the remote MCP server
  - `upload_id`: an image up to 20 MB you uploaded with POST /v1/uploads
- the raw bytes as the body, with `Content-Type: image/jpeg` or `image/png` (under 4 MB)

Options can be form fields, JSON fields or query parameters:

| Option | Meaning |
|--------|---------|
| `confidence` | 0–1, default `0.25` (`0.1` with a `prompt`) |
| `model` | A detection model from GET /v1/models: `rfdetr-nano` (default), `rfdetr-small`, `rfdetr-medium`, `rfdetr-base` (all Apache 2.0). An unknown id gets 400 with the valid ones; a model that isn't hosted right now gets 503 and charges nothing |
| `prompt` | Open-vocabulary classes separated by `,` or `.`, e.g. `"red car, dog"` (up to 32 classes, 2,000 characters). Switches to grounded detection with OWLv2 for 3 credits |

The RF-DETR Nano default is always live. The other sizes and grounded detection are available when GET /v1/models lists them with `"available": true`.

```bash
curl -X POST https://openeye.sh/v1/detect \
  -H "Authorization: Bearer oe_your_key_here" \
  -F "file=@photo.jpg" \
  -F "confidence=0.3"
```

```bash
curl -X POST https://openeye.sh/v1/detect \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"image_url": "https://example.com/street.jpg", "confidence": 0.3}'
```

```python
import requests

resp = requests.post(
    "https://openeye.sh/v1/detect",
    headers={"Authorization": "Bearer oe_your_key_here"},
    files={"file": open("photo.jpg", "rb")},
    data={"confidence": 0.3},
)
for obj in resp.json()["objects"]:
    print(obj["label"], obj["confidence"])
```

Grounded detection finds whatever you name, not just the COCO classes:

```bash
curl -X POST https://openeye.sh/v1/detect \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"image_url": "https://example.com/street.jpg", "prompt": "red car, bicycle helmet"}'
```

### Response

```json
{
  "model": "rfdetr-nano",
  "objects": [
    {
      "label": "person",
      "confidence": 0.9512,
      "bbox": { "x": 0.1234, "y": 0.2345, "w": 0.3456, "h": 0.4567 }
    }
  ],
  "image": { "width": 1920, "height": 1080 },
  "inference_ms": 912.4,
  "credits_used": 1
}
```

RF-DETR is licensed under Apache 2.0. Use a `confidence` of about 0.5 if you only want objects the model is sure of; the default of 0.25 keeps weaker matches too.

`bbox` values are normalized to the image size: `x`, `y` are the top-left corner and `w`, `h` the box size, all between 0 and 1. With a `prompt`, `model` is `owlv2`, each `label` is one of your classes, and the response also echoes `prompt` and the parsed `classes`.

Add an `Idempotency-Key` header to retry safely without being charged twice (see Idempotency-Key).

### Errors

| Status | Meaning |
|--------|---------|
| 400 | Missing `file`, bad `confidence`, unknown `model`, too many prompt classes, a private or unreachable `image_url`, or an image that can't be decoded (including a JPEG over 25 megapixels) |
| 401 | Missing or invalid API key |
| 402 | Not enough credits |
| 413 | Uploaded image over 4 MB, `image_url` / `upload_id` image over 20 MB, or a PNG over 25 megapixels (a JPEG over 25 megapixels gets 400) |
| 415 | Not JPEG or PNG, an `image_url` that doesn't answer with an image content type, or a body that is not multipart/form-data, JSON, or a raw image/jpeg or image/png body |
| 429 | Rate limit exceeded (see Rate Limits) |
| 503 | The requested `model` (or grounded detection) isn't hosted right now; nothing is charged |

Error bodies are JSON with an `error` message, e.g. `{"error": "Image must be under 4 MB"}`. Credits are taken only after the image is decoded, and refunded if inference fails. Failed calls are not charged and don't appear in /v1/usage totals, but they do count toward your per-key rate limit.

### From the CLI

```bash
export OPENEYE_API_KEY=oe_your_key_here
openeye api detect photo.jpg --confidence 0.3
openeye api detect photo.jpg --pretty   # full JSON response
```

### Self-hosted

`openeye serve rfdetr` (or `openeye serve yolov8`, under Ultralytics' AGPL-3.0 license) serves the same route at `http://localhost:8000/v1/detect`, free. Overview of the hosted API for agents: [object detection API](/object-detection-api). It reads `confidence` the same way: from the form field first, then the query string.
