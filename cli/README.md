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

Other extras: `sam`, `rfdetr`, `smolvla`, `onnx`, `onnx-gpu`, `tensorrt`, `onnx-directml` (Windows), `quantize`, `coreml` (macOS), `vlm`, `cloud`. Requires Python 3.12+. Quote the brackets in zsh/fish.

## Quick Start

```bash
# List available models
openeye list

# Pull a model
openeye pull yolov8

# Run inference on an image
openeye run yolov8 image.jpg

# Start the API server
openeye serve yolov8

# Live camera stream with detection
openeye watch --models yolov8

# Full command reference (add --json for machine-readable output)
openeye docs
```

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
| `OPENEYE_DEVICE` | `auto` (cuda > mps > cpu) | model inference (`run --device` sets it) |
| `OPENEYE_OFFLINE` | — | `1`: never use the network for models (`--offline`) |
| `CORS_ORIGINS` | openeye.sh + localhost dev ports | `openeye serve` allowed origins |
| `OPENROUTER_API_KEY` / `NEBIUS_API_KEY` | — | VLM features of `openeye serve` and `vlm-demo` |

## Features

- **Model management** — pull, list, and run vision models (YOLO, depth, grounding, SAM, RF-DETR)
- **REST & WebSocket API** — FastAPI server with `/predict`, `/v1/*`, and streaming WebSocket endpoints; the [openeye.sh dashboard](https://openeye.sh/dashboard) can connect to it
- **Hosted API client** — `openeye api` for `https://openeye.sh/v1`
- **MCP server** — `openeye-mcp` (stdio) for MCP-capable agents; run it without installing via `uvx --from "openeye-sh[mcp]" openeye-mcp`
- **Live perception** — real-time camera inference with VLM reasoning
- **Fleet management** — `openeye fleet` client and device agent for the self-hosted fleet control plane
- **Agentic loop** — continuous perception + reasoning + planning pipeline
- **Safety guardian** — configurable safety zone monitoring for robotics

## Links

- [Homepage](https://openeye.sh)
- [Documentation](https://openeye.sh/docs)
- [Repository](https://github.com/aw3-technology/openeye.sh)
