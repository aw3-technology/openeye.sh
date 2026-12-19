---
title: Server Utilities, Demos & Docs
---

### Talk to a running server

These call a running openeye serve at OPENEYE_SERVER_URL (default http://localhost:8000); each takes --server, -s <url>.

| Command | Description |
|---------|-------------|
| openeye health | Server health and inference queue status |
| openeye nebius-stats | Nebius VLM usage statistics (GET /nebius/stats) |
| openeye server-config-get | Print the server's runtime config (GET /config) |
| openeye server-config-set KEY VALUE | Update one runtime config value (VALUE is parsed as JSON when possible; the rest of the config is kept) |

```bash
openeye health
openeye server-config-set vlm_model qwen/qwen3.5-9b
```

### openeye doctor

Checks the local setup: Python version, installed extras, GPU (CUDA / MPS / DirectML), camera, downloaded models (sha256), whether the serve port is free, OPENEYE_API_KEY, and the MCP setup.

```bash
openeye doctor
openeye doctor --online --json
```

| Flag | Description |
|------|-------------|
| --json | Print results as JSON |
| --online | Also verify OPENEYE_API_KEY against the hosted API and check PyPI for updates |
| --quick | Skip model checksum verification |
| --camera | Open camera 0 to test access (turns its light on) |
| --port <n> | Port to check for openeye serve (default 8000) |

### openeye govern

Visual governance: policies, presets, and the audit trail. With --server they act on a running server's /governance API. Without --server they use the governance package bundled in the PyPI wheel (backend/src in a repo checkout); load only validates a preset or file, and enable/disable have no loaded policies to act on, so use --server for those. Policy names are the instance names from the loaded config.

| Command | Description |
|---------|-------------|
| govern status [--server] | Current governance status |
| govern ls | List available policies (built-in and plugins) |
| govern enable NAME [--server] | Enable a policy |
| govern disable NAME [--server] | Disable a policy |
| govern presets | List presets |
| govern load TARGET [--server] | Load a preset or a custom YAML config |
| govern validate FILE | Validate a YAML governance config |
| govern audit [--server] [--limit, -n 20] | Recent audit trail |
| govern violations [--server] [--limit, -n 20] | Violations from the audit trail |
| govern init [--domain, -d robotics] [--output, -o governance.yaml] | Write a starter config (domains: robotics, desktop_agent, universal) |

See Governance API for the HTTP routes.

### openeye mlops

Model lifecycle commands: registry and versions, promotion gates (promote, approve-promotion, reject-promotion), A/B tests and shadow mode, retraining pipelines, batch inference, feedback and annotations, export (ONNX, TensorRT, CoreML), lineage, evaluation, benchmarks, and validation tests. State is kept in YAML files under ~/.openeye/. Run openeye mlops --help or openeye docs for every subcommand and flag; MLOps API documents the matching HTTP routes on openeye serve.

#### Feedback loop

```bash
openeye mlops loop yolov8 --dry-run
openeye mlops loop yolov8 --epochs 20 --min-improvement 0.01 --min-score 0.5
```

Exports the feedback and annotations collected for a model to a YOLO dataset, trains a candidate (ultralytics, or your own --train-cmd with {data} {weights} {out} {epochs} {model} placeholders), evaluates it against the current model, and promotes it only if it beats the current score by --min-improvement and reaches --min-score. --dry-run prints the plan and writes nothing. A loop_report.json is written to the run directory.

#### Auto-labeling

```bash
openeye pull grounding-dino
openeye mlops autolabel ./images --prompt "mug, laptop" --out dataset/ --review
```

Labels a folder of images with Grounding DINO (optionally tightened with SAM 2 via --sam) and writes a YOLO dataset: images/ and labels/ train/val splits plus data.yaml. --review writes review.html, a contact sheet of every image with its boxes, to check before training.

### openeye rules

YAML rules that fire actions when detections match, for openeye watch.

```yaml
rules:
  - name: person_at_door
    when:
      class: person
      min_confidence: 0.5
      zone: {x: 0.6, y: 0.0, w: 0.4, h: 1.0}
      count: ">=1"
      for: 2s
    cooldown: 5m
    actions:
      - type: slack
        webhook_url: https://hooks.slack.com/services/...
        text: "{count} person at the door ({ts})"
      - type: mqtt
        host: localhost
        topic: openeye/alerts
```

```bash
openeye rules validate rules.yaml
openeye rules test rules.yaml --events sample.jsonl
openeye watch --models yolov8 --rules rules.yaml
```

Conditions: class (one or a list), min_confidence, zone (polygon or x/y/w/h, normalised), count (">=2", "<1", "2-4"), for (must hold this long), debounce, time (after, before, days). Actions: log, webhook, slack, mqtt (pip install "openeye-sh[mqtt]"), and shell. Shell actions run an argument list without a shell and only when you pass --allow-shell. cooldown limits how often a rule fires. rules test replays a JSONL file of {ts, objects} lines and prints what would fire; add --execute to really run the actions.

### Connectors

openeye_ai.connectors has an MQTT publisher (MQTTConnector, pip install "openeye-sh[mqtt]") and a ROS 2 bridge (ROS2DetectionBridge) that publishes vision_msgs/Detection2DArray. The ROS 2 bridge needs rclpy and vision_msgs from a sourced ROS 2 install; without them it raises a clear error, or runs in dry-run mode for testing.

### Visual redaction

```bash
openeye govern redact photo.jpg -o photo.redacted.jpg
openeye govern redact photo.jpg --config governance.yaml --detections dets.json
openeye govern fetch-face-model
```

A visual_redaction governance policy blurs faces and license plates before frames leave the device. Without --config, govern redact uses the privacy_redaction preset; --detections supplies a JSON file of detections for the person-head and vehicle-plate rules. fetch-face-model downloads the OpenCV YuNet face model (~230 KB). See Governance API for the YAML.

### Demos

| Command | Description |
|---------|-------------|
| openeye g1-demo | Unitree G1 Safety Guardian demo |
| openeye vlm-demo | Send an image to a VLM via OpenRouter (needs OPENROUTER_API_KEY) |

g1-demo options: --transport (webcam, usb, rtsp, sdk, auto; default webcam), --host (G1 IP, default 192.168.123.161), --camera, -c (default 0), --control-mode (sdk, http, dry_run; default dry_run), --model, -m (default yolov8), --danger-m (0.5), --caution-m (1.5), --clear-duration (2.0 s), --max-fps (15), --video, -v, --demo.

```bash
openeye g1-demo --control-mode dry_run --demo
```

vlm-demo options: --image (default src/assets/demo/scene-warehouse.jpg, relative to a repo checkout), --model, -m (default nvidia/nemotron-3.5-super-vl:free; google/gemma-4-31b-it:free is also free, qwen/qwen3-vl-235b-a22b-instruct is paid), --prompt, -p, --all-models (run those three models side by side).

### openeye docs

Prints the full CLI reference. Add --json, -j for AI agents: {"reference": "...", "commands": [...]}, where commands has one record per command (command, group, usage, help, arguments, options).

```bash
openeye docs --json | jq -r .reference
```
