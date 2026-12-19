# OpenEye CLI Reference

Built with Typer. Package `openeye-sh` 0.3.2 (Python >= 3.12). Entry points in `cli/pyproject.toml`:

- `openeye = "openeye_ai.cli:app"`
- `openeye-mcp = "openeye_ai.mcp.server:main"`

`cli/openeye_ai/cli.py` only registers commands; implementations live in `cli/openeye_ai/commands/`. The signatures below were generated from the Typer app — when in doubt, run `openeye <cmd> --help` or `openeye docs --json`.

Notation: `ARG` required, `ARG?` optional, `--opt=default`.

## Top-Level Commands

| Command | Arguments / options | Purpose |
|---|---|---|
| `openeye list` | `--json` | Available and downloaded models |
| `openeye pull` | `MODEL?` `--all` `--variant` `--quantized` `--force` `--as` `--task` `--offline` | Download weights to `~/.openeye/models/` (interactive picker if no model). `MODEL` may be `./best.pt` / `./model.onnx` / `hf:org/repo[:file]` with `--as NAME` to import your own weights; `--variant int8\|fp16` builds a quantized copy of an ONNX model locally |
| `openeye models info` | `MODEL` `--json` | License, task, input size, classes, size, sha256, required extra, hardware hints, benchmarks, variants, install path |
| `openeye pack` | `MODELS...` `-o/--output` `--no-variants` | Bundle downloaded models + sha256 manifest into a .tar/.tar.gz |
| `openeye unpack` | `BUNDLE` `--force` | Verify every file's sha256, then install (no network) |
| `openeye remove` | `MODEL` | Delete downloaded weights (imported models are also unregistered) |
| `openeye add-model` | `KEY` `--name` `--task` `--adapter` `--hf-repo` `--filename` `--size-mb` `--description` | Add a registry entry |
| `openeye register-adapter` | `KEY ADAPTER_PATH` `--name` `--task` `--description` | Register a custom adapter file and add it to the registry |
| `openeye update-registry` | | Merge the remote registry |
| `openeye run` | `MODEL IMAGE?` `-p/--prompt` `--pretty` `-o/--output` `--visualize` `-b/--backend` (`onnx`, `tensorrt`, `coreml`) `--variant` `-c/--confidence` `-f/--format` (`json`, `jsonl`, `coco`, `yolo`, `voc`, `csv`, `geojson`) `--resume` `--tile` `--overlap=0.2` `--classes` `--iou` `--max-det` `--min-area` `--device` (auto/cpu/cuda/cuda:N/mps; env `OPENEYE_DEVICE`); video only: `--stride=1` `--start` `--end` `--track` `--zone NAME:x1,y1,...` (repeatable) `--line NAME:x1,y1,x2,y2` (repeatable) `--zones-file` `--events` | Inference on an image, directory, glob, URL, base64, stdin (`-`) or video → PredictionResult JSON. `MODEL` may chain, e.g. `grounding-dino+sam2` |
| `openeye bench` | `MODEL` `--variant` `--warmup=3` `--runs=10` `--width=640` `--height=480` | Latency benchmark |
| `openeye serve` | `MODEL[,MODEL...]` `--host=127.0.0.1` `--port=8000` `--demo` `--vlm-model` `--vlm-provider` (nebius, openrouter, or local ollama / llamacpp / mlx) `--cortex-llm` `--max-loaded` `--max-batch=1` `--batch-window-ms=5` `--api-key` (env `OPENEYE_SERVER_API_KEY`) `--job-workers=2` `--webhook-secret` `--webhook-allow-private` `--source` (repeatable) `--source-fps` `--grpc-port` `--config` | Local FastAPI server (REST, `/v1`, `/models`, `/jobs`, `/streams`, WebSockets, gRPC, browser dashboard at `/`) |
| `openeye watch` | `-m/--models=yolov8` `-c/--camera=0` `-v/--video` `-s/--safety` `--danger-m=0.5` `--caution-m=1.5` `--demo` `--track` `--zone` (repeatable) `--line` (repeatable) `--zones-file` `--events` `--json` `--rules` `--allow-shell` | Live camera/video feed in the terminal (needs `[camera]`) |
| `openeye g1-demo` | `--transport=webcam` `--host=192.168.123.161` `-c/--camera=0` `--control-mode=dry_run` `-m/--model=yolov8` `--danger-m` `--caution-m` `--clear-duration=2.0` `--max-fps=15.0` `-v/--video` `--demo` | Unitree G1 safety guardian demo |
| `openeye vlm-demo` | `--image` `-m/--model=nvidia/nemotron-3.5-super-vl:free` (also free: `google/gemma-4-31b-it:free`; paid: `qwen/qwen3-vl-235b-a22b-instruct`) `-p/--prompt` `--all-models` | VLM demo via OpenRouter (`OPENROUTER_API_KEY`) |
| `openeye health` | `-s/--server` | Health + queue status of a running server |
| `openeye nebius-stats` | `-s/--server` | Nebius VLM usage from a running server |
| `openeye server-config-get` | `-s/--server` | Runtime config of a running server |
| `openeye server-config-set` | `KEY VALUE` `-s/--server` | Update a runtime config value |
| `openeye rules validate` | `FILE` | Check a rules YAML |
| `openeye rules test` | `FILE` `-e/--events` `--execute` `--allow-shell` `--json` | Replay JSONL `{ts, objects}` events through the rules |
| `openeye docs` | `-j/--json` | Full CLI reference for agents and humans |
| `openeye doctor` | `--json` `--online` `--quick` `--camera` `--port=8000` | Check Python, extras, GPU, OpenCV/camera, model cache + checksums, port, `OPENEYE_API_KEY` (verified with `--online`), MCP wiring, stale `openeye` binaries; prints a fix per problem, exits 1 on failures |
| `openeye --version` / `-v` | | Version |
| `openeye --offline ...` | | Never use the network for models (same as `OPENEYE_OFFLINE=1`) |

