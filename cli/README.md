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
pipx install "openeye-sh[all]"         # YOLO + depth + grounding + VLM + gRPC + camera
```

Other extras: `sam`, `rfdetr`, `smolvla`, `ocr`, `face`, `embedding`, `grounded-sam`, `onnx`, `onnx-gpu`, `tensorrt`, `onnx-directml` (Windows), `quantize`, `coreml` (macOS), `vlm`, `cloud`, `screen` (mss, for the MCP screenshot tool), `grpc` (`serve --grpc-port`), `mqtt` (MQTT connector and rule actions). Requires Python 3.12+. Quote the brackets in zsh/fish. Run `openeye doctor` to check the install; it prints a fix for each problem.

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
openeye run yolov8 clip.mp4 --track --zone A:0.1,0.1,0.5,0.1,0.5,0.9 --events ev.jsonl  # video: tracks, zones, lines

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

## Your own weights, acceleration, offline installs

```bash
# Bring your own weights: registered in ~/.openeye/custom_models.yaml, merged with
# the built-in registry, so list/run/models info/remove all work
openeye pull ./best.pt --as my-detector                 # Ultralytics: task + classes auto-detected
openeye pull ./model.onnx --as x --task detection       # ONNX (YOLO-style head, or --task classification)
openeye pull hf:org/repo:weights.onnx --as x --task detection   # hf:org/repo[@rev][:file]

# Quantized variants of ONNX models, built locally next to the base weights
openeye pull x --variant int8        # dynamic int8 (CPU); fp16 for GPU/CoreML. Needs [quantize]
openeye run x photo.jpg --variant fp16   # also built on demand

# Devices: cuda > mps > cpu by default; override per run or with OPENEYE_DEVICE
openeye run depth-anything photo.jpg --device mps
openeye run my-detector photo.jpg --backend coreml   # Apple Silicon: ONNX CoreML provider,
                                                     # or a cached .mlpackage export for YOLO ([coreml])

# Model facts: license, task, input size, classes, size, sha256, extra, hardware hints, install path
openeye models info yolov8 --json

# Air-gapped installs: every file's sha256 is checked before anything is installed
openeye pack yolov8 my-detector -o bundle.tar      # on a connected machine
openeye --offline unpack bundle.tar                # on the target (or OPENEYE_OFFLINE=1)
```

Pulls verify the sha256 recorded in `models.yaml` (all Hugging Face weights have one; RF-DETR's
package-managed weights don't) and refuse to mark a mismatched download as pulled. With
`OPENEYE_OFFLINE=1` or `--offline`, `pull`, `hf:` imports and `update-registry` fail with a clear
message instead of touching the network, and the Hugging Face / transformers / Ultralytics offline
switches are set. MPS and CoreML are macOS-only and skipped elsewhere; on Windows, ONNX models use DirectML
automatically when `onnx-directml` is installed. Grounding DINO and SmolVLA skip MPS in auto mode (not validated there); `--device
mps` forces it.

## Hosted API

The `openeye api` commands call the hosted API at `https://openeye.sh/v1` (override with `OPENEYE_API_URL` or `--server`). Create a key in the [dashboard](https://openeye.sh/dashboard/settings/api-keys) and buy credits under Settings → Credits.

```bash
export OPENEYE_API_KEY=oe_your_key_here
openeye api detect photo.jpg            # 1 credit
openeye api describe photo.jpg -p "What's on the desk?"   # 3 credits
openeye api depth photo.jpg -o depth.png                 # 2 credits
openeye api detect photo.jpg --prompt "mug, laptop"     # open-vocabulary, 3 credits
openeye api segment photo.jpg                            # SAM 2, 4 credits
openeye api ocr receipt.jpg                              # 2 credits
openeye api embed photo.jpg -t "a cat" -t "a dog"        # 1 credit per input
openeye api models                      # credit costs and which models are available
openeye api usage --days 7
```

`detect` and `describe` are live. Depth and the other hosted tasks (segment, OCR, embed) answer `503` without charging until the deployment has a provider configured for them; `openeye api models` shows `available` per model. Call `/v1/batch` and `/v1/uploads` over HTTP or with the SDKs in `sdk/`. With a governance `visual_redaction` policy active (`OPENEYE_GOVERNANCE_CONFIG`), faces and plates are blurred before images are uploaded. Pointing `--server` at `http://localhost:8000` runs the same commands against your own `openeye serve` (nothing is charged).

