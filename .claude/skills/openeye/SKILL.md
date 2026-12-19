---
name: openeye
description: Get context-aware help with the OpenEye vision AI platform — the openeye CLI and local server, the hosted API at openeye.sh/v1, the MCP server, the Vercel/Neon website and dashboard, and the self-hosted fleet control plane.
argument-hint: "<question about OpenEye>"
allowed-tools: Bash, Read, Glob, Grep, WebSearch, WebFetch, Agent
---

# OpenEye — Ollama for Vision AI

OpenEye has four parts that share one repo (`aw3-technology/openeye.sh`):

1. **CLI + local server** (`cli/`, PyPI `openeye-sh`, command `openeye`): pull, run, benchmark and serve vision models; `openeye serve` is a FastAPI server on :8000. Also ships the MCP server `openeye-mcp`.
2. **Website + dashboard + hosted API** (`src/` + `api/`): a Vite/React SPA on Vercel at https://openeye.sh. Server code is Vercel functions in `api/`, backed by **Neon Postgres** (`db/schema.sql`) and Vercel Blob. The hosted inference API is `https://openeye.sh/v1`.
3. **Fleet control plane** (`backend/src/fleet/`): self-hosted FastAPI on :8001 using the same Postgres schema. Not deployed by us; users run it.
4. **Perception runtime** (`backend/src/`): OM1-derived pipeline, mode/cortex runtime, plugins, gRPC on :50051.

There is no Supabase and no Lovable in this project, and `api.openeye.ai` does not exist. Cred (credits) and 1Profile (sign-in) are third-party services.

## Project Structure

```
api/                          # Vercel functions (Node, TypeScript)
  auth.ts                     # Better Auth at /api/auth/*
  data.ts                     # Owner-scoped CRUD at /api/data/:resource (+ POST /api/data/avatar → Vercel Blob)
  cred.ts                     # Cred credits proxy at /api/cred/*
  v1.ts                       # Hosted inference API at /v1/* (detect, describe, depth, segment, ocr, embed, batch, uploads)
  mcp.ts                      # Hosted MCP server at /mcp (the openeye_api_* tools over Streamable HTTP)
  _lib/                       # auth.ts (Better Auth config), resources.ts (table allow-list), db.ts (pg Pool),
                              # api-key-auth.ts, credits.ts, catalog.ts (hosted models + where they run), inference.ts, gpu.ts, yolo.ts, http.ts
db/schema.sql                 # Neon schema (Better Auth tables + app + fleet tables); `npm run db:migrate`
vercel.json                   # Rewrites /api/auth|data|cred/* and /v1/* to the functions; SPA fallback
models/yolov8n.onnx           # Bundled into api/v1.ts

src/                          # React frontend (Vite + TypeScript + Tailwind + shadcn/ui)
  App.tsx                     # Routes: public pages + /dashboard/*
  lib/                        # api.ts (/api/data client), auth-client.ts (Better Auth), cred-api.ts (/api/cred),
                              # openeye-client.ts / openeye-ws.ts (local `openeye serve`), fleet-client*.ts
  hooks/                      # useAuth, useOpenEyeConnection, useFleetQueries, useCredits, useObservations, ...
  pages/, pages/dashboard/, components/, content/blog/*.md, data/docs/

cli/                          # Python CLI + local server (Typer + FastAPI)
  openeye_ai/
    cli.py                    # Registers commands (implementations live in commands/)
    _cli_helpers.py           # OPENEYE_SERVER_URL / OPENEYE_API_URL / OPENEYE_FLEET_URL defaults
    commands/                 # models_*, inference/, server_cli, api_cli, agent_cli, fleet/, mlops/, governance/, docs
    models.yaml               # Bundled model registry
    adapters/                 # ModelAdapter implementations
    server/                   # app.py, routes/ (rest, serving, v1, websockets), models/jobs/streams/auth/grpc_server, queue (batching), agent_router, middleware (auth/CORS/PNA)
    mcp/                      # server.py (FastMCP tools), tools.py (runs the openeye binary)
  pyproject.toml              # scripts: openeye, openeye-mcp

backend/                      # Perception runtime + fleet control plane (Python 3.12)
  src/fleet/                  # FastAPI control plane (create_fleet_app factory), Postgres via DATABASE_URL
  src/perception/, perception_grpc/, runtime/, inputs/, llm/, actions/, governance/
  config/                     # JSON5 runtime configs + schemas

integrations/openclaw/        # OpenClaw skill for the hosted API
openclaw-skill/openeye/       # OpenClaw skill for the CLI
.mcp.json                     # Project MCP config for Claude Code (uv run --directory cli --extra mcp openeye-mcp)
```