`--server` defaults to `OPENEYE_SERVER_URL` (`http://localhost:8000`).

Model keys (`cli/openeye_ai/models.yaml`): `yolov8`, `yolo26` (real YOLO26n weights), `yolo26-pose`, `yolo26-cls`, `rfdetr`, `grounding-dino`, `sam2`, `grounded-sam2`, `depth-anything`, `rapidocr`, `yunet`, `clip`, `smolvla`. Imported weights (`openeye pull ./file --as NAME`, `hf:...`) appear under their `--as` name.

## `openeye api` — hosted inference API

Needs `OPENEYE_API_KEY=oe_...`. Base URL: `--server`, else `OPENEYE_API_URL`, else `https://openeye.sh`. Requests go to `<base>/v1/...`, so the same commands work against a local `openeye serve` (`--server http://localhost:8000`) or a self-hosted control plane (`--server http://localhost:8001`).

| Command | Arguments / options | Endpoint |
|---|---|---|
| `openeye api detect` | `IMAGE` `-c/--confidence=0.25` `-m/--model` `--prompt` `-s/--server` `-p/--pretty` | `POST /v1/detect` (1 credit; `--prompt` open-vocabulary, 3) |
| `openeye api segment` | `IMAGE` `--boxes JSON` `--points JSON` `-s/--server` | `POST /v1/segment` (4 credits) |
| `openeye api ocr` | `IMAGE` `-p/--pretty` `-s/--server` | `POST /v1/ocr` (2 credits) |
| `openeye api embed` | `IMAGE?` `-t/--text` (repeatable) `-s/--server` | `POST /v1/embed` (1 credit per input) |
| `openeye api depth` | `IMAGE` `-o/--output` `-s/--server` | `POST /v1/depth` (2 credits; 503 until the hosted depth model is configured, see `api models`) |
| `openeye api describe` | `IMAGE` `-p/--prompt="Describe what you see in this image."` `-s/--server` | `POST /v1/describe` (3 credits) |
| `openeye api models` | `-s/--server` `--json` | `GET /v1/models` (public, no key needed) |
| `openeye api usage` | `-d/--days=30` `-s/--server` | `GET /v1/usage` |

