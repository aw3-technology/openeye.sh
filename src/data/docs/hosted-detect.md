---
title: POST /v1/detect
---

Object detection with RF-DETR Nano (80 COCO classes), run on CPU with ONNX Runtime. Costs 1 credit per call.

### Request

The image (JPEG or PNG, under 4 MB) can come in any of three ways:

- `multipart/form-data` with the image in a field named `file`
- a JSON body (`Content-Type: application/json`) with `image_url` (a public http(s) URL) or `image_base64` (a data: URL also works), the same arguments as the remote MCP server
- the raw bytes as the body, with `Content-Type: image/jpeg` or `image/png`

`confidence` (0–1, default `0.25`) can be a form field, a JSON field or a query parameter.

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

RF-DETR Nano is licensed under Apache 2.0. Use a `confidence` of about 0.5 if you only want objects the model is sure of; the default of 0.25 keeps weaker matches too.

`bbox` values are normalized to the image size: `x`, `y` are the top-left corner and `w`, `h` the box size, all between 0 and 1.

### Errors

| Status | Meaning |
|--------|---------|
| 400 | Missing `file`, bad `confidence`, or an image that can't be decoded (including a JPEG over 25 megapixels) |
| 401 | Missing or invalid API key |
| 402 | Not enough credits |
| 413 | Image over 4 MB, or a PNG over 25 megapixels (a JPEG over 25 megapixels gets 400) |
| 415 | Not JPEG or PNG, or the body is not multipart/form-data, JSON, or a raw image/jpeg or image/png body |
| 429 | Rate limit exceeded (see Rate Limits) |

Error bodies are JSON with an `error` message, e.g. `{"error": "Image must be under 4 MB"}`. Credits are taken only after the image is decoded, and refunded if inference fails. Failed calls are not charged and don't appear in /v1/usage totals, but they do count toward your per-key rate limit.

### From the CLI

```bash
export OPENEYE_API_KEY=oe_your_key_here
openeye api detect photo.jpg --confidence 0.3
openeye api detect photo.jpg --pretty   # full JSON response
```

### Self-hosted

`openeye serve yolov8` serves the same route at `http://localhost:8000/v1/detect`, free. Overview of the hosted API for agents: [object detection API](/object-detection-api). It reads `confidence` the same way: from the form field first, then the query string.
