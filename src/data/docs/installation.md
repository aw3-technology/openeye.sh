---
title: Installation
description: Install the OpenEye computer vision CLI with pipx install openeye-sh, add model extras (YOLO, depth, SAM 2, Grounding DINO) and check the setup.
---

There are two ways to use OpenEye:

- Hosted API — send images to https://openeye.sh/v1 with an API key. Nothing to install. See "Path B: Hosted API" in the Quickstart and the Hosted API section.
- Self-hosted CLI — install openeye-sh and run models on your own machine, free. The rest of this page covers that.

### Requirements

- Python 3.12 or later
- pipx (recommended): https://pipx.pypa.io/

### Install from PyPI

```bash
pipx install openeye-sh
```

This installs two commands: openeye (the CLI) and openeye-mcp (an MCP server over stdio with 22 tools for agents; needs the mcp extra, or run it without installing via uvx --from "openeye-sh[mcp]" openeye-mcp). There is also a hosted MCP server at https://openeye.sh/mcp.

### Optional Dependencies

Install extras for specific model backends. Quote the brackets in zsh and fish.

```bash
# YOLO detection, pose and classification (yolov8, yolo26, yolo26-pose, yolo26-cls)
pipx install "openeye-sh[yolo]"

# Depth estimation (depth-anything)
pipx install "openeye-sh[depth]"

# Grounding DINO (open-vocabulary detection)
pipx install "openeye-sh[grounding]"

# YOLO + depth + grounding + VLM client + gRPC + OpenCV
pipx install "openeye-sh[all]"

# Camera support (OpenCV)
pipx install "openeye-sh[camera]"

# MCP server for agents (openeye-mcp)
pipx install "openeye-sh[mcp]"
```

| Extra | Adds |
|-------|------|
| yolo | Ultralytics 8.4+ (yolov8, yolo26, yolo26-pose, yolo26-cls) |
| depth | Transformers + torch (Depth Anything V2) |
| grounding | Transformers + torch (Grounding DINO) |
| grounded-sam | Transformers 4.56+ + torch (grounded-sam2) |
| sam | SAM 2 |
| rfdetr | RF-DETR |
| ocr | RapidOCR + ONNX Runtime (rapidocr) |
| face | OpenCV (yunet face detection) |
| embedding | Transformers + torch (clip) |
| smolvla | LeRobot (SmolVLA) |
| onnx, onnx-gpu, onnx-directml | ONNX Runtime (CPU, CUDA, or DirectML on Windows) |
| quantize | ONNX tools for int8/fp16 variants (pull --variant int8) |
| coreml | coremltools (--backend coreml, macOS only) |
| tensorrt | TensorRT + ONNX Runtime GPU |
| vlm | OpenAI-compatible client for VLM providers |
| grpc | gRPC server (serve --grpc-port) |
| cloud | boto3 + google-cloud-storage (s3:// and gs:// datasets) |
| camera | OpenCV |
| screen | mss (MCP screenshot tool) |
| mqtt | paho-mqtt (MQTT connector and rule actions) |
| mcp | MCP server (openeye-mcp) |
| all | yolo, depth, grounding, vlm, grpc, and OpenCV |

To add an extra to an existing pipx install, reinstall with --force:

```bash
pipx install "openeye-sh[depth]" --force
```

### Platform Notes

- macOS — MPS (Apple Silicon GPU) is supported for YOLO and Depth Anything; --backend coreml exports Ultralytics models to Core ML
- Linux — CUDA is supported when torch is installed with CUDA
- Windows — onnx-directml uses AMD/Intel/NVIDIA GPUs for ONNX models
- CPU — All models work on CPU (slower)

Pick the device with --device (auto, cpu, cuda, cuda:N, mps) or OPENEYE_DEVICE; auto prefers cuda, then mps, then cpu.

### Verify Installation

```bash
openeye --version
openeye doctor
openeye list
```

openeye doctor checks Python, extras, GPU, camera, downloaded models (checksums), the serve port, OPENEYE_API_KEY and MCP setup; add --online to also verify the API key and check PyPI for updates, or --json for scripts.

openeye docs prints the full command reference; openeye docs --json gives a machine-readable version for agents.

### Where files go

Models, config, agent memory and MLOps state live in ~/.openeye/. Set OPENEYE_HOME to use another directory. Use --offline (or OPENEYE_OFFLINE=1) to make sure nothing touches the network, and openeye pack / unpack to move models to an air-gapped machine.

### Development Install

```bash
git clone https://github.com/aw3-technology/openeye.sh.git
cd openeye.sh/cli
pip install -e ".[all]" --group dev
```
