---
title: POST /v1/depth
---

Monocular depth estimation with Depth Anything V2 Small. Returns summary statistics and a depth map PNG. Costs 2 credits per call.

> [!note] Depth is available when GET /v1/models lists `depth-anything-v2` with `"available": true`. Until the model is configured on the hosted API, the endpoint answers 503 and charges nothing; run it on your own hardware with `openeye serve depth-anything` in the meantime.

### Request

Same image input as POST /v1/detect: multipart `file`, JSON `image_url` / `image_base64` / `upload_id`, or a raw JPEG/PNG body.

```bash
curl -X POST https://openeye.sh/v1/depth \
  -H "Authorization: Bearer oe_your_key_here" \
  -F "file=@scene.jpg"
```

### Response

```json
{
  "model": "depth-anything-v2",
  "depth_map": "iVBORw0KGgoAAAANSUhEUgAA...",
  "depth_map_format": "png",
  "depth_map_width": 1024,
  "depth_map_height": 576,
  "encoding": "8-bit grayscale, brighter = closer (relative inverse depth, min-max normalized)",
  "stats": { "min": 0.0, "max": 7.91, "mean": 2.34, "median": 2.01, "p5": 0.42, "p95": 6.12 },
  "image": { "width": 1280, "height": 720 },
  "width": 1280,
  "height": 720,
  "inference_ms": 410.5,
  "credits_used": 2
}
```

`depth_map` is a base64-encoded grayscale PNG where brighter pixels are closer to the camera. It keeps the input's aspect ratio with the longest side capped at 1,024 px (`depth_map_width` × `depth_map_height`); scale it to `image` to line it up with the photo. `stats` summarize the raw model output in relative units (larger = closer); they compare regions within one image, not meters. The top-level `width` and `height` duplicate `image` for older clients.

```python
import base64
open("depth.png", "wb").write(base64.b64decode(resp.json()["depth_map"]))
```

### Self-hosted

```bash
openeye pull depth-anything
openeye serve depth-anything --port 8000

curl -X POST http://localhost:8000/v1/depth \
  -H "Authorization: Bearer oe_local" \
  -F "file=@scene.jpg"
```

Or with the CLI: `openeye api depth scene.jpg --server http://localhost:8000` (needs OPENEYE_API_KEY set to any oe_ value). The self-hosted response has the same `depth_map`, `image`, `width` and `height` fields; `credits_used` is only counted locally and nothing is charged.
