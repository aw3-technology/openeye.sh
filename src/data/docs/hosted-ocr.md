---
title: POST /v1/ocr
---

Text recognition (OCR) with RapidOCR (PP-OCRv4). Costs 2 credits per call.

> [!note] OCR runs on OpenEye's GPU host and is available when GET /v1/models lists `rapidocr` with `"available": true`. When the GPU host isn't configured but scene description is enabled, OCR falls back to the vision-language model: you get the text, but `confidence` and `bbox` are null. When neither is available the endpoint answers 503 and charges nothing.

### Request

Same image input as POST /v1/detect: multipart `file`, JSON `image_url` / `image_base64` / `upload_id`, or a raw JPEG/PNG body. Optional `model`: `rapidocr` (the default).

```bash
curl -X POST https://openeye.sh/v1/ocr \
  -H "Authorization: Bearer oe_your_key_here" \
  -F "file=@receipt.jpg"
```

### Response

```json
{
  "model": "rapidocr",
  "text": "ACME COFFEE\nLatte 4.50\nTotal 4.50",
  "lines": [
    { "text": "ACME COFFEE", "confidence": 0.98, "bbox": { "x": 0.21, "y": 0.04, "w": 0.55, "h": 0.05 } },
    { "text": "Latte 4.50", "confidence": 0.95, "bbox": { "x": 0.10, "y": 0.22, "w": 0.80, "h": 0.04 } },
    { "text": "Total 4.50", "confidence": 0.96, "bbox": { "x": 0.10, "y": 0.61, "w": 0.80, "h": 0.04 } }
  ],
  "image": { "width": 900, "height": 1600 },
  "inference_ms": 120.7,
  "credits_used": 2
}
```

`text` is every line joined with newlines, in reading order. `bbox` is normalized 0–1 with a top-left origin, like detection boxes.