Segment, OCR, embed and prompted detect are gated on the hosted side (503, no charge, until configured; see `api models`). For `/v1/batch` and `/v1/uploads` use the SDKs or curl (see API_REFERENCE.md). Images go through the governance `visual_redaction` policy before upload when one is active.

## `openeye config`

```
openeye config set KEY VALUE     # ~/.openeye/config.yaml
openeye config get KEY
```

## `openeye fleet` — self-hosted fleet control plane

Uses `OPENEYE_FLEET_URL` (default `http://localhost:8001`) and `OPENEYE_TOKEN` (a Better Auth session token). The control plane is not hosted at openeye.sh; run it yourself (see SKILL.md).

| Command | Arguments / options |
|---|---|
| `register` | `NAME` `-t/--type=edge_node` (camera, robot, edge_node, gateway, drone) |
| `ls` | `-s/--status` `-t/--type` |
| `info` | `DEVICE_ID` |
| `restart` | `DEVICE_ID` |
| `decommission` | `DEVICE_ID` `-r/--reason` `--wipe` |
| `tag` | `DEVICE_ID TAGS...` (`key=value`) |
| `config` | `DEVICE_ID CONFIG_JSON` |
| `resources` | `DEVICE_ID` `-n/--limit=20` |
| `batch` | `COMMAND` `-t/--tag` `-p/--payload` |
| `deploy` | `-n/--name` `-m/--model` `-v/--version` `--strategy=canary` (canary, rolling, blue_green, all_at_once) `-g/--group` `--url` |
| `deployments` | `-s/--status` |
| `advance` / `pause-deployment` / `rollback` | `DEPLOYMENT_ID` |
| `ota` | `-u/--url` `-v/--version` `-g/--group` `-d/--devices` `--force` |
| `rollout` | `MODEL_ID` `-v/--version` `--canary` `--step` `--interval` `-g/--group` `-d/--devices` `--url` `--checksum` `-n/--name` `--max-failure-rate` `--max-offline-rate` `--max-cpu-increase` `--max-memory-increase` `--gate NAME<=V` `--max-regression NAME=20%[:higher]` `--baseline NAME=V` `--auto-rollback/--no-auto-rollback` `-w/--watch` `--poll` (gated canary; exit 2 on rollback) |
| `rollout-status` | `DEPLOYMENT_ID` `--evaluate/--no-evaluate` (default runs one gate check, which may advance) |
| `group-create` | `NAME` `-d/--desc` |
| `groups` | |
| `group-add` / `group-remove` | `GROUP_ID DEVICE_ID` |
| `group-members` | `GROUP_ID` |
| `group-scaling` | `GROUP_ID` `--enabled` `--min=1` `--max=10` `--target-cpu=70.0` |
| `maintenance-create` | `-n/--name` `--start` `--end` `-d/--devices` `-g/--group` |
| `maintenance-list` | `--active` |
| `maintenance-update` | `WINDOW_ID` `-n/--name` `--start` `--end` |
| `maintenance-delete` | `WINDOW_ID` |
| `alerts` | `--resolved` |
| `resolve-alert` | `ALERT_ID` |
| `commands` | `-d/--device` `-s/--status` |
| `agent` | `-d/--device-id` `-k/--api-key` (or `OPENEYE_DEVICE_API_KEY`, an `oek_` key) `-s/--server=http://localhost:8001` `--interval=15.0` |

Devices registered in the openeye.sh dashboard get their `oek_` key once at registration; `openeye fleet agent` uses it to heartbeat and pull queued `device_commands`.

## `openeye agent` — agentic perception loop

