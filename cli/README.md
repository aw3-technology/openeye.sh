# openeye-sh

**Ollama for vision AI models** — pull, run, and serve computer-vision models from your terminal.

<!-- mcp-name: io.github.aw3-technology/openeye -->

## Install

```bash
pipx install openeye-sh
```

With extras:

```bash
pipx install "openeye-sh[yolo]"        # YOLO object detection
pipx install "openeye-sh[depth]"       # Monocular depth estimation
pipx install "openeye-sh[camera]"      # OpenCV camera support
pipx install "openeye-sh[mcp]"         # MCP server (openeye-mcp)
pipx install "openeye-sh[all]"         # YOLO + depth + grounding + VLM + camera
```

Other extras: `sam`, `rfdetr`, `smolvla`, `ocr`, `face`, `embedding`, `grounded-sam`, `onnx`, `onnx-gpu`, `tensorrt`, `vlm`, `cloud`, `screen` (mss, for the MCP screenshot tool). Requires Python 3.12+. Quote the brackets in zsh/fish. Run `openeye doctor` to check the install; it prints a fix for each problem.

## Models

| Model id | Task | Extra | Weights | Output fields |
|----------|------|-------|---------|---------------|
| `yolov8` | detection | `yolo` | yolov8n.pt (~6 MB) | `objects` |
| `yolo26` | detection | `yolo` | Ultralytics YOLO26 nano, yolo26n.pt (~6 MB) | `objects` |
| `rfdetr` | detection | `rfdetr` | rfdetr-base (~120 MB) | `objects` |
| `grounding-dino` | open-vocabulary detection | `grounding` | grounding-dino-tiny (~341 MB) | `objects` (`--prompt`) |
| `depth-anything` | depth | `depth` | Depth-Anything-V2-Small (~98 MB) | `depth_map` |
| `sam2` | segmentation | `sam` | sam2-hiera-small (~150 MB) | `segmentation_masks` |
| `grounded-sam2` | open-vocabulary segmentation | `grounded-sam` | grounding-dino-tiny + sam2.1-hiera-tiny (~845 MB) | `objects`, `segmentation_masks` (`--prompt`) |
| `yolo26-pose` | pose | `yolo` | yolo26n-pose.pt (~8 MB) | `poses` (17 COCO keypoints), `objects` |
| `yolo26-cls` | classification | `yolo` | yolo26n-cls.pt (~6 MB) | `classifications` (top-5 ImageNet) |
| `rapidocr` | ocr | `ocr` | PP-OCR ONNX models bundled in the `rapidocr` wheel (~32 MB) | `text`, `text_blocks`, `objects` |
| `yunet` | face | `face` | face_detection_yunet_2023mar.onnx (~0.2 MB) | `faces` (5 landmarks), `objects`, `blurred_image` |
| `clip` | embedding | `embedding` | CLIP ViT-B/32 LAION-2B (~605 MB) | `embedding` (512-d), `classifications` (`--prompt`) |
| `smolvla` | vla | `smolvla` | smolvla_base (~500 MB) | `vla_action` |

```bash
openeye run yolo26-pose people.jpg --pretty
openeye run yolo26-cls photo.jpg --pretty
openeye run rapidocr receipt.jpg | jq -r .text
openeye run yunet crowd.jpg --prompt blur --visualize      # writes crowd_blurred.png
openeye run clip photo.jpg --prompt "cat, dog, car"        # embedding + zero-shot labels
openeye run grounded-sam2 kitchen.jpg --prompt "mug, laptop" --visualize
```

Notes: `--prompt` takes comma-separated labels for `clip` and `grounded-sam2`. For `yunet`, a prompt containing "blur" adds `blurred_image` (base64 PNG) with every detected face blurred. Box and keypoint coordinates are normalized to 0-1. From Python, `clip`'s adapter also has `embed_text(["a photo of a cat"])` for text vectors in the same space. RapidOCR's English/Chinese models ship inside the `rapidocr` package, so `openeye pull rapidocr` only checks the install. If you pulled `yolo26` before YOLO26 weights were published (it shipped YOLO11n then), run `openeye pull yolo26 --force` to switch.

## Quick Start

```bash
# List available models
openeye list

# Pull a model
openeye pull yolov8

# Run inference on an image
openeye run yolov8 image.jpg

# Video, globs, URLs; export formats; chains; tiling; filters
openeye run yolov8 clip.mp4 --stride 5 --visualize        # per-frame JSON + clip_annotated.mp4
openeye run yolov8 'photos/*.jpg' -o out.jsonl --resume    # JSONL, skips images already done
openeye run yolov8 ./images/ -f coco -o dataset.json       # also: jsonl, csv, geojson, yolo, voc
openeye run grounding-dino+sam2 img.jpg -p "red mug"       # SAM2 mask per detected box
openeye run yolov8+depth-anything img.jpg                  # median depth per detection
openeye run yolov8 aerial.jpg --tile 640 --overlap 0.2     # sliced inference + NMS merge
openeye run yolov8 img.jpg --classes person,car --max-det 10 --min-area 400

# Start the API server
openeye serve yolov8

# Live camera stream with detection
openeye watch --models yolov8

# Full command reference (add --json for machine-readable output)
openeye docs
```

