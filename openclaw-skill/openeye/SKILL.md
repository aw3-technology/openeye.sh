---
name: openeye
description: Run computer vision inference, manage models, serve perception APIs, call the hosted OpenEye API, and manage edge device fleets using the OpenEye CLI. Use when working with object detection, depth estimation, camera feeds, model benchmarking, or robot/agent perception. Triggers on phrases like "detect objects", "run inference", "pull a vision model", "start perception server", "hosted vision API", "check OpenEye credits", "manage fleet", "deploy model to devices", "watch camera", "benchmark model", "run yolo", "depth estimation", "scene understanding", "safety zones", "custom adapter".
---

# OpenEye

OpenEye is an open-source CLI perception engine for robots and autonomous agents. It wraps vision models (YOLOv8/YOLO26 incl. pose and classification, RF-DETR, Grounding DINO, SAM 2, Grounded SAM 2, Depth Anything, RapidOCR, YuNet faces, CLIP, SmolVLA) behind one interface with tracking, 3D estimation, safety and fleet management. It runs two ways:

- **Self-hosted**: models run on this machine through `openeye run` / `openeye serve`. Free, works offline, supports every model.
- **Hosted API**: `https://openeye.sh/v1`, no GPU or model downloads. Needs an API key and credits. Detection and description are the core endpoints; depth, segmentation, OCR and embeddings run where the hosted model is configured (check `openeye api models`).

Install: `pipx install "openeye-sh[all]"` (Python 3.12+). Add extras as needed, e.g. `pipx install "openeye-sh[yolo,camera]"`.
Config: `~/.openeye/config.yaml` · Models: `~/.openeye/models/`

## Choosing a path

| Situation | Use |
|---|---|
| No GPU / can't install ML deps / detection or scene description | Hosted: `openeye api detect` / `openeye api describe` or curl |
| Hosted depth, segmentation, OCR, embeddings, open-vocab detection | Hosted via curl or MCP, if `GET /v1/models` lists the model as `available` |
| Video, tracking, offline use, or a model the hosted API lacks | Self-hosted: `openeye run` / `openeye serve` |
| Batch of many images and the user pays per call | Self-hosted, or check credits first with `openeye api usage` |

## Hosted API (https://openeye.sh/v1)

The user creates a key at https://openeye.sh/dashboard/settings/api-keys and buys credits at https://openeye.sh/dashboard/settings/credits.

```bash
export OPENEYE_API_KEY="oe_..."            # never echo this value

openeye api models                         # models + credit costs + availability
openeye api detect photo.jpg --pretty      # YOLOv8 detection, 1 credit
openeye api detect photo.jpg -c 0.5        # higher confidence threshold
openeye api describe photo.jpg -p "Is anyone on the ladder?"   # 3 credits
openeye api depth photo.jpg -o depth.png   # 2 credits, if available
openeye api usage --days 7                 # balance and recent usage
```

Without the CLI:

```bash
curl -s https://openeye.sh/v1/detect \
  -H "Authorization: Bearer $OPENEYE_API_KEY" \
  -F file=@photo.jpg -F confidence=0.3 | jq '.objects'

curl -s https://openeye.sh/v1/detect -H "Authorization: Bearer $OPENEYE_API_KEY" \
  -F file=@photo.jpg -F prompt="red mug, laptop"          # open-vocabulary, 3 credits

curl -s "https://openeye.sh/v1/usage?days=30" -H "Authorization: Bearer $OPENEYE_API_KEY"
```

Facts to rely on:

- Images: JPEG or PNG, under 4 MB (multipart `file`, JSON `image_url`/`image_base64`, or `POST /v1/uploads` for up to 20 MB).
- Credits: `detect` 1 (3 with `prompt`, OWLv2; `model` picks yolov8n/s/m or yolo11n/s/m), `describe` 3 (Qwen2.5-VL), `depth` 2, `ocr` 2, `segment` 4, `embed` 1 per input; `POST /v1/batch` runs one task over up to 32 images at 20% off. The CLI only wraps detect/describe/depth/models/usage; use curl for the rest.
- A model that isn't configured on the hosted API answers 503 and charges nothing. `openeye api models` shows `available` per model; fall back to self-hosted (`openeye run depth-anything`, `sam2`, `rapidocr`, `clip`).
- `Idempotency-Key: <id>` on a POST makes retries safe (no double charge within 24 h).
- Errors are JSON `{"error": "..."}`: 401 bad key, 402 out of credits (tell the user to buy credits), 413 image too large, 415 not JPEG/PNG, 429 rate limited (60/min per key by default; wait `Retry-After` seconds), 503 model not configured.
- `OPENEYE_API_URL` overrides the base URL (default `https://openeye.sh`); `openeye api ... --server http://localhost:8000` sends the same calls to a local `openeye serve`.

## Self-hosted: models