| Command | Arguments / options |
|---|---|
| `run` | `-m/--model=yolov8` `-g/--goal="monitor the scene"` `--hz=1.0` `--video` `--max-ticks` `--vlm` `--vlm-provider` (nebius, openrouter, or local ollama / llamacpp / mlx; implies `--vlm`) `--vlm-model` |
| `start` | `-g/--goal` `-s/--server` (starts the loop on a running server) |
| `stop` / `status` | `-s/--server` |
| `memory` | `-n/--limit=10` `-s/--server` |
| `recall` | `QUERY` `-n/--limit=5` `--db` `--json` `-s/--server` (local SQLite memory by default; semantic + "last seen" / time-window answers) |

## `openeye govern` — visual governance (safety policies)

| Command | Arguments / options |
|---|---|
| `status` | `-s/--server` |
| `ls` / `presets` | |
| `enable` / `disable` | `NAME` `-s/--server` |
| `load` | `TARGET` `-s/--server` |
| `validate` | `FILE` |
| `audit` / `violations` | `-s/--server` `-n/--limit=20` |
| `init` | `-d/--domain=robotics` `-o/--output=governance.yaml` |
| `redact` | `IMAGE` `-c/--config` `-o/--output` `--detections` (blur faces/plates per a `visual_redaction` policy; default preset `privacy_redaction`) |
| `fetch-face-model` | | Download the YuNet face model for redaction |

`--server` is optional here; without it, commands act on local files.

## `openeye mlops` — model lifecycle

| Area | Commands |
|---|---|
| Registry | `upload FILE -n/--name -k/--key -f/--format -t/--task=detection --author -d/--description --adapter=onnx_generic` · `registry` · `versions MODEL_KEY` |
| Promotion | `promote -m/--model -v/--version --from --to --requester=cli-user --reason` · `approve-promotion -m -v --approver` · `reject-promotion -m -v --approver -r/--reason` |
| A/B and shadow | `create-ab-test --champion --challenger --traffic=50/50 --name -m/--model --max-samples` · `ab-tests MODEL_KEY?` · `complete-ab-test TEST_ID` · `shadow-mode --champion --challenger -m/--model --sample-rate=1.0 --max-samples` · `shadow-status MODEL_KEY?` |
| Retraining | `pipeline-create -n/--name -m/--model --script=train.py -d/--dataset --schedule` · `pipelines -m` · `retrain PIPELINE_NAME --by=manual` · `runs -p/--pipeline -m/--model` · `run-status RUN_ID` |
| Batch | `batch-create -m/--model -i/--input -o/--output -v/--version=latest --batch-size=32 --workers=4 --format=jsonl` |
| Feedback | `feedback --prediction-id --correct --label -m -v --annotator --notes` · `annotate MODEL_KEY VERSION IMAGE --label --type=misclassification --predicted --annotator --notes` · `annotations -m -l/--label --unfed` · `feedback-generate MODEL_KEY OUTPUT` · `feedback-batches -m` |
| Export | `export MODEL_KEY -f/--format -v/--version=latest -o/--output --quantize` · `exports -m` |
| Evaluation | `evaluate MODEL -d/--dataset -v/--version=latest --iou=0.5 -c/--confidence=0.25` · `benchmark MODEL --runs=100 --width=640 --height=480` · `lineage MODEL_KEY VERSION` |
| Loop | `loop MODEL -w/--work-dir --base-dataset --eval-dataset --train-cmd --epochs=10 --metric=mAP --min-improvement --min-score --min-feedback --promote-to=staging --install --version --dry-run` (feedback → dataset → train → evaluate → promote-if-better) |
| Auto-label | `autolabel IMAGES -p/--prompt -o/--out -t/--threshold=0.3 --val=0.2 --sam --seg --keep-empty/--drop-empty --review --force` (Grounding DINO → YOLO dataset + data.yaml) |
| Validation | `validation-create -n/--name -m/--model -d/--dataset -c/--conditions --desc` · `validations -m` · `validation-runs -t/--test -m/--model` · `validate MODEL VERSION TEST_ID` |

