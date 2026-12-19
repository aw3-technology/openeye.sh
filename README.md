# OpenEye CLI

**Open-source computer vision CLI and MCP server: open-source eyes for the agent era.**

[![PyPI](https://img.shields.io/pypi/v/openeye-sh)](https://pypi.org/project/openeye-sh/)
[![Downloads](https://img.shields.io/pypi/dm/openeye-sh)](https://pypistats.org/packages/openeye-sh)
[![Python](https://img.shields.io/pypi/pyversions/openeye-sh)](https://pypi.org/project/openeye-sh/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![MCP Registry](https://img.shields.io/badge/MCP_Registry-io.github.aw3--technology%2Fopeneye-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.aw3-technology/openeye)
[![GitHub stars](https://img.shields.io/github/stars/aw3-technology/openeye.sh?style=social)](https://github.com/aw3-technology/openeye.sh/stargazers)

[Website](https://openeye.sh) · [Docs](https://openeye.sh/docs) · [Models](https://openeye.sh/models) · [Blog](https://openeye.sh/blog) · [PyPI](https://pypi.org/project/openeye-sh/)

Guides: [Computer vision CLI](https://openeye.sh/computer-vision-cli) · [MCP server for vision](https://openeye.sh/mcp-server-for-vision) · [Object detection API](https://openeye.sh/object-detection-api) · [OpenEye vs Ollama, Roboflow Inference & Ultralytics](https://openeye.sh/compare)

The OpenEye CLI (`openeye-sh`) is an open-source computer vision CLI that runs YOLO, SAM 2, Depth Anything and Grounding DINO locally and exposes them to AI agents over MCP and a REST API. Pull, run, and serve vision models from your terminal and get structured JSON back. (Not affiliated with OpenEye security cameras at openeye.net or OpenEye Scientific.)

## Features

- **Object Detection** — YOLOv8, YOLO26, Grounding DINO, RF-DETR, and custom adapters
- **Depth Estimation** — Monocular depth via Depth Anything V2
- **Segmentation** — SAM2 segment anything; Grounded SAM 2 for text-prompted masks
- **Pose, OCR, faces, classification, embeddings** — YOLO26 pose and classify, RapidOCR, YuNet face detection with blurring, CLIP embeddings with zero-shot labels
- **Scene Understanding** — Spatial relationships, scene graphs, natural language queries
- **VLM Reasoning** — Vision-language model integration (Nebius, OpenRouter)
- **Agentic Loop** — Continuous perception → reasoning → planning pipeline
- **Safety Monitoring** — Zone-based awareness with real-time human detection and robot halt
- **CLI-Native** — Every capability accessible from the terminal
- **REST + WebSocket + gRPC** — Serve one or several models over HTTP with a single command: async jobs, RTSP/HTTP stream ingest, API-key auth, dynamic batching, Prometheus metrics, hot config reload
- **Video and batch input** — `openeye run` takes images, directories, globs, URLs or video, with tracking, zones/lines, tiling and exports to COCO, YOLO, VOC, CSV, GeoJSON
- **Bring your own weights and air-gapped installs** — `openeye pull ./best.pt --as mymodel`, `hf:` sources, `openeye pack` / `unpack`, `--offline`
- **Fleet Management** — Register, deploy, and monitor edge devices at scale
- **MLOps** — Model registry, versioning, A/B testing, batch inference
- **Governance** — Policy enforcement, audit logging, safety rule management
- **Hosted API** — `https://openeye.sh/v1` for detection and scene description without running anything locally, plus depth, segmentation, OCR, embeddings and batch calls where the deployment has them configured (pay per call in credits)
- **Web Dashboard** — [openeye.sh/dashboard](https://openeye.sh/dashboard): API keys, credits, history, fleet management, and — connected to your own `openeye serve` — inference, live streams, and more

## Quick Install

```bash
pipx install openeye-sh
```

With YOLO support:

```bash
pipx install "openeye-sh[yolo]"
```

## Quick Start

```bash
# Pull a model
openeye pull yolov8

# Run inference on an image
openeye run yolov8 photo.jpg

# A video, with tracking and an annotated MP4
openeye run yolov8 clip.mp4 --track --visualize

# Chain models: text prompt -> boxes -> masks
openeye run grounding-dino+sam2 photo.jpg -p "cup"

# Start the server with REST API, WebSocket, and browser dashboard
openeye serve yolov8

# Live camera feed with real-time detections
openeye watch --models yolov8

# Live camera feed with safety monitoring
openeye watch --models yolov8 --safety
```

## Give Your AI Agent Eyes (MCP)

OpenEye ships an MCP server, so Claude, Cursor, or any MCP client can pull models and run detection, depth, and segmentation on your machine:

```bash
pipx install "openeye-sh[mcp]"
claude mcp add openeye -- openeye-mcp
```

Then ask: *"Run yolov8 on ~/Pictures/desk.jpg and tell me what's on my desk."* Setup for Claude Desktop, Cursor, VS Code and Windsurf: [MCP server for vision](https://openeye.sh/mcp-server-for-vision) and [docs/claude-skill](https://openeye.sh/docs/claude-skill).

What the local server can do:

- **22 tools.** Local: `openeye_list`, `openeye_pull`, `openeye_run`, `openeye_bench`, `openeye_remove`, `openeye_serve`, `openeye_servers`, `openeye_stop`, `openeye_health`, `openeye_nebius_stats`, `openeye_screenshot_detect`, `openeye_camera_snapshot`, `openeye_recall`, `openeye_memory_stats`. Hosted (need `OPENEYE_API_KEY`, cost credits): `openeye_api_detect`, `openeye_api_describe`, `openeye_api_depth`, `openeye_api_segment`, `openeye_api_ocr`, `openeye_api_embed`, `openeye_api_models` (free), `openeye_api_usage`.
- **Images in and out.** `openeye_run` and the `openeye_api_*` image tools take `image_path`, `image_url` (public http/https only) or `image_base64`. Pass `annotate: true` and the tool also returns a PNG with the boxes or masks drawn, so the agent can see what the model saw.
- **Look at the screen or a camera.** `openeye_screenshot_detect` captures the screen or a region and runs a model on it (`pip install "openeye-sh[screen]"` for the fastest capture; macOS needs Screen Recording permission). `openeye_camera_snapshot` grabs one frame from a webcam index or an RTSP/HTTP stream (`[camera]` extra).
- **Recall.** `openeye_recall` answers questions like "when was the red mug last seen?" (or keyword searches) over what `openeye agent` has stored in its local SQLite memory; `openeye_memory_stats` summarises it.
- **Servers.** `openeye_serve` starts a server, `openeye_servers` lists the ones it started with their health, and `openeye_stop` stops one by port. Only servers that `openeye_serve` started are ever stopped.
- **Progress.** `openeye_pull` and `openeye_bench` send progress notifications while they run.

Something not working? `openeye doctor` checks Python, extras, GPU, camera access, downloaded models, port 8000, your API key (`--online`) and the MCP config, and prints the command that fixes each problem.

No install needed for the hosted tools: connect any remote-capable MCP client to `https://openeye.sh/mcp` with your API key. It serves the eight `openeye_api_*` tools (images as `image_url` or `image_base64`) and lists only those whose model is available on the deployment.

```bash
claude mcp add --transport http openeye https://openeye.sh/mcp --header "Authorization: Bearer oe_your_key_here"
```

### Try it on Glama

[![OpenEye MCP server](https://glama.ai/mcp/servers/aw3-technology/openeye.sh/badge)](https://glama.ai/mcp/servers/aw3-technology/openeye.sh)

On [Glama](https://glama.ai/mcp/servers/aw3-technology/openeye.sh) you can browse the server's tools, check its quality score and test it in the [MCP Inspector](https://glama.ai/mcp/inspector) before installing.

## Hosted API Quick Start

No GPU or local install needed for detection:

1. Sign in at [openeye.sh](https://openeye.sh/login) (email/password, Google, Microsoft, Apple, GitHub or 1Profile).
2. Create a key in **Dashboard → Settings → API Keys** (keys start with `oe_` and are shown once).
3. Buy credits in **Dashboard → Settings → Credits**.
4. Call the API:

```bash
curl -X POST https://openeye.sh/v1/detect \
  -H "Authorization: Bearer oe_your_key_here" \
  -F "file=@photo.jpg"

# or with the CLI
export OPENEYE_API_KEY=oe_your_key_here
openeye api detect photo.jpg
openeye api usage
```

| Endpoint | Status | Credits |
|----------|--------|---------|
| `POST /v1/detect` | Live (RF-DETR Nano by default, Apache 2.0; `model` picks a larger RF-DETR size when listed available) | 1 |
| `POST /v1/detect` with `prompt` | Open-vocabulary (OWLv2) detection, when listed available | 3 |
| `POST /v1/describe` | Live (Qwen2.5-VL scene description, optional `prompt`) | 3 |
| `POST /v1/depth` | Depth Anything V2: stats + PNG depth map, when listed available | 2 |
| `POST /v1/segment` | SAM 2, box/point prompts or segment-everything, when listed available | 4 |
| `POST /v1/ocr` | RapidOCR text + line boxes, when listed available | 2 |
| `POST /v1/embed` | CLIP image and text embeddings, when listed available | 1 per input |
| `POST /v1/batch` | Live: up to 32 images in one call, per-item results | 20% off per image |
| `POST /v1/uploads` | Presigned upload for images over 4 MB; answers `503` until uploads are enabled | free |
| `GET /v1/models`, `GET /v1/usage` | Live (usage broken down per API key and per endpoint) | free |

"When listed available" means `GET /v1/models` shows the model with `"available": true`; until then the endpoint answers `503` and charges nothing.

Images go in as multipart `file` (under 4 MB), JSON `image_base64` (under 4 MB), JSON `image_url` (public URL, up to 20 MB; private addresses are refused), or an `upload_id` from `POST /v1/uploads` (up to 20 MB). Send an `Idempotency-Key` header on any billed call to retry it safely: within 24 hours the first response is replayed and you're charged once.

Typed clients live in this repo (not published yet; install from the path): Python `openeye-client` (`pip install ./sdk/python`, sync + async) and TypeScript `@openeye/client` (`npm install ./sdk/typescript`, ESM, fetch-based).

The hosted API has no WebSocket streaming; for streaming, run `openeye serve`. See the [docs](https://openeye.sh/docs) for details.

## Use the Dashboard with a Local Server

`openeye serve` allows requests from `https://openeye.sh` by default, so the hosted dashboard can drive a server on your machine:

```bash
openeye serve yolov8          # http://localhost:8000
```

Open [openeye.sh/dashboard](https://openeye.sh/dashboard), click **Server** on the Overview page (the "OpenEye Server URL" dialog), and enter `http://localhost:8000`. If you started the server with `--api-key`, enter the same key in the dialog's API key field (it is stored only in that browser). Inference, Live, Scene Graph, Metrics, Benchmark, Config, Governance, MLOps, and the live agent loop then run against your server. If your browser blocks the connection from an HTTPS page to `localhost`, serve OpenEye over HTTPS instead.

## Interactive CLI Demo

An interactive walkthrough that runs real OpenEye commands against sample images. Great for evaluating the tool, onboarding, or live presentations.

### Prerequisites

- **Python 3.12+**
- **jq** (optional, for JSON pipeline steps — `brew install jq`)
- **curl** (for the API server step)

### Setup

```bash
# Install the CLI with YOLO and camera support
pipx install -e "./cli[yolo,camera]"

# Pull the YOLOv8 model (6 MB)
openeye pull yolov8
```

### Run the Demo

```bash
./demo.sh
```

`demo.sh` is a bash script: run it on macOS, Linux, WSL, or Git Bash on Windows. It uses `openeye` from your `PATH` (pipx), falling back to `./.venv` or `cli/.venv`. In plain PowerShell or cmd, run the same steps yourself:

```bash
openeye list
openeye pull yolov8
openeye run yolov8 src/assets/demo/scene-warehouse.jpg --pretty
openeye run yolov8 src/assets/demo/scene-warehouse.jpg --visualize
openeye bench yolov8 --warmup 2 --runs 5
openeye serve yolov8 --port 8111
```

The demo is interactive — press **Enter** to advance between steps. Each step shows the command being run and its live output.

### What the Demo Covers

| Step | Command | What it demonstrates |
|------|---------|----------------------|
| 1 | `openeye list` | Browse the model registry (13 vision models) |
| 2 | `openeye pull yolov8` | Download a model — like `ollama pull` |
| 3 | `openeye run yolov8 scene-warehouse.jpg --pretty` | Object detection with structured JSON output |
| 4 | `openeye run yolov8 scene-kitchen.jpg --pretty` | Detection on a different scene (apple, cup, donut) |
| 5 | `openeye run ... --visualize` | Save an annotated image with bounding boxes |
| 6 | `openeye run ... \| jq` | Unix pipeline composability — pipe JSON to jq |
| 7 | `openeye bench yolov8` | Benchmark inference speed (latency, FPS, P95) |
| 8 | `openeye serve yolov8` | Launch a REST API server and query it with curl |
| 9 | Batch loop | Process all 4 demo images and summarize results |

### Demo Images

Four sample images are included in `src/assets/demo/`:

| Image | Scene | Typical detections |
|-------|-------|--------------------|
| `scene-warehouse.jpg` | Warehouse with people and vehicles | person, truck, tv |
| `scene-kitchen.jpg` | Kitchen countertop | apple, cup, donut, bottle |
| `scene-workshop.jpg` | Workshop environment | person, dining table, remote, knife |
| `safety-workspace.jpg` | Safety-critical workspace | (used for safety guardian demos) |

### Output

Annotated images are saved to `demo_output/`. The API server step temporarily runs on port 8111 and shuts down automatically.

### Beyond the Demo

Commands not covered in the scripted demo that you can try interactively:

```bash
# Live webcam detection with terminal overlay
openeye watch --models yolov8

# Safety Guardian — zone-based human proximity alerts
openeye watch --models yolov8 --safety --danger-m 0.5 --caution-m 1.5

# Unitree G1 robot safety demo (dry-run, no robot needed)
openeye g1-demo --control-mode dry_run --demo

# Agentic perception loop — perceive, reason, act
openeye agent run

# Edge device fleet management
openeye fleet ls

# Open-vocabulary detection with text prompts (requires grounding-dino)
openeye pull grounding-dino
openeye run grounding-dino photo.jpg --prompt "person. hard hat. forklift."
```

## Project Structure

```
openeye.sh/
├── cli/              # openeye-sh CLI & inference server (Python)
├── backend/          # Perception engine runtime (Python)
├── src/              # React web frontend (TypeScript)
├── api/              # Vercel functions (auth, data, credits, /v1 API)
├── db/               # Postgres schema
└── docs/             # MkDocs documentation site
```

| Package | Description | Language |
|---------|-------------|----------|
| `cli/` | CLI tool & FastAPI inference server (port 8000), MCP server (`openeye-mcp`) | Python |
| `backend/` | Perception pipeline, self-hosted fleet control plane (port 8001), governance engine | Python |
| `src/` | Website and dashboard at openeye.sh | TypeScript/React |
| `api/` | Vercel functions: Better Auth (`/api/auth`), dashboard data (`/api/data`), credits proxy (`/api/cred`), hosted inference API (`/v1`) | TypeScript |
| `db/` | Postgres schema (`schema.sql`) shared by the website and the fleet control plane | SQL |

## Tech Stack

**CLI & Backend**: Python, Typer, Rich, FastAPI, Uvicorn, Pydantic

**Frontend**: React, TypeScript, Vite, Tailwind CSS, shadcn/ui, TanStack Query

**Website & API**: Vercel (static SPA + functions in `api/`), Neon Postgres, Vercel Blob (avatars)

**Auth**: Better Auth — email/password and "Continue with 1Profile"; Google/Apple sign-in when their OAuth credentials are configured

**Credits**: [Cred](https://cred.diy), proxied through `/api/cred`. With `ELECTRUM_ENABLED=true`, cred.diy pays calls OpenEye's own credits can't cover in Electrum, the credit shared across AW3 apps (`shared_fallback`, `api/_lib/electrum.ts`) as a fallback only (Electrum is sold on ZeusMCP; OpenEye sells only its own packs and grants no Electrum)

**AI/ML**: Ultralytics (YOLO), Transformers, ONNX Runtime, TensorRT, LangChain

## Development

### Frontend

```bash
npm install
npm run dev          # Vite only, http://localhost:8080 (no api/ functions)
```

To run the `api/` functions too (sign-in, dashboard data, credits, `/v1`), use the Vercel CLI:

```bash
vercel env pull .env.local   # DATABASE_URL, BETTER_AUTH_SECRET, ... (see .env.example)
npm run db:migrate           # apply db/schema.sql to that database
vercel dev
```

Without the server functions you can still use **Explore the demo dashboard** on the login page.

### CLI

```bash
cd cli
pip install -e ".[all]" --group dev
```

### Backend

```bash
cd backend
pip install -e . --group dev
```

The fleet control plane in `backend/src/fleet` is self-hosted: point `DATABASE_URL` at a Postgres database (Neon works) with `db/schema.sql` applied. See `backend/.env.example`.

## Documentation

- [openeye.sh/docs](https://openeye.sh/docs) — the main docs (source: `src/data/docs/`)
- `docs/` — MkDocs Material site with longer guides and tutorials

## License

See [LICENSE](LICENSE) for details.
