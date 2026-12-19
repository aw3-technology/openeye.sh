---
title: POST /v1/batch
---

Run one task on up to 32 images in a single call, at 20% off. One failed image doesn't fail the batch: each item gets its own result or error.

### Request

JSON only:

| Field | Meaning |
|-------|---------|
| `task` | `detect`, `depth`, `describe`, `segment`, `ocr` or `embed` |
| `items` | 1–32 objects, each with `image_url`, `image_base64` or `upload_id`, plus any per-item option overrides |
| other fields | Shared options for every item, e.g. `confidence`, `model`, `prompt`, `boxes`, `points` |

The whole body is still capped at 4.5 MB, so prefer `image_url` or `upload_id` (see POST /v1/uploads) over base64.

```bash
curl -X POST https://openeye.sh/v1/batch \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"task": "detect", "confidence": 0.3,
       "items": [{"image_url": "https://example.com/a.jpg"},
                 {"image_url": "https://example.com/b.jpg", "confidence": 0.5}]}'
```

### Response

Always 200 once the batch itself is valid:

```json
{
  "task": "detect",
  "results": [
    { "index": 0, "ok": true, "status": 200,
      "result": { "model": "rfdetr-nano", "objects": [], "image": { "width": 640, "height": 480 }, "inference_ms": 15.2 } },
    { "index": 1, "ok": false, "status": 400, "error": "Fetching image_url returned HTTP 404" }
  ],
  "succeeded": 1,
  "failed": 1,
  "credits_used": 1,
  "credits_full_price": 2
}
```

Each `result` has the same shape as the single endpoint's response, without `credits_used`.

### Pricing

You pay the task's per-image cost for each successful item, minus 20%, rounded up: 10 successful detections cost 8 credits instead of 10. The discounted price for every item is reserved up front (402 if your balance can't cover it), and the share for failed items is refunded.

### Errors

The whole call fails only for a bad envelope (400: no items, more than 32, unknown `task`), 401, 402 or 429. Everything else is reported per item.
