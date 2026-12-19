---
title: Agent API
---

The agent API provides REST endpoints for controlling the agentic perception loop and querying observation memory. All endpoints are prefixed with `/agent` and are served by `openeye serve`.

`/agent/start` runs the perceive → observe → recall → reason → act loop on the server: it reads frames from a camera on the machine running `openeye serve`, runs the served model on each (sharing its inference queue with `/predict` and `/v1`), streams each tick on `/agent/stream`, and keeps significant observations in `/agent/memory`. For a video file instead of a camera, or VLM reasoning, use `openeye agent run --video <file> [--vlm]`.

### POST /agent/start

Start the loop (resets tick count, plan, and events). All fields are optional: `camera` is the OpenCV camera index (default `0`), `hz` the tick rate (0.1–5, default `1`).

**Request body:**
```json
{"goal": "monitor the scene", "camera": 0, "hz": 1}
```

**Response:**
```json
{"status": "started", "goal": "monitor the scene", "camera": 0, "hz": 1.0}
```

Returns 409 if an agent is already running, and 503 if the camera can't be opened.

### POST /agent/stop

Stop the loop after its current tick and release the camera.

```json
{"status": "stopped", "ticks": 0}
```

### GET /agent/status

Get current agent status.

```json
{
  "running": true,
  "tick_count": 0,
  "current_plan": [],
  "goal": "monitor workspace safety",
  "error": null
}
```

`error` holds the message if the loop crashed (the agent then shows `running: false`).

### GET /agent/stream

Server-Sent Events (SSE) endpoint that streams one `AgentTickEvent` (phase `act`) per tick while the agent runs, then sends `{"done": true}` once it stops. A client that connects late first gets the buffered ticks of the current run (the last 500).

### GET /agent/memory

Get recent observations from the agent's memory store.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| limit | int | 20 | Number of recent observations to return |

### POST /agent/recall

Query the observation memory store with structured filters.

**Request body:** `RecallQuery` JSON:

```json
{"query": "person near the robot", "time_range": "last_1h", "significance_min": 0.0, "limit": 10}
```

All fields are optional (`time_range` takes values like `last_1h` or `last_24h`). The response is a `RecallResult` with an `observations` list.

### POST /agent/ask

Answer a natural-language question about memory, the same as `openeye agent recall --server`: "when was the red mug last seen?", time phrases ("in the last hour", "yesterday"), or similarity search.

**Request body:**
```json
{"question": "when was the red mug last seen?", "limit": 5}
```

`query` works in place of `question`.

### GET /agent/demo/stream

SSE stream of scripted demo data for frontend development without a running backend. Streams 10 pre-built ticks simulating a workspace safety monitoring scenario.