### Tracking, zones and line counting (`openeye watch`)

```bash
# Stable track IDs across frames (ByteTrack: Kalman + IoU, pure numpy)
openeye watch --models yolov8 --track

# Polygon zone A and a counting line "door" (coords normalized 0-1, origin top-left),
# with enter/exit/cross events appended to a JSONL file
openeye watch --models yolov8 --track \
  --zone A:0.1,0.1,0.5,0.1,0.5,0.9,0.1,0.9 --line door:0.5,0,0.5,1 \
  --events events.jsonl

# Zones/lines from YAML; --json prints one JSON object per frame instead of the TUI
openeye watch --zones-file zones.yaml --json
```

- `--zone NAME:x1,y1,...` (repeatable, 3+ points) and `--line NAME:x1,y1,x2,y2` (repeatable) imply `--track`.
- Events look like `{"type":"enter","zone":"A","track_id":3,"class":"person","ts":...}`; `exit` events caused by a track disappearing carry `"lost": true`; line events are `{"type":"cross","line":"door","direction":"in",...}`.
- Line direction: `in` is the line direction (p1 to p2) turned 90° counter-clockwise on screen, so `door:0.5,0,0.5,1` counts left-to-right as `in`. Swap the endpoints to flip it.
- A box's position is its bottom-centre (feet). Change it with `anchor: center|top` in the zones file.
- Zones file format:

```yaml
anchor: bottom
zones:
  - name: A
    points: [[0.1, 0.1], [0.5, 0.1], [0.5, 0.9], [0.1, 0.9]]
    classes: [person]   # optional
lines:
  - name: door
    points: [[0.5, 0.0], [0.5, 1.0]]
```

From Python, any frame loop can use `openeye_ai.tracking.TrackingPipeline` (or `Tracker().update(detections)`). ByteTrack's second stage recovers low-confidence detections only if the detector returns them, so tracking works best with a low detector confidence threshold.

## Hosted API

The `openeye api` commands call the hosted API at `https://openeye.sh/v1` (override with `OPENEYE_API_URL` or `--server`). Create a key in the [dashboard](https://openeye.sh/dashboard/settings/api-keys) and buy credits under Settings → Credits.

```bash
export OPENEYE_API_KEY=oe_your_key_here
openeye api detect photo.jpg            # 1 credit
openeye api models
openeye api usage --days 7
```

`openeye api describe` is live on the hosted API (3 credits). `openeye api depth` returns 501 (depth is self-hosted only via `openeye serve depth-anything`).

## Environment Variables

| Variable | Default | Used by |
|----------|---------|---------|
| `OPENEYE_SERVER_URL` | `http://localhost:8000` | `health`, `nebius-stats`, `server-config-*`, `agent start/stop/status/memory/recall` |
| `OPENEYE_API_URL` | `https://openeye.sh` | `openeye api ...` |
| `OPENEYE_API_KEY` | — | `openeye api ...` (`oe_...` key) |
| `OPENEYE_FLEET_URL` | `http://localhost:8001` | `openeye fleet ...` (also the default `--server` for `fleet agent`) |
| `OPENEYE_DEVICE_API_KEY` | — | `openeye fleet agent` (device key, `oek_...`) |
| `OPENEYE_TOKEN` | — | `openeye fleet ...` (Better Auth session token for the fleet control plane) |
| `OPENEYE_SERVER_API_KEY` | — | `openeye serve`: if set, `/v1/*` only accepts this key |
| `CORS_ORIGINS` | openeye.sh + localhost dev ports | `openeye serve` allowed origins |
| `OPENROUTER_API_KEY` / `NEBIUS_API_KEY` | — | VLM features of `openeye serve` and `vlm-demo` |

## Features

- **Model management** — pull, list, and run vision models (detection, depth, segmentation, pose, OCR, faces, classification, embeddings)
- **REST & WebSocket API** — FastAPI server with `/predict`, `/v1/*`, and streaming WebSocket endpoints; the [openeye.sh dashboard](https://openeye.sh/dashboard) can connect to it
- **Hosted API client** — `openeye api` for `https://openeye.sh/v1`
- **MCP server** — `openeye-mcp` (stdio) for MCP-capable agents: run models on image paths, URLs or base64 (optionally returning an annotated PNG), screenshots and camera frames, recall agent memory, and start/list/stop servers; run it without installing via `uvx --from "openeye-sh[mcp]" openeye-mcp`
- **Live perception** — real-time camera inference with VLM reasoning
- **Fleet management** — `openeye fleet` client and device agent for the self-hosted fleet control plane
- **Agentic loop** — continuous perception + reasoning + planning pipeline
- **Safety guardian** — configurable safety zone monitoring for robotics

## Links

- [Homepage](https://openeye.sh)
- [Documentation](https://openeye.sh/docs)
- [Repository](https://github.com/aw3-technology/openeye.sh)
