---
title: openeye agent
---

Agentic perception loop — continuously perceive, reason, and act. The agent maintains observation memory and can use VLM reasoning to pursue goals.

### Subcommands

| Command | Description |
|---------|-------------|
| agent run | Run the agentic loop locally on camera or video |
| agent start | Start the agent loop with a goal on a running server (server-side camera) |
| agent stop | Stop the agent loop on a running server |
| agent status | Show agent status (running, tick count, plan, goal) |
| agent memory | Show recent observations from memory |
| agent recall QUERY | Query memory with natural language |

### Local Agent Loop

```bash
openeye agent run --model yolov8 --goal "monitor workspace safety"
openeye agent run --model yolov8 --video demo.mp4 --max-ticks 20
openeye agent run --vlm
```

| Flag | Description |
|------|-------------|
| --model, -m <name> | Detection model (default: yolov8) |
| --goal, -g <text> | Goal for the agent to pursue (default: "monitor the scene") |
| --hz <float> | Loop frequency in Hz (default: 1.0) |
| --video <path> | Video file input (fallback if no camera) |
| --max-ticks <n> | Stop after N ticks (default: run until stopped) |
| --vlm | Enable VLM reasoning. Uses NEBIUS_MODEL (default Qwen/Qwen2.5-VL-72B-Instruct) with NEBIUS_API_KEY; a lowercase OpenRouter-style model ID uses OPENROUTER_API_KEY instead |
| --vlm-provider <name> | nebius, openrouter, or a local VLM with no API key or network: ollama (http://localhost:11434/v1), llamacpp (http://localhost:8080/v1) or mlx (in-process, Apple silicon, needs pip install mlx-vlm). Implies --vlm |
| --vlm-model <id> | Model for the provider (ollama default qwen2.5vl; mlx default mlx-community/Qwen2.5-VL-3B-Instruct-4bit) |

### Fully offline agent

```bash
ollama pull qwen2.5vl
openeye agent run --model yolov8 --vlm-provider ollama --vlm-model qwen2.5vl
```

OLLAMA_BASE_URL (or OLLAMA_HOST) and LLAMACPP_BASE_URL point at a non-default server. The same --vlm-provider flag works on openeye serve.

### Server Agent Control

These talk to a running openeye serve at OPENEYE_SERVER_URL (default http://localhost:8000) unless you pass --server, -s <url>. agent start runs the loop on the server, using the served model and camera 0 on the server machine (POST /agent/start; the HTTP API also takes camera and hz). For a video file or VLM reasoning, use agent run instead.

```bash
openeye agent start --goal "detect hazards"
openeye agent stop
openeye agent status
```

| Command | Flags |
|---------|-------|
| agent start | --goal, -g <text> (default: "monitor the scene"), --server, -s |
| agent stop | --server, -s |
| agent status | --server, -s |

### Memory Queries

Observations are stored in a local SQLite database, ~/.openeye/memory/observations.db (OPENEYE_HOME or OPENEYE_MEMORY_DB relocate it). An older observations.jsonl next to it is imported once on first use and left in place.

```bash
openeye agent memory --limit 10
openeye agent recall "when was the red mug last seen?"
openeye agent recall "people near the door yesterday" --json
```

agent recall answers from the local database by default: it understands "last seen" / "first seen" questions and time phrases (today, yesterday, this week, last 2 hours) and ranks the rest by semantic similarity. Embeddings come from sentence-transformers or CLIP when installed and fall back to a built-in hashing embedder, so it works with no extra packages. sqlite-vec is used for the vector search when installed. OPENEYE_MEMORY_EMBEDDER picks one: auto, hash, sentence-transformers or clip.

| Command | Flags |
|---------|-------|
| agent memory | --limit, -n <n> (default: 10), --server, -s |
| agent recall QUERY | --limit, -n <n> (default: 5), --db <path>, --json, --server, -s (ask a running server via POST /agent/ask instead) |
