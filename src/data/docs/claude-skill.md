---
title: Try It Out — OpenEye Claude Skill
---

The OpenEye Claude Skill lets you use Claude (via Claude Code or the Claude Desktop app with MCP) as a copilot for your vision AI workflows. Ask Claude to pull models, run inference, manage fleets, and more — all through natural language. For an overview of local vs. remote setup across clients, see [MCP server for vision](/mcp-server-for-vision).

## What is a Claude Skill?

A Claude Skill is a structured knowledge file that teaches Claude about a specific tool or API. When loaded, Claude can understand OpenEye's CLI commands, API endpoints, model registry, and architecture — letting it write correct commands and code on your behalf.

## Prerequisites

- **Claude Code** (CLI), or **Claude Desktop** / another MCP client for the MCP server
- **OpenEye CLI** installed (`pipx install openeye-sh`)
- A terminal or development environment

## Setup — Claude Code

### Step 1: Clone the OpenEye repo

```bash
git clone https://github.com/aw3-technology/openeye.sh.git
cd openeye.sh
```

### Step 2: Start Claude Code

```bash
claude
```

Claude Code automatically discovers the `.claude/` directory in the project root, which contains the OpenEye skill files. The repo's `.mcp.json` also registers the OpenEye MCP server, launched with `uv run --quiet --directory cli --extra mcp openeye-mcp`, so install [uv](https://docs.astral.sh/uv/) if you want Claude Code to call OpenEye tools directly (uv sets up the environment on first run; approve the server when Claude Code asks).

### Step 3: Verify it works

Ask Claude:

```text
What OpenEye models are available and how do I pull one?
```

Claude will reference the skill files and give you accurate, project-specific answers.

## Setup — MCP Server (Claude Desktop and other MCP clients)

The CLI ships an MCP server, openeye-mcp, that lets Claude call OpenEye directly. It runs over stdio on your machine and exposes two groups of tools:

| Tools | What they do | Needs |
|-------|--------------|-------|
| `openeye_list`, `openeye_pull`, `openeye_remove`, `openeye_run`, `openeye_serve`, `openeye_servers`, `openeye_stop`, `openeye_health`, `openeye_bench`, `openeye_nebius_stats` | Run the local CLI: manage models, run inference, start, list and stop servers, check health, benchmark, read Nebius stats. `openeye_pull` and `openeye_bench` report progress | The model extras you use (e.g. `[yolo]`) |
| `openeye_screenshot_detect`, `openeye_camera_snapshot` | Capture the screen (or a region) or one camera frame and run a model on it | `[screen]` (optional) or `[camera]`; Screen Recording / Camera permission on macOS |
| `openeye_recall`, `openeye_memory_stats` | Ask about or search what the `openeye agent` loop has stored in memory (e.g. "when was the red mug last seen?") | Nothing |
| `openeye_api_detect`, `openeye_api_describe`, `openeye_api_depth`, `openeye_api_segment`, `openeye_api_ocr`, `openeye_api_embed`, `openeye_api_usage` | Call the hosted API at `https://openeye.sh/v1`: detect (1 credit, 3 with a `prompt`), describe (3), depth (2), segment (4), OCR (2), embed (1 per input), and your balance and usage | `OPENEYE_API_KEY` in the server's environment |
| `openeye_api_models` | List hosted models, credit costs and which are available right now | Nothing (public) |

That's 22 tools. The hosted tools other than detect and describe only work once GET /v1/models lists their model as available; until then they answer 503 and charge nothing.