## Quick Command Reference

```bash
# Models and inference (local)
openeye list                                   # available/downloaded models
openeye pull yolov8                            # download weights (--variant, --quantized, --all, --force)
openeye run yolov8 photo.jpg --pretty          # PredictionResult JSON (-c confidence, -o file, --visualize)
openeye run grounding-dino img.png -p "red car" # open-vocab detection
openeye run grounding-dino+sam2 img.png -p cup  # chain: boxes -> masks (or grounded-sam2)
openeye run yolov8 ./frames/ -f coco -o out.json # dirs, globs, URLs, video; formats json/jsonl/coco/yolo/voc/csv/geojson
openeye run yolov8 clip.mp4 --track --line door:0.5,0,0.5,1 --events ev.jsonl  # video tracking + counting
openeye run yolov8 big.jpg --tile 640 --classes person,car --max-det 50
openeye watch -m yolov8 --track --zone dock:0.1,0.1,0.5,0.1,0.5,0.6 --rules rules.yaml
openeye bench yolov8 --runs 20
openeye serve yolov8,sam2                      # REST + WS + dashboard on 127.0.0.1:8000 (--api-key, --host 0.0.0.0, --grpc-port, --source rtsp://...)
openeye remove yolov8                          # deletes weights — ask first
openeye pull ./best.pt --as my-detector        # import own weights (.pt auto-detects task; .onnx needs --task; hf:org/repo:file)
openeye pull my-onnx-model --variant int8      # int8/fp16 built locally from ONNX weights
openeye run yolov8 photo.jpg --device mps      # auto = cuda > mps > cpu; --backend coreml on macOS
openeye models info yolov8 --json              # license, classes, size, sha256, extra, hardware hints, install path
openeye pack yolov8 -o bundle.tar              # air-gapped: then `openeye --offline unpack bundle.tar`

# Hosted API (needs OPENEYE_API_KEY=oe_...; default base https://openeye.sh)
openeye api models
openeye api detect photo.jpg --pretty
openeye api describe photo.jpg -p "Is the door open?"
openeye api usage --days 7
# (segment/ocr/embed/batch and detect model/prompt: use MCP tools, SDKs or curl; the CLI has no subcommands for them)

# Fleet (self-hosted control plane; OPENEYE_FLEET_URL + OPENEYE_TOKEN)
openeye fleet register my-cam --type camera
openeye fleet ls --status online
openeye fleet deploy --name v2 --model yolov8 --version 2.0 --strategy canary

# Agent memory, local VLMs, rules, MLOps loop, rollouts, privacy
openeye agent recall "when was the red mug last seen?"       # local SQLite memory
openeye agent run -m yolov8 --vlm-provider ollama --vlm-model qwen2.5vl   # offline
openeye rules test rules.yaml --events sample.jsonl          # watch --rules rules.yaml
openeye mlops loop yolov8 --dry-run                          # feedback -> train -> promote-if-better
openeye mlops autolabel ./imgs -p "mug, laptop" -o dataset/ --review
openeye fleet rollout yolov8 -v 2.1.0 --canary 10 --step 25 --interval 30m --gate latency_ms<=80
openeye govern redact photo.jpg                              # visual_redaction policy

# Full reference, generated from the code
openeye docs            # or: openeye docs --json
openeye doctor          # setup check: Python, extras, GPU, camera, models, port, API key, MCP
```

Model keys (`cli/openeye_ai/models.yaml`): `yolov8`, `yolo26` (real YOLO26n weights), `yolo26-pose`, `yolo26-cls`, `rfdetr`, `grounding-dino`, `sam2`, `grounded-sam2`, `depth-anything`, `rapidocr`, `yunet`, `clip`, `smolvla`. Keys use hyphens.

