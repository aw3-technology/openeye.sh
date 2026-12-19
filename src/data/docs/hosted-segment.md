---
title: POST /v1/segment
---

Promptable segmentation with SAM 2 (SAM 2.1 hiera tiny). Costs 4 credits per call.

> [!note] Segmentation runs on OpenEye's GPU host. It is available when GET /v1/models lists `sam2` with `"available": true`; until then the endpoint answers 503 and charges nothing.

### Request

Same image input as POST /v1/detect: multipart `file`, JSON `image_url` / `image_base64` / `upload_id`, or a raw JPEG/PNG body. Every prompt is optional and uses normalized 0–1 coordinates, the same space as detection boxes, so you can pass /v1/detect output straight in.

| Field | Meaning |
|-------|---------|
| `boxes` | `[{"x", "y", "w", "h"}, ...]`, up to 16. One mask per box |
| `points` | `[{"x", "y", "label"}, ...]`, up to 16. `label` 1 = foreground, 0 = background. With boxes, points apply to every box; alone, they give one mask |
| `model` | `sam2` (the default) |

With neither boxes nor points, SAM 2 segments everything it finds (up to 64 masks). In a multipart form, send `boxes` and `points` as JSON strings.

```bash
curl -X POST https://openeye.sh/v1/segment \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"image_url": "https://example.com/dog.jpg",
       "boxes": [{"x": 0.12, "y": 0.30, "w": 0.40, "h": 0.55}]}'
```

### Response

```json
{
  "model": "sam2",
  "masks": [
    {
      "bbox": { "x": 0.13, "y": 0.31, "w": 0.38, "h": 0.52 },
      "area": 0.1432,
      "score": 0.97,
      "mask": "iVBORw0KGgoAAAANSUhEUgAA..."
    }
  ],
  "image": { "width": 1280, "height": 720 },
  "inference_ms": 85.4,
  "credits_used": 4
}
```

`mask` is a base64 PNG with the input image's aspect ratio (the longest side capped at 1,024 px; full size for smaller images): 255 inside the object, 0 outside. Scale it to the image size from `image` to overlay it. `area` is the mask's share of the image (0–1) and `bbox` its tight normalized box.

### Errors

400 for malformed `boxes` / `points` or more than 16 of either, 503 while segmentation isn't hosted, plus the usual 401 / 402 / 413 / 415 / 429 (see Error Codes).