```bash
openeye list                              # available models + download status
openeye pull yolov8                       # download weights
openeye pull yolov8 --quantized           # INT8 ONNX variant
openeye pull grounding-dino               # open-vocabulary detection
openeye remove yolov8                     # delete weights (ask the user first)
openeye update-registry                   # refresh model catalog
openeye pull ./best.pt --as my-detector   # import your own Ultralytics .pt (task auto-detected)
openeye pull ./model.onnx --as x --task detection   # or hf:org/repo:file.onnx
openeye pull x --variant int8             # int8/fp16 copy of an ONNX model, built locally
openeye models info yolov8 --json         # license, classes, size, hardware hints, install state
openeye run yolov8 photo.jpg --device mps # auto: cuda > mps > cpu; --backend coreml on macOS
openeye pack yolov8 -o bundle.tar         # air-gapped install: `openeye --offline unpack bundle.tar`
```

Model keys: `yolov8`, `yolo26`, `yolo26-pose`, `yolo26-cls`, `rfdetr`, `grounding-dino`, `sam2`, `grounded-sam2`, `depth-anything`, `rapidocr`, `yunet`, `clip`, `smolvla`. `openeye doctor` checks extras, GPU, camera and model checksums.

## Self-hosted: inference

```bash
openeye run yolov8 photo.jpg --pretty                     # human-readable output
openeye run yolov8 photo.jpg -c 0.5                       # confidence threshold
openeye run yolov8 photo.jpg --visualize                  # also save an annotated image
openeye run depth-anything photo.jpg -o depth.json        # write JSON to a file
openeye run grounding-dino photo.jpg -p "red mug"         # open-vocab detection
openeye run yolov8 ./images/ -f coco -o coco.json        # directory/glob/URL; json, jsonl, coco, yolo, voc, csv, geojson
openeye run grounding-dino+sam2 photo.jpg -p "red mug"    # chain: boxes -> masks
openeye run yolov8 clip.mp4 --track --zone dock:0.1,0.1,0.5,0.1,0.5,0.6 --events ev.jsonl  # video + zones
openeye run yolov8 aerial.jpg --tile 640 --classes car,truck --max-det 100   # sliced inference + filters
openeye run yolov8 photo.jpg --backend onnx               # onnx, tensorrt or coreml backend
```

Default output is JSON (`model`, `task`, `image`, `objects[]` with `label`, `confidence`, normalized `bbox {x,y,w,h}`, `inference_ms`):

```bash
openeye run yolov8 photo.jpg | jq '.objects[] | select(.confidence > 0.8)'
```

## Live camera

```bash
openeye watch -m yolov8 -c 0                       # terminal UI with detections (needs [camera])
openeye watch -m yolov8,depth-anything -c 0 --demo # multi-model, pre-warmed
openeye watch -m yolov8 --video clip.mp4 --safety  # video file fallback + Safety Guardian overlay
openeye watch -m yolov8 --rules rules.yaml         # fire webhook / Slack / MQTT actions from YAML rules
openeye watch -m yolov8 --track --line door:0.5,0,0.5,1 --events ev.jsonl   # tracking + line counting
openeye watch -m yolov8 --json                     # one JSON object per frame instead of the TUI
```

Rules (`rules.yaml`): each rule has `when` (`class`, `min_confidence`, `zone`, `count`, `for`, `debounce`, `time`), `cooldown`, and `actions` (`log`, `webhook`, `slack`, `mqtt`, `shell`). Shell actions only run with `--allow-shell`. Dry-run a file against recorded events with `openeye rules test rules.yaml --events sample.jsonl`.

## Serve over HTTP/WebSocket

```bash
openeye serve yolov8 --port 8000 --demo   # foreground; background it if you need the shell
openeye serve yolov8,sam2,depth-anything --max-loaded 2   # several models, loaded on first use
openeye serve yolov8 --host 0.0.0.0 --api-key "$KEY"      # default host is 127.0.0.1
openeye serve yolov8 --source rtsp://cam.local/stream1    # continuous stream ingest
openeye serve yolov8 --vlm-provider ollama --vlm-model qwen2.5vl   # VLM routes on a local model, no key
openeye serve yolov8 --max-batch 8 --config serve.yaml   # dynamic batching; POST /config/reload re-reads the file
openeye health                            # check it (uses OPENEYE_SERVER_URL, default http://localhost:8000)
```

Endpoints:

- `POST /predict` — multipart `file` → JSON detections (`?model=` picks a served model)
- `GET /models`, `POST /models/{name}/reload` — served/loaded models, hot swap
- `POST /jobs` → id, `GET /jobs/{id}` — async images/videos (uploads or URLs), optional `webhook_url` (HMAC-signed with `--webhook-secret`)
- `POST /streams` — ingest RTSP/HTTP/camera; results on `ws://host:port/ws/streams`
- `GET /health`, `GET /metrics` (`?format=json`), `GET /metrics/prometheus`, `GET /queue/status`, `GET|PUT /config`, `POST /config/reload`, `GET /docs`
- `/v1/detect|depth|describe|models|usage` — same contract as the hosted API (any `oe_` key unless the server has a key)
- WebSockets: `ws://host:port/ws`, `/ws/streams`, `/ws/perception`, `/ws/agentic`, `/ws/vlm`
- With `--api-key`/`OPENEYE_SERVER_API_KEY` every route except `/health` needs `Authorization: Bearer <key>` (WebSockets: `?token=<key>`)
- `--grpc-port 50051` adds gRPC (`pip install 'openeye-sh[grpc]'`)
- `GET /` — built-in browser dashboard. The https://openeye.sh dashboard can also connect to this server (Server dialog: URL plus an API key field for servers started with `--api-key`).

```bash
curl -s -X POST http://localhost:8000/predict -F "file=@photo.jpg" | jq .
```

## Benchmark

```bash
openeye bench yolov8 --runs 20 --warmup 5   # latency stats
```

## Custom models

```bash
openeye register-adapter my-model ./adapter.py --name "My Model" --task detection
openeye add-model my-model --name "My Model" --task detection --adapter my-model --hf-repo user/repo
openeye pull my-model && openeye run my-model photo.jpg
```

For writing custom adapters, see `references/custom-adapters.md`.

## Fleet Management

The fleet control plane is self-hosted (FastAPI on port 8001, Postgres). The CLI needs `OPENEYE_FLEET_URL` (default `http://localhost:8001`) and `OPENEYE_TOKEN` (the user's OpenEye session token). Devices can also be managed in the dashboard at https://openeye.sh/dashboard/fleet. Full reference: `references/fleet.md`.

```bash
openeye fleet register cam-01 --type camera
openeye fleet ls --status online
openeye fleet deploy --name yolo-v2-rollout --model yolov8 --version v2.1.0 --strategy canary
openeye fleet rollback <deployment-id>
openeye fleet config <device-id> '{"danger_zone_m": 0.5}'
openeye fleet agent --device-id <id> --api-key oek_...   # run on the device
```

Deployment strategies: `canary`, `rolling`, `blue_green`, `all_at_once`.

Gated canary with automatic rollback: `openeye fleet rollout yolov8 --version v2.1.0 --canary 10 --step 25 --interval 30m --gate latency_ms<=80 --watch` (see `references/fleet.md`).

## Perception Pipeline

Multi-stage processing: detection -> depth -> tracking -> 3D -> scene graph -> safety -> change detection. See `references/perception-pipeline.md`.

- Object tracking with consistent IDs across frames
- 3D position estimation from 2D detections + depth
- Scene graphs with spatial relations (ON, UNDER, NEAR, LEFT_OF)
- Safety guardian with zone-based awareness and emergency halt
- Agent loop: `openeye agent run --goal "monitor the scene"` (`--vlm-provider nebius|openrouter`, or `ollama|llamacpp|mlx` to keep it offline)
- Memory: `openeye agent recall "when was the red mug last seen?"` searches the local SQLite memory
- Privacy: a `visual_redaction` governance policy (preset `privacy_redaction`) blurs faces and license plates before frames leave the device; try it with `openeye govern redact photo.jpg`

## MLOps

```bash
openeye mlops loop yolov8 --dry-run          # feedback -> dataset -> train -> evaluate -> promote-if-better
openeye mlops autolabel ./images --prompt "mug, laptop" --out dataset/ --review   # needs: openeye pull grounding-dino
```

## MCP

For MCP clients, the `openeye-mcp` server (install `openeye-sh[mcp]`) exposes 22 tools: the local commands plus the hosted `openeye_api_detect`, `openeye_api_describe`, `openeye_api_depth`, `openeye_api_segment`, `openeye_api_ocr`, `openeye_api_embed`, `openeye_api_models` and `openeye_api_usage`, screen and camera capture (`openeye_screenshot_detect`, `openeye_camera_snapshot`), agent memory (`openeye_recall`, `openeye_memory_stats`) and server control (`openeye_servers`, `openeye_stop`). Images can be passed as `image_path`, `image_url` or `image_base64`; `annotate: true` returns an annotated PNG. Set `OPENEYE_API_KEY` in its environment for the hosted tools. Without a local install, the hosted tools are also at `https://openeye.sh/mcp` (Streamable HTTP, `Authorization: Bearer oe_...`). If something doesn't work, `openeye doctor` lists each problem with a fix.

## Notes

- Python 3.12+. GPU optional (CPU fallback).
- Models download from Hugging Face on first pull; large ones take minutes.
- `openeye docs` prints the full CLI reference (`--json` for machines).
- Never print `OPENEYE_API_KEY`, `OPENEYE_TOKEN` or device keys.