## Environment Variables

| Variable | Default | Used by |
|----------|---------|---------|
| `OPENEYE_SERVER_URL` | `http://localhost:8000` | `health`, `nebius-stats`, `server-config-*`, `agent start/stop/status/memory/recall` |
| `OPENEYE_API_URL` | `https://openeye.sh` | `openeye api ...` |
| `OPENEYE_API_KEY` | — | `openeye api ...` (`oe_...` key) |
| `OPENEYE_FLEET_URL` | `http://localhost:8001` | `openeye fleet ...` (also the default `--server` for `fleet agent`) |
| `OPENEYE_DEVICE_API_KEY` | — | `openeye fleet agent` (device key, `oek_...`) |
| `OPENEYE_TOKEN` | — | `openeye fleet ...` (Better Auth session token for the fleet control plane) |
| `OPENEYE_SERVER_API_KEY` | — | `openeye serve --api-key`: key required on every route except `/health` |
| `OPENEYE_WEBHOOK_SECRET` | — | `openeye serve --webhook-secret`: HMAC key for job webhooks |
| `OPENEYE_DEVICE` | `auto` (cuda > mps > cpu) | model inference (`run --device` sets it) |
| `OPENEYE_OFFLINE` | — | `1`: never use the network for models (`--offline`) |
| `CORS_ORIGINS` | openeye.sh + localhost dev ports | `openeye serve` allowed origins |
| `OPENROUTER_API_KEY` / `NEBIUS_API_KEY` | — | VLM features of `openeye serve` and `vlm-demo` |
| `OPENEYE_HOME` | `~/.openeye` | Local state (models, memory DB, MLOps); point at a temp dir for tests |
| `OPENEYE_VLM_PROVIDER` | — | `ollama`, `llamacpp` or `mlx` for a local VLM (same as `--vlm-provider`) |
| `OPENEYE_MEMORY_EMBEDDER` | `auto` | Agent memory embedder: `auto`, `hash`, `sentence-transformers`, `clip` |
| `OPENEYE_GOVERNANCE_CONFIG` | — | Governance YAML whose `visual_redaction` policy blurs outgoing frames |

## More commands

```bash
# Agent memory (local SQLite, semantic + time-aware)
openeye agent recall "when was the red mug last seen?"

# Fully offline agent / server with a local VLM
openeye agent run --model yolov8 --vlm-provider ollama --vlm-model qwen2.5vl
openeye serve yolov8 --vlm-provider llamacpp

# Rules: YAML conditions -> webhook / Slack / MQTT / shell (opt-in) actions
openeye rules test rules.yaml --events sample.jsonl
openeye watch --models yolov8 --rules rules.yaml

# MLOps: feedback -> dataset -> train -> evaluate -> promote-if-better
openeye mlops loop yolov8 --dry-run
openeye mlops autolabel ./images --prompt "mug, laptop" --out dataset/ --review

# Fleet: canary rollout with metric gates and automatic rollback
openeye fleet rollout yolov8 --version 2.1.0 --canary 10 --step 25 --interval 30m --gate latency_ms<=80 --watch

# Privacy: blur faces / plates before frames leave the device
openeye govern redact photo.jpg
```

Optional extras: `openeye-sh[mqtt]` for MQTT actions and the MQTT connector. The ROS 2 bridge uses `rclpy` / `vision_msgs` from a sourced ROS 2 install. MLX needs `mlx-vlm`; semantic memory gets better with `sentence-transformers` or `sqlite-vec` installed, and works without them.

## Serving (`openeye serve`)

```bash
openeye serve yolov8                                  # one model on http://127.0.0.1:8000
openeye serve yolov8,sam2,depth-anything --max-loaded 2
openeye serve yolov8 --host 0.0.0.0 --api-key "$KEY"  # reachable from other machines
openeye serve yolov8 --source rtsp://cam.local/stream1 --source 0
openeye serve yolov8 --max-batch 8 --batch-window-ms 10 --grpc-port 50051
openeye serve yolov8 --config serve.yaml              # re-read via POST /config/reload or SIGHUP
```

Interactive API docs with request/response schemas are at `/docs` (OpenAPI at `/openapi.json`).