## Hosted API in one screen

Base `https://openeye.sh/v1` (`/api/v1` is an alias), `Authorization: Bearer oe_...` (`X-API-Key` is accepted only when no `Authorization` header is sent). Keys come from Dashboard → Settings → API Keys and are stored as SHA-256 hashes in `api_keys`. `GET /v1` (endpoint index) and `GET /v1/models` are public; unknown paths return 404 and wrong methods 405 (with `Allow`) without a key.

| Endpoint | Credits | Model |
|---|---|---|
| `GET /v1`, `GET /v1/openapi.json` (also `/openapi.json`), `GET /v1/models` | 0 | public; `/v1/models` lists each model's `credits_per_call` and `available` |
| `POST /v1/detect` (`confidence`, `model`, or `prompt`) | 1 (3 with `prompt`) | YOLOv8n default; `yolov8s/m`, `yolo11n/s/m`; OWLv2 for `prompt` |
| `POST /v1/describe` (`prompt`) | 3 | Qwen2.5-VL via OpenRouter |
| `POST /v1/depth` | 2 | Depth Anything V2 Small |
| `POST /v1/segment` (`boxes`/`points`) | 4 | SAM 2.1 |
| `POST /v1/ocr` | 2 | RapidOCR |
| `POST /v1/embed` (`texts`) | 1 per input | CLIP ViT-B/32 |
| `POST /v1/batch` (JSON `{task, items}`, ≤ 32) | 20% off | per item |
| `POST /v1/uploads` | 0 | presigned upload for images > 4 MB (`upload_id`) |
| `GET /v1/usage?days=30` | 0 | balance + usage by endpoint and key |

Image input: multipart `file`, JSON `image_url`/`image_base64`/`upload_id`, or a raw JPEG/PNG body (< 4 MB; `image_url` up to 20 MB). A model with no configured provider (ONNX file, GPU host or OpenRouter key) answers 503 before charging, so check `GET /v1/models` (`available`) rather than assuming an endpoint is live. Metered POSTs honor `Idempotency-Key` (24 h replay, no double charge). Rate limit defaults to 60/min per key (`api_keys.rate_limit`). Credits come from Cred via `api/_lib/credits.ts`; failures are refunded. No WebSocket streaming on hosted. Hosted MCP: `https://openeye.sh/mcp` (the `openeye_api_*` tools, `Authorization: Bearer oe_...`). Details: `API_REFERENCE.md`.

## MCP Server

`openeye-mcp` (entry point `openeye_ai.mcp.server:main`, stdio transport; install the `mcp` extra) exposes:

