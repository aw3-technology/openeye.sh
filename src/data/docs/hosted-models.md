---
title: GET /v1/models
---

Lists the hosted models, the endpoint each one serves, what it costs, and whether it's available right now. Free and public: no API key needed.

```bash
curl https://openeye.sh/v1/models
```

```json
[
  { "id": "yolov8n", "name": "YOLOv8 Nano", "task": "detection", "endpoint": "/v1/detect",
    "credits_per_call": 1, "default": true, "available": true,
    "description": "Real-time object detection with 80 COCO classes." },
  { "id": "owlv2", "name": "OWLv2", "task": "grounded-detection", "endpoint": "/v1/detect",
    "credits_per_call": 3, "available": false,
    "description": "Open-vocabulary detection from a text prompt." }
]
```

Each entry has `id`, `name`, `task`, `endpoint`, `credits_per_call`, `description` and `available`; the default model for an endpoint also has `"default": true`.

| Model | Task | Endpoint | Credits |
|-------|------|----------|---------|
| yolov8n (default; `yolov8` is an alias) | detection | POST /v1/detect | 1 |
| yolov8s, yolov8m, yolo11n, yolo11s, yolo11m | detection | POST /v1/detect with `model` | 1 |
| owlv2 | grounded-detection | POST /v1/detect with `prompt` | 3 |
| qwen2.5-vl | description | POST /v1/describe | 3 |
| depth-anything-v2 | depth | POST /v1/depth | 2 |
| sam2 | segmentation | POST /v1/segment | 4 |
| rapidocr | ocr | POST /v1/ocr | 2 |
| clip-vit-b-32 | embedding | POST /v1/embed | 1 per input |

YOLOv8 Nano is always live. The rest depend on what the hosted API has configured: trust the `available` flag. A call to a model with `"available": false` answers 503 and charges nothing. POST /v1/batch runs any of these tasks at 20% off.

From the CLI: `openeye api models` (`--json` for the raw response; works without OPENEYE_API_KEY). `GET https://openeye.sh/v1` is also public and returns a JSON index of every endpoint, its methods, and whether it needs a key. For models on your own machine, run `openeye list`.