**Bind address.** The default host is `127.0.0.1` (earlier releases bound `0.0.0.0`), so the server is only reachable from this machine; the openeye.sh dashboard still works because it connects to `localhost`. Pass `--host 0.0.0.0` to accept LAN/robot clients. The server prints a warning when it binds to `0.0.0.0` without an API key. The Docker image passes `--host 0.0.0.0` explicitly.

**Several models.** The first model is the default and loads at startup; the others load on their first request. Choose one per request with `model`: `POST /predict?model=sam2`, a `model` form/JSON field on `/v1/detect|depth|describe`, `ws://…/ws?model=sam2` (or send `{"action":"model","model":"sam2"}`), and `model` on `/jobs`, `/streams` and gRPC. `--max-loaded N` caps resident models and evicts the least recently used idle one; the default model is never evicted, and a model serving a request is not evicted until it finishes (so the cap is soft).

| Endpoint | |
|---|---|
| `GET /models` | served and loaded models, in-flight counts, load errors |
| `POST /models/{name}/load` | load now instead of on first request |
| `POST /models/{name}/reload` | load a fresh instance (e.g. new weights), swap it in atomically, release the old one after its in-flight requests finish |
| `DELETE /models/{name}` | unload (not the default model) |

**Async jobs.** `POST /jobs` takes images and/or videos, as uploads (`file`, repeatable) or URLs (`url`; JSON: `url`/`urls`/`image_base64`/`images_base64`), plus optional `model`, `webhook_url`, `frame_stride` (default 1), `max_frames` (default 300) and `prompt`. It returns `202 {"id", "status_url"}`; poll `GET /jobs/{id}` (`queued → running → succeeded|failed`), list with `GET /jobs`, cancel with `DELETE /jobs/{id}`. `--job-workers` (default 2) jobs run at once, and up to 64 can be pending (then 429). Videos need OpenCV (`pip install 'openeye-sh[camera]'`). URLs must be public (private addresses are refused). Results are kept in memory (last 500 jobs) and are lost on restart.

When the job finishes, `webhook_url` receives `POST {"event": "job.succeeded"|"job.failed", "job": {...results...}}`, retried 3 times with backoff. Private webhook addresses are refused unless you pass `--webhook-allow-private`. With `--webhook-secret S` the request carries `X-OpenEye-Timestamp: T` and `X-OpenEye-Signature: sha256=HMAC_SHA256(S, "T." + raw_body)`:

```python
expected = (
    "sha256=" + hmac.new(secret, f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
)
ok = hmac.compare_digest(expected, request.headers["X-OpenEye-Signature"])
```

**Stream ingest.** `--source` (repeatable) or `POST /streams {"source", "model", "max_fps", "id"}` runs inference continuously on an RTSP/RTMP URL, an HTTP(S) MJPEG or HLS URL, a video file or a camera index (`"0"`), using OpenCV (`openeye-sh[camera]`) with its default backend for the OS (no backend such as FFmpeg is forced, so camera indexes work with AVFoundation, V4L2 and MSMF/DirectShow). A dropped source is reopened with exponential backoff (0.5 s up to 30 s). Inference takes the newest frame, capped by `--source-fps`/`max_fps` (default 5). Results (`{"type": "stream_result", "stream_id", "frame", ...PredictionResult}`) go to `WS /ws/streams` (`?stream=id1,id2` to filter), and to `WS /ws` clients that opt in with `?subscribe=streams` or `?subscribe=<id>`, or send `{"action": "subscribe", "streams": [...]}`. Plain `/ws` clients such as the dashboard webcam view are not sent them. `GET /streams`, `GET|DELETE /streams/{id}` show and stop streams (credentials in RTSP URLs are hidden). WebRTC ingest is not implemented.

**Auth.** With `--api-key` (or `OPENEYE_SERVER_API_KEY`), every route requires `Authorization: Bearer <key>` or `X-API-Key: <key>`. WebSockets and Server-Sent Event streams (`GET .../stream`) also accept `?token=<key>`, since browsers can't set headers on them. Exempt routes: `/health`, CORS preflights, and the static pages `/`, `/docs`, `/redoc` and `/openapi.json` (Swagger's Authorize button takes the key). `/v1/*` then accepts that key too. Previously `OPENEYE_SERVER_API_KEY` only protected `/v1/*`. To use a keyed server from the openeye.sh dashboard, enter the key in the **Server** dialog (stored only in that browser).