- Local tools (shell out to the `openeye` binary): `openeye_list`, `openeye_pull`, `openeye_run`, `openeye_serve`, `openeye_servers`, `openeye_stop`, `openeye_health`, `openeye_bench`, `openeye_remove`, `openeye_nebius_stats`
- Capture: `openeye_screenshot_detect` (screen or region → model, `[screen]` extra optional) and `openeye_camera_snapshot` (camera index or rtsp/http URL, `[camera]` extra)
- Agent memory: `openeye_recall(question | query, time_range, significance_min, limit, summarize)` (a `question` like "when was the red mug last seen?" gets a semantic answer) and `openeye_memory_stats()` read `$OPENEYE_HOME/memory/observations.db` (SQLite; `OPENEYE_MEMORY_DB` overrides)
- Hosted-API tools: `openeye_api_detect(..., confidence, model, prompt)` (1 credit, 3 with prompt), `openeye_api_describe(..., prompt)` (3), `openeye_api_depth` (2), `openeye_api_segment(..., boxes, points)` (4), `openeye_api_ocr` (2), `openeye_api_embed(..., texts)` (1 per input), `openeye_api_usage(days)` (need `OPENEYE_API_KEY` in the MCP server's environment) and `openeye_api_models()` (public, no key). 22 tools in all
- Images in: `openeye_run` and the image `openeye_api_*` tools take exactly one of `image_path`, `image_url` (public http/https only) or `image_base64`. Images out: `annotate=true` on run/detect/capture tools returns a PNG with boxes drawn next to the JSON. `openeye_pull`/`openeye_bench` send MCP progress notifications.
- Setup problems: run `openeye doctor` (add `--online` to verify the API key).

Client config (Claude Desktop, Cursor, or a user-level Claude Code config):

```json
{
  "mcpServers": {
    "openeye": {
      "command": "openeye-mcp",
      "env": { "OPENEYE_API_KEY": "oe_..." }
    }
  }
}
```

Installed users can skip the separate install and point the client at `uvx` instead: `"command": "uvx", "args": ["--from", "openeye-sh[mcp]", "openeye-mcp"]` (or `pipx install "openeye-sh[mcp]"`, then `"command": "openeye-mcp"`). A discovery manifest is published at `https://openeye.sh/.well-known/mcp.json` (`public/.well-known/mcp.json`).

The repo's `.mcp.json` runs `uv run --quiet --directory cli --extra mcp openeye-mcp` from the repo root, so it only needs [uv](https://docs.astral.sh/uv/) on `PATH` (uv creates and syncs `cli/.venv` itself, on any OS). It sets no `env`, so the hosted-API tools only work if `OPENEYE_API_KEY` is exported in the shell that launched Claude Code.

## Environment Variables

CLI (`cli/openeye_ai/_cli_helpers.py` and commands):

| Variable | Default | Purpose |
|----------|---------|---------|
| `OPENEYE_SERVER_URL` | `http://localhost:8000` | Local `openeye serve` (health, server-config, agent) |
| `OPENEYE_API_URL` | `https://openeye.sh` | Hosted API base for `openeye api` |
| `OPENEYE_API_KEY` | — | `oe_` key for `openeye api` and MCP hosted tools |
| `OPENEYE_FLEET_URL` | `http://localhost:8001` | Fleet control plane |
| `OPENEYE_TOKEN` | — | Better Auth session token for `openeye fleet` |
| `OPENEYE_DEVICE_API_KEY` | — | Device key (`oek_...`) for `openeye fleet agent` |
| `OPENEYE_SERVER_API_KEY` | — | Same as `openeye serve --api-key`: required on every local-server route except `/health` |
| `CORS_ORIGINS` | openeye.sh + localhost:5173/3000/8080 | Local server CORS |
| `OPENROUTER_API_KEY`, `NEBIUS_API_KEY`, `NEBIUS_MODEL` | — | VLM features of the local server |
| `OPENEYE_HOME` | `~/.openeye` | Local state dir; point tests and sandboxes at a temp dir |
| `OPENEYE_OFFLINE` | — | `1` = never use the network (same as `openeye --offline`) |
| `OPENEYE_DEVICE` | `auto` | Compute device for `run` (`cpu`, `cuda`, `cuda:N`, `mps`) |
| `OPENEYE_VLM_PROVIDER`, `OLLAMA_BASE_URL`, `LLAMACPP_BASE_URL`, `OPENEYE_MLX_MODEL` | — | VLM provider (`nebius`, `openrouter`, or local `ollama`, `llamacpp`, `mlx`) |
| `OPENEYE_MEMORY_EMBEDDER` | `auto` | Memory recall embedder (`hash`, `sentence-transformers`, `clip`) |
| `OPENEYE_GOVERNANCE_CONFIG` | — | Governance YAML for `visual_redaction` of outgoing frames |

Vercel functions (`api/`): `DATABASE_URL` (Neon), `BETTER_AUTH_SECRET`, `BETTER_AUTH_URL`, `ONEPROFILE_CLIENT_ID`/`ONEPROFILE_ISSUER` (optional overrides), `GOOGLE_CLIENT_ID`/`_SECRET` and `APPLE_CLIENT_ID`/`_SECRET` (providers are enabled only when set), `CRED_API_KEY`, `CRED_API_BASE`, `CRED_CREDIT_TYPE_ID`, `OPENEYE_CREDITS_DISABLED` (previews only), `OPENROUTER_API_KEY`, `OPENROUTER_VLM_MODEL`, `BLOB_READ_WRITE_TOKEN`.

Fleet backend (`backend/.env.example`): `DATABASE_URL`, `DATABASE_POOL_MAX`, `CRED_API_KEY`, `CRED_API_BASE`, `CRED_CREDIT_TYPE_ID`, `CRED_APP_ORIGIN`, `CORS_ORIGINS`.

## Build & Run Commands

```bash
# Frontend + Vercel functions
npm ci && npm run dev               # Vite dev server (port 8080)
vercel dev                          # Run SPA + api/ functions together (needs .env.local)
npm run db:migrate                  # Apply db/schema.sql to DATABASE_URL in .env.local
npm run build && npm run test && npm run lint

# CLI
pipx install "openeye-sh[all]"      # Released CLI
pip install -e "cli/[all,mcp]" --group dev   # Dev install (Makefile: make install-cli)
cd cli && python -m pytest -m "not integration"

# Fleet control plane (no module-level app; use the factory)
pip install -e backend/ --group dev
cd backend/src && DATABASE_URL=... uvicorn fleet.app:create_fleet_app --factory --port 8001

# Perception runtime
cd backend && python src/run.py openeye_vlm
```

## Dashboard behavior (https://openeye.sh/dashboard)

- Sign-in: Better Auth — email/password, "Continue with 1Profile" (always on), Google/Apple only when configured; plus a local demo mode with no account.
- Works without a local server (reads/writes `/api/data` and `/api/cred`): Overview, History, Export, API Keys, Credits, Profile, fleet CRUD, Observation Memory.
- Needs a connected `openeye serve` (Server dialog: URL, default `http://localhost:8000`, plus an API key field for servers started with `--api-key`): Inference, Live, Scene Graph live, Metrics, Benchmark, Config editor, Governance, MLOps, Agent loop live mode.
- Cloud vs local mode: `src/lib/deployment-env.ts` (`openeye.sh` and `*.vercel.app` are cloud; override with `VITE_DEPLOY_ENV`). In cloud mode fleet pages use `/api/data`; in local mode they call the fleet server directly.

## Troubleshooting

| Error | Fix |
|-------|-----|
| `ImportError: ultralytics` | `pipx install "openeye-sh[yolo]"` (or `pipx inject openeye-sh ultralytics`) |
| `Model 'x' not found` | `openeye list`, then `openeye pull x` (hyphenated keys) |
| `Connection refused :8000` | Start `openeye serve <model>` or set `OPENEYE_SERVER_URL` |
| `Connection refused :8001` | Start the fleet control plane or set `OPENEYE_FLEET_URL` |
| `401` from `openeye fleet` | Set `OPENEYE_TOKEN` to a Better Auth session token |
| `401` from `/v1` | Key must start with `oe_` and exist in Dashboard → API Keys |
| `402` from `/v1` | Buy credits in Dashboard → Settings → Credits |
| `503` from `/v1/<task>` | That hosted model isn't configured; `GET /v1/models` shows `available: false`. Run it locally instead |
| `401` from a local server | It was started with `--api-key`: send `Authorization: Bearer <key>` (dashboard: Server dialog key field) |
| Dashboard can't reach local server | Check the Server URL dialog; the server allows `https://openeye.sh` via CORS + Private Network Access |

## Safety Guidelines

- Never run `openeye remove` or `openeye fleet decommission` without user confirmation.
- Hosted API calls spend the user's credits: check `openeye api usage` before batches.
- Never print `oe_`/`oek_` keys or session tokens.
- Large pulls (`depth-anything`, `grounding-dino`, `sam2`, `smolvla`) take minutes and disk space — warn first.
- `openeye serve` runs in the foreground; background it explicitly.

## Detailed References

- `.claude/skills/openeye/CLI_REFERENCE.md` — every CLI command with options (generated from the Typer app)
- `.claude/skills/openeye/API_REFERENCE.md` — hosted `/v1`, `/api/*` functions, local server, fleet control plane, gRPC, frontend clients
- `.claude/skills/openeye/ARCHITECTURE.md` — platform architecture, data model, perception pipeline, runtime and plugins
