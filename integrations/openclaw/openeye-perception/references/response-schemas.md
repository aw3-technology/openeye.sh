# Response Schemas

Example JSON responses from the OpenEye hosted API (`https://openeye.sh/v1`).

## POST /v1/detect

```json
{
  "model": "yolov8",
  "objects": [
    {
      "label": "person",
      "confidence": 0.92,
      "bbox": { "x": 0.12, "y": 0.08, "w": 0.35, "h": 0.80 }
    },
    {
      "label": "chair",
      "confidence": 0.78,
      "bbox": { "x": 0.55, "y": 0.40, "w": 0.25, "h": 0.45 }
    }
  ],
  "image": { "width": 1920, "height": 1080 },
  "inference_ms": 183.4,
  "credits_used": 1
}
```

Bounding boxes are normalized (0–1): `x`,`y` is the top-left corner, `w`,`h` the size.

## POST /v1/describe

```json
{
  "model": "qwen/qwen2.5-vl-72b-instruct",
  "description": "A person sits at a wooden desk with an open laptop; a coffee mug is to the right and a bookshelf is in the background.",
  "image": { "width": 1920, "height": 1080 },
  "inference_ms": 2105.3,
  "credits_used": 3
}
```

## POST /v1/depth

When `depth-anything-v2` is available:

```json
{
  "model": "depth-anything-v2",
  "depth_map": "<base64 PNG>",
  "depth_map_format": "png",
  "depth_map_width": 518,
  "depth_map_height": 392,
  "encoding": "8-bit grayscale, brighter = closer (relative inverse depth, min-max normalized)",
  "stats": { "min": 0.0, "max": 1.0, "mean": 0.42 },
  "image": { "width": 1920, "height": 1080 },
  "inference_ms": 840.2,
  "credits_used": 2
}
```

When it isn't configured (no charge):

```json
{ "error": "..." }   // HTTP 503
```

## GET /v1/models

Abridged (the full list also has `yolov8n`, `yolov8s`, `yolov8m`, `yolo11n/s/m`, `owlv2`, `sam2`, `rapidocr`, `clip-vit-b-32`). `available` and `provider` reflect what is configured right now.

```json
[
  {
    "id": "yolov8",
    "name": "YOLOv8 Nano",
    "task": "detection",
    "endpoint": "/v1/detect",
    "credits_per_call": 1,
    "description": "Real-time object detection with 80 COCO classes. Alias of yolov8n.",
    "default": false,
    "available": true,
    "provider": "onnx"
  },
  {
    "id": "qwen2.5-vl",
    "name": "Qwen2.5-VL",
    "task": "description",
    "endpoint": "/v1/describe",
    "credits_per_call": 3,
    "description": "Scene description and visual Q&A.",
    "default": true,
    "available": true,
    "provider": "openrouter"
  },
  {
    "id": "depth-anything-v2",
    "name": "Depth Anything V2 Small",
    "task": "depth",
    "endpoint": "/v1/depth",
    "credits_per_call": 2,
    "description": "Monocular relative depth. Returns a grayscale PNG depth map (brighter = closer) and statistics.",
    "default": true,
    "available": false,
    "provider": null
  }
]
```

## GET /v1/usage

```json
{
  "balance": 847,
  "credits_remaining": 847,
  "total_requests": 153,
  "total_calls": 153,
  "total_credits_used": 153,
  "credits_used": 153,
  "electrum_balance": null,
  "by_endpoint": { "/v1/detect": 153 },
  "by_api_key": [ { "api_key_id": "...", "name": "laptop", "key_prefix": "oe_ab12", "requests": 153, "credits": 153, "errors": 0, "by_endpoint": { "/v1/detect": { "requests": 153, "credits": 153 } } } ],
  "daily_credits": { "2026-11-03": 15, "2026-11-04": 22 },
  "truncated": false
}
```

`balance` and `credits_remaining` are the same value; `total_requests`/`total_calls` and `total_credits_used`/`credits_used` are aliases kept for different clients.

## Errors

```json
{ "error": "Not enough credits. Buy more at https://openeye.sh/dashboard/settings/credits" }
```

## GET /devices (self-hosted fleet control plane)

```json
[
  {
    "id": "6f1c2a4e-0b7d-4c1e-9a55-2f3b8d9e1c07",
    "name": "warehouse-cam-01",
    "device_type": "camera",
    "status": "online",
    "firmware_version": "2.1.0",
    "current_model_id": "yolov8",
    "current_model_version": "v2.1.0",
    "last_heartbeat_at": "2026-11-04T10:30:00Z",
    "tags": { "location": "warehouse-a", "floor": "1" }
  }
]
```
