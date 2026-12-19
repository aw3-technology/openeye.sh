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

Other extras: `sam`, `rfdetr`, `smolvla`, `onnx`, `onnx-gpu`, `tensorrt`, `vlm`, `cloud`. Requires Python 3.12+. Quote the brackets in zsh/fish.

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

## Features

- **Model management** — pull, list, and run vision models (YOLO, depth, grounding, SAM, RF-DETR)
- **REST & WebSocket API** — FastAPI server with `/predict`, `/v1/*`, and streaming WebSocket endpoints; the [openeye.sh dashboard](https://openeye.sh/dashboard) can connect to it
- **Hosted API client** — `openeye api` for `https://openeye.sh/v1`
- **MCP server** — `openeye-mcp` (stdio) for MCP-capable agents; run it without installing via `uvx --from "openeye-sh[mcp]" openeye-mcp`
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