## Install Extras

```bash
pipx install openeye-sh                 # core CLI
pipx install "openeye-sh[yolo]"         # YOLOv8 / YOLO26 / yolo26-pose / yolo26-cls (ultralytics>=8.4)
pipx install "openeye-sh[depth]"        # Depth Anything (transformers, torch)
pipx install "openeye-sh[grounding]"    # Grounding DINO
pipx install "openeye-sh[sam]"          # SAM 2
pipx install "openeye-sh[rfdetr]"       # RF-DETR
pipx install "openeye-sh[smolvla]"      # SmolVLA (lerobot)
pipx install "openeye-sh[grounded-sam]" # grounded-sam2 (Grounding DINO + SAM 2.1)
pipx install "openeye-sh[ocr]"          # rapidocr
pipx install "openeye-sh[face]"         # yunet face detection
pipx install "openeye-sh[embedding]"    # clip
pipx install "openeye-sh[onnx]"         # ONNX Runtime   ([onnx-gpu] for GPU)
pipx install "openeye-sh[tensorrt]"     # TensorRT
pipx install "openeye-sh[onnx-directml]" # ONNX on Windows GPUs (DirectML)
pipx install "openeye-sh[quantize]"     # build int8/fp16 variants of ONNX models
pipx install "openeye-sh[coreml]"       # macOS: --backend coreml for YOLO models
pipx install "openeye-sh[camera]"       # OpenCV for watch/live camera
pipx install "openeye-sh[screen]"       # mss for openeye_screenshot_detect (falls back to Pillow / screencapture)
pipx install "openeye-sh[vlm]"          # OpenAI-compatible VLM client
pipx install "openeye-sh[cloud]"        # S3 / GCS
pipx install "openeye-sh[grpc]"         # serve --grpc-port
pipx install "openeye-sh[mqtt]"         # MQTT connector and rule actions
pipx install "openeye-sh[mcp]"          # MCP server (openeye-mcp)
pipx install "openeye-sh[all]"          # yolo + depth + grounding + vlm + grpc + OpenCV (not mcp/onnx/sam/...)
```

## MCP Server (`openeye-mcp`)

Stdio server in `cli/openeye_ai/mcp/server.py`. Local tools shell out to the `openeye` binary found next to the running Python (`cli/openeye_ai/mcp/tools.py`), falling back to `PATH`.