**Prometheus.** `GET /metrics` (or `/metrics/prometheus`, or `?format=prometheus`) returns the text exposition format. `GET /metrics?format=json` returns a JSON summary. Series include `openeye_requests_total` (labelled by route template), `openeye_inference_duration_seconds{model}`, `openeye_models_loaded`, `openeye_model_loads_total`, `openeye_model_evictions_total`, `openeye_model_reloads_total`, `openeye_inference_queue_depth`, `openeye_batch_size`, `openeye_jobs_total{status}`, `openeye_webhook_deliveries_total`, `openeye_stream_frames_total{stream}`, `openeye_stream_reconnects_total` and `openeye_auth_failures_total`.

**Platforms.** The server runs on macOS, Linux and Windows. It uses no POSIX-only calls, temporary files go through `tempfile`/`pathlib`, worker threads use `asyncio.to_thread` (which works with Windows' default Proactor loop), and gRPC and OpenCV are optional extras that are imported only when used.

**Dynamic batching.** `--max-batch N` (default 1, which turns batching off) coalesces concurrent requests for the same model into one `predict_batch(images)` call of up to N images. A batch waits at most `--batch-window-ms` (default 5) to fill. `ModelAdapter.predict_batch` loops over `predict()` by default; override it in an adapter whose backend batches natively. Prompted requests are not batched. Inference now runs in a worker thread, so `/health` and WebSockets keep answering during a long prediction.

**gRPC.** `--grpc-port 50051` (needs `pip install 'openeye-sh[grpc]'`) serves `openeye.v1.Inference` with `Predict`, `Health` and bidirectional `StreamPredict`. It listens on `--host` and uses the same API key (metadata `authorization: Bearer <key>` or `x-api-key`). The service is defined in [`openeye_ai/server/proto/openeye.proto`](openeye_ai/server/proto/openeye.proto); generate a client from it in any language, or in Python use `openeye_ai.server.grpc_server.InferenceClient`. The server builds the message types at runtime, so no generated code is committed.

**Hot reload.** `PUT /config` still replaces the runtime config (`vlm_model`, `cortex_llm`, `governance_config`; changing the governance policy re-creates the pipeline). An optional `server` object also changes serving settings live:

```yaml
# serve.yaml (openeye serve yolov8 --config serve.yaml)
vlm_model: qwen/qwen3.5-9b
server:
  models: [yolov8, sam2]   # add or remove served models (not the default one)
  max_loaded: 2
  max_batch: 8
  batch_window_ms: 10
```

With `--config`, `POST /config/reload` re-reads the file on every OS. On macOS and Linux, `kill -HUP <pid>` does the same; Windows has no SIGHUP, so use the HTTP route there. The SIGHUP handler is only installed when `--config` is given. Model weights are reloaded with `POST /models/{name}/reload`.

## Features

- **Model management** — pull, list, and run vision models (detection, depth, segmentation, pose, OCR, faces, classification, embeddings)
- **REST & WebSocket API** — FastAPI server with `/predict`, `/v1/*`, and streaming WebSocket endpoints; the [openeye.sh dashboard](https://openeye.sh/dashboard) can connect to it
- **Hosted API client** — `openeye api` for `https://openeye.sh/v1`
- **MCP server** — `openeye-mcp` (stdio) for MCP-capable agents, 22 tools: run models on image paths, URLs or base64 (optionally returning an annotated PNG), screenshots and camera frames, recall agent memory, start/list/stop servers, and the hosted `openeye_api_*` tools (detect, describe, depth, segment, OCR, embed, models, usage); run it without installing via `uvx --from "openeye-sh[mcp]" openeye-mcp`
- **Live perception** — real-time camera inference with VLM reasoning
- **Fleet management** — `openeye fleet` client and device agent for the self-hosted fleet control plane
- **Agentic loop** — continuous perception + reasoning + planning pipeline
- **Safety guardian** — configurable safety zone monitoring for robotics
- **Rules engine** — YAML triggers and actions for `openeye watch`
- **Local VLMs** — Ollama, llama.cpp and MLX for fully offline reasoning
- **Privacy redaction** — governance policy that blurs faces and license plates in outgoing frames

## Links

- [Homepage](https://openeye.sh)
- [Documentation](https://openeye.sh/docs)
- [Repository](https://github.com/aw3-technology/openeye.sh)
