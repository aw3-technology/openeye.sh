---
title: openeye serve
---

Start a FastAPI inference server with REST API, WebSocket streaming, and a built-in browser page. The model must be pulled first.

```bash
openeye serve yolov8
openeye serve yolov8 --port 9000
openeye serve yolov8 --demo
openeye serve yolov8 --vlm-model qwen/qwen3.5-9b
openeye serve depth-anything
openeye serve yolov8,sam2,depth-anything --max-loaded 2
openeye serve yolov8 --host 0.0.0.0 --api-key my-secret
openeye serve yolov8 --source rtsp://cam.local/stream1
openeye serve yolov8 --max-batch 8 --grpc-port 50051 --config serve.yaml
```

### Options

| Flag | Description |
|------|-------------|
| MODEL | Model to serve (required); a comma-separated list serves several: the first is the default, the others load on first request |
| --host <addr> | Bind address (default: 127.0.0.1; use 0.0.0.0 for other machines, with --api-key) |
| --port <num> | Port number (default: 8000) |
| --demo | Demo mode: warm up the model for zero cold-start, show a live status bar |
| --vlm-model <id> | VLM model ID for perception (e.g. qwen/qwen3.5-9b) |
| --vlm-provider <name> | nebius, openrouter, or a local ollama / llamacpp / mlx (env OPENEYE_VLM_PROVIDER) |
| --cortex-llm <id> | Cortex LLM model ID for reasoning (e.g. z-ai/glm-5-turbo) |
| --max-loaded <n> | Max models resident at once (LRU eviction; the default model stays) |
| --max-batch <n> | Coalesce up to n concurrent requests per model into one batch (default 1 = off) |
| --batch-window-ms <ms> | How long a batch waits to fill (default 5) |
| --api-key <key> | Require the key on every route except /health (env OPENEYE_SERVER_API_KEY) |
| --job-workers <n> | Async jobs run at once (default 2) |
| --webhook-secret <s> | HMAC-sign job webhooks (env OPENEYE_WEBHOOK_SECRET) |
| --webhook-allow-private | Allow job webhooks to private addresses |
| --source <src> | Ingest an RTSP/HTTP(S)/HLS URL, video file or camera index continuously (repeatable) |
| --source-fps <fps> | Inference rate cap per stream (default 5) |
| --grpc-port <n> | Also serve gRPC (pip install 'openeye-sh[grpc]') |
| --config <file> | YAML/JSON config, re-read on POST /config/reload (any OS) or SIGHUP (macOS/Linux) |

VLM features need OPENROUTER_API_KEY or NEBIUS_API_KEY in the environment, or a local provider: --vlm-provider ollama (http://localhost:11434), llamacpp (http://localhost:8080) or mlx (in-process, pip install mlx-vlm) needs no key. gRPC serves Predict, Health and StreamPredict.

### Endpoints

| Endpoint | Description |
|----------|-------------|
| GET / | Built-in browser page |
| POST /predict | REST inference (multipart form; ?model= picks a served model) |
| GET /models | Served and loaded models |
| POST /models/{name}/load, /reload; DELETE /models/{name} | Load, hot-swap or unload a model |
| POST /jobs; GET, DELETE /jobs/{id} | Async jobs (images/videos, uploads or URLs) with optional signed webhook |
| POST, GET /streams; GET, DELETE /streams/{id} | Stream ingest |
| WS /ws/streams | Stream ingest results |
| GET /docs | Interactive OpenAPI docs |
| POST /perception | Perception pipeline on one image |
| POST /vlm/analyze | VLM analysis of one image |
| POST /v1/detect, /v1/depth, /v1/describe | Hosted-API-compatible routes (Bearer oe_ key) |
| GET /v1/models, /v1/usage | Hosted-API-compatible model list and in-memory usage |
| WS /ws | WebSocket inference stream |
| WS /ws/perception | Full perception pipeline with scene graph |
| WS /ws/vlm | VLM reasoning stream |
| WS /ws/agentic | Agentic loop stream |
| /agent/*, /governance/*, /mlops/* | Agent, Governance, and MLOps APIs |
| GET /metrics | Prometheus metrics (?format=json for a summary; also /metrics/prometheus) |
| GET /health | Health check |
| GET /queue/status | Inference queue status |
| GET, PUT /config; POST /config/reload | Runtime config (PUT takes an optional server section); reload the --config file |
| GET /nebius/stats | Nebius VLM usage |

See REST Endpoints and WebSocket for details. The /governance routes are mounted only when the governance engine can be imported (it ships in the PyPI package, and comes from backend/src in a repo checkout).

### Use it from the openeye.sh dashboard

The server's CORS defaults allow https://openeye.sh, and it answers Chrome's Private Network Access preflight, so the hosted dashboard can connect to it. Open https://openeye.sh/dashboard, click Server on the Overview page, and enter http://localhost:8000 (or your --port). Pages that need a live server — Inference, Live, Scene Graph, Metrics, Benchmark, Config, Governance, MLOps, and the live agent loop — then use it.

To change the allowed origins, set CORS_ORIGINS to a comma-separated list; it replaces the default list (https://openeye.sh, https://www.openeye.sh, http://localhost:5173, http://localhost:3000, http://localhost:8080).

### Securing the server

The server binds 127.0.0.1 by default, so only this machine can reach it; the dashboard still connects to http://localhost:8000. To accept other machines, bind 0.0.0.0 and set a key:

```bash
openeye serve yolov8 --host 0.0.0.0 --api-key my-secret
# or: OPENEYE_SERVER_API_KEY=my-secret openeye serve yolov8 --host 0.0.0.0
```

Every route except /health then needs Authorization: Bearer my-secret or X-API-Key: my-secret. WebSockets and event streams (GET .../stream) also accept ?token=my-secret. The static pages /, /docs and /openapi.json stay open. The /v1 routes accept that key; without a server key they accept any key starting with oe_, and GET /v1/models needs no key (as on the hosted API). To use a keyed server from the openeye.sh dashboard, enter the key in the Server dialog next to the URL; it is stored only in that browser.