| Tool | Wraps |
|---|---|
| `openeye_list()` | `openeye list` |
| `openeye_pull(model)` | `openeye pull`; sends MCP progress notifications parsed from the download bars |
| `openeye_run(model, image_path \| image_url \| image_base64, prompt?, confidence?, pretty?, annotate?)` | `openeye run` (`image` is an alias of `image_path`); `annotate` adds a PNG with boxes/masks (depth: the depth map) |
| `openeye_serve(model, port=8000)` | `openeye serve` in the background; PID recorded in `~/.openeye/mcp-servers.json` |
| `openeye_servers(check_health=true)` | servers started by `openeye_serve`: PID, port, model, `/health` |
| `openeye_stop(port? \| pid?, any_session=false)` | stops a server `openeye_serve` started (by recorded PID, after checking it is still that process) |
| `openeye_health(port=8000)` | `GET /health` |
| `openeye_bench(model, runs=10)` | `openeye bench`; sends progress notifications |
| `openeye_remove(model)` | `openeye remove` |
| `openeye_nebius_stats(port=8000)` | `openeye nebius-stats` |
| `openeye_screenshot_detect(model="yolov8", region?, display=0, prompt?, confidence?, annotate=true)` | screen capture (mss / Pillow / `screencapture`) → `openeye run`, or `model="api"` for hosted detect, or `model=null` for just the image |
| `openeye_camera_snapshot(source="0", model?, prompt?, confidence?, annotate=true)` | one OpenCV frame from a camera index or rtsp/http(s) URL, optionally → a model |
| `openeye_recall(question?, query, time_range?, significance_min, limit, summarize)` | `question`: natural-language answer via `ObservationMemoryStore.ask` (same as `openeye agent recall`); `query`: keyword `recall`. Reads `$OPENEYE_HOME/memory/observations.db` (SQLite; override with `OPENEYE_MEMORY_DB`); `time_range` is `last_5m`…`last_7d` |
| `openeye_memory_stats()` | count, time span, top labels/tags of the observation memory |
| `openeye_api_detect(image_path \| image_url \| image_base64, confidence, model?, prompt?, annotate?)` | hosted `POST /v1/detect` (1 credit; 3 with `prompt`) |
| `openeye_api_describe(image_path \| image_url \| image_base64, prompt)` | hosted `POST /v1/describe` (3 credits) |
| `openeye_api_depth(image_path \| image_url \| image_base64)` | hosted `POST /v1/depth` (2 credits) |
| `openeye_api_segment(image..., boxes?, points?)` | hosted `POST /v1/segment` (4 credits) |
| `openeye_api_ocr(image...)` | hosted `POST /v1/ocr` (2 credits) |
| `openeye_api_embed(image..., texts?)` | hosted `POST /v1/embed` (1 credit per input) |
| `openeye_api_models()` | hosted `GET /v1/models` (public, no key needed) |
| `openeye_api_usage(days)` | hosted `GET /v1/usage` |

22 tools in all. The `openeye_api_*` tools except `openeye_api_models` need `OPENEYE_API_KEY`; a hosted model that isn't configured yet answers 503 (check `openeye_api_models`).

Image input: exactly one of `image_path`, `image_url` (http/https only; hosts resolving to private, loopback or link-local addresses are refused unless `OPENEYE_MCP_ALLOW_PRIVATE_URLS=1`; 15 s timeout; 20 MB cap, 4 MB for hosted tools) or `image_base64` (raw or `data:` URL). Code: `cli/openeye_ai/mcp/{images,capture,servers,progress}.py`.

```json
{ "mcpServers": { "openeye": { "command": "openeye-mcp", "env": { "OPENEYE_API_KEY": "oe_..." } } } }
```

Without a separate install: `{ "command": "uvx", "args": ["--from", "openeye-sh[mcp]", "openeye-mcp"] }`. Discovery manifest: `https://openeye.sh/.well-known/mcp.json`.

In this repo, `.mcp.json` launches `uv run --quiet --directory cli --extra mcp openeye-mcp` (uv creates `cli/.venv` on first run; works on macOS, Linux and Windows).

## File Paths

| File | Purpose |
|------|---------|
| `~/.openeye/models/` | Downloaded weights |
| `~/.openeye/config.yaml` | User configuration |
| `~/.openeye/memory/observations.db` | Agent memory (SQLite; a legacy `observations.jsonl` is imported once and kept) |
| `$OPENEYE_HOME` | Relocates all of `~/.openeye` (use a temp dir in tests) |
| `cli/openeye_ai/models.yaml` | Bundled model registry |
| `cli/openeye_ai/cli.py` | Command registration |
| `cli/openeye_ai/commands/` | Command implementations (`api_cli.py`, `fleet/`, `mlops/`, `governance/`, `agent_cli.py`, ...) |
| `cli/openeye_ai/_cli_helpers.py` | Default URLs, extras map, shared helpers |
| `cli/openeye_ai/registry.py` | Registry and adapter resolution |
| `cli/openeye_ai/adapters/base.py` | `ModelAdapter` ABC |
| `cli/openeye_ai/server/app.py` | FastAPI server factory |
| `cli/openeye_ai/mcp/server.py` | MCP tools |
| `~/.openeye/mcp-servers.json` | Servers started by `openeye_serve` (read by `openeye_servers` / `openeye_stop`) |