`openeye_run` and the `openeye_api_*` image tools take an image as `image_path`, `image_url` (public http/https only; private and local addresses are refused unless the server's environment sets `OPENEYE_MCP_ALLOW_PRIVATE_URLS=1`) or `image_base64`. With `annotate: true`, the run, detect and capture tools also return a PNG with the boxes drawn, so Claude can see what the model saw.

If a tool fails or the server won't start, run `openeye doctor`: it checks extras, GPU, camera access, downloaded models, the port, your API key and the MCP config, and prints a fix for each problem.

A discovery manifest for MCP clients is published at `https://openeye.sh/.well-known/mcp.json`.

### Step 1: Install with the mcp extra

Either run it on demand with [uv](https://docs.astral.sh/uv/) (nothing to install besides uv):

```bash
uvx --from "openeye-sh[mcp]" openeye-mcp
```

or install it once with pipx:

```bash
pipx install "openeye-sh[mcp]"
```

### Step 2: Register the server

Claude Code (outside this repo; inside it, `.mcp.json` already does this):

```bash
claude mcp add openeye --env OPENEYE_API_KEY=oe_your_key_here -- uvx --from "openeye-sh[mcp]" openeye-mcp
```

Leave out `--env ...` if you only want the local tools, and replace everything after `--` with `openeye-mcp` if you installed with pipx.

Claude Desktop — add it to claude_desktop_config.json (Settings → Developer → Edit Config), then restart the app:

```json
{
  "mcpServers": {
    "openeye": {
      "command": "uvx",
      "args": ["--from", "openeye-sh[mcp]", "openeye-mcp"],
      "env": { "OPENEYE_API_KEY": "oe_your_key_here" }
    }
  }
}
```

With pipx, use `"command": "openeye-mcp"` and drop `args`. If Claude Desktop can't find the command, use its full path (`which uvx` / `which openeye-mcp` on macOS and Linux, `where.exe uvx` / `where.exe openeye-mcp` on Windows).

Other MCP clients use the same stdio server. The snippets below assume the pipx install from Step 1, so the command is `openeye-mcp`; if you used uvx instead, set `"command": "uvx"` and `"args": ["--from", "openeye-sh[mcp]", "openeye-mcp"]`. Add `OPENEYE_API_KEY` to the `env` object only if you want the hosted `openeye_api_*` tools. Restart the editor after changing the file.

Cursor — `.cursor/mcp.json` in your project (or the global equivalent):

```json
{
  "mcpServers": {
    "openeye": {
      "command": "openeye-mcp"
    }
  }
}
```

Windsurf — `~/.codeium/windsurf/mcp_config.json`:

```json
{
  "mcpServers": {
    "openeye": {
      "command": "openeye-mcp"
    }
  }
}
```

VS Code — `.vscode/mcp.json` in your project (or a user-level MCP config):

```json
{
  "servers": {
    "openeye": {
      "type": "stdio",
      "command": "openeye-mcp"
    }
  }
}
```

If the editor can't find `openeye-mcp`, use its full path (`which openeye-mcp` on macOS and Linux, `where.exe openeye-mcp` on Windows).

### Step 3: Ask for something

```text
List the OpenEye models and run yolov8 on ~/Pictures/desk.jpg
```

```text
Use the hosted OpenEye API to detect objects in desk.jpg, then show my remaining credits
```

## Setup — Remote MCP Server (no install)

If you only need the hosted tools, connect to `https://openeye.sh/mcp` instead of installing anything. It speaks Streamable HTTP and exposes the same eight hosted tools as the local server (`openeye_api_detect`, `openeye_api_describe`, `openeye_api_depth`, `openeye_api_segment`, `openeye_api_ocr`, `openeye_api_embed`, `openeye_api_models`, `openeye_api_usage`) with the same billing as the hosted API. `tools/list` only offers the image tools whose model is available right now, so depth, segmentation, OCR and embeddings appear once they are configured. Because it can't read files on your machine, the image tools take `image_url` (a public http(s) URL) or `image_base64` (JPEG or PNG under 4 MB) instead of a path.

Send your API key as a header. `openeye_api_models` works without one.

Claude Code:

```bash
claude mcp add --transport http openeye https://openeye.sh/mcp --header "Authorization: Bearer oe_your_key_here"
```

Other clients (Cursor, VS Code, Windsurf and others that support remote servers):

```json
{
  "mcpServers": {
    "openeye": {
      "url": "https://openeye.sh/mcp",
      "headers": { "Authorization": "Bearer oe_your_key_here" }
    }
  }
}
```

Calls through the remote server are rate limited and charged like `/v1` calls (detection is 1 credit) and appear in `/v1/usage` under `/mcp/<task>`, e.g. `/mcp/detect` or `/mcp/describe`. The server doesn't support OAuth sign-in, so clients that only connect through OAuth (such as claude.ai custom connectors) can't use the keyed tools yet; use the local server for those.

The hosted endpoint is listed on Glama as the [OpenEye MCP connector](https://glama.ai/mcp/connectors/io.github.aw3-technology/openeye), where you can check its score and try the tools; the local server is listed as [OpenEye MCP server](https://glama.ai/mcp/servers/aw3-technology/openeye.sh).

## Example Prompts

Here are things you can ask Claude with the OpenEye skill loaded:

### Model Management

```text
Pull the YOLOv8 model and run inference on photo.jpg
```

```text
What quantized model variants are available?
```

```text
Benchmark the depth-anything model with 50 runs
```

### Server & API

```text
Start serving YOLOv8 on port 8000 and show me how to call the predict endpoint with curl
```

```text
Write a Python script that connects to the OpenEye WebSocket and streams camera frames
```

### Fleet Management

```text
Register a new camera device called "lobby-cam" and deploy YOLOv8 to it with a canary strategy
```

```text
Show me all online devices in my fleet
```

### MLOps

```text
Upload my custom ONNX model and set up an A/B test between v1 and v2
```

```text
Export the YOLOv8 model to TensorRT with quantization
```

### Architecture & Debugging

```text
Explain the perception pipeline and how plugins are loaded
```

```text
I'm getting "Connection refused :8001" — help me debug this
```

## Skill File Structure

The skill is organized under `.claude/` in the OpenEye repository:

```text
.claude/
  skills/
    openeye/
      SKILL.md              # Skill entry point: overview & quick reference
      CLI_REFERENCE.md      # All CLI commands with options
      API_REFERENCE.md      # Server endpoints, TypeScript clients, hooks
      ARCHITECTURE.md       # Backend pipeline, mode system, plugins
    openeye-run/
      SKILL.md              # /openeye-run: execute OpenEye CLI workflows
```

> [!info] Claude Code reads these files automatically when working in the OpenEye project directory. You don't need to paste documentation into your prompts.

## Tips for Best Results

- **Be specific** — Instead of "run a model," say "run YOLOv8 on image.png with pretty output"
- **Chain tasks** — "Pull depth-anything, benchmark it, then start serving it on port 9000"
- **Ask for code** — "Write a JavaScript client that calls the /predict endpoint and displays bounding boxes on a canvas"
- **Debug with context** — Paste error messages and ask Claude to diagnose using its knowledge of OpenEye's error codes and architecture
- **Reference the docs** — "According to the OpenEye API reference, what query parameters does /predict accept?"

## What Claude Can Help With

| Task | Example |
|------|---------|
| Install & setup | "Install OpenEye with all extras on Ubuntu" |
| Run inference | "Detect objects in this image using Grounding DINO with the prompt 'red car'" |
| Build integrations | "Write a FastAPI webhook that receives OpenEye detections and sends Slack alerts" |
| Fleet operations | "Deploy model v2.0 to all online cameras with rolling strategy" |
| Performance tuning | "Compare YOLOv8 vs YOLOv8-quantized latency on my hardware" |
| Custom adapters | "Create a custom adapter for my ONNX segmentation model" |
