"""OpenEye MCP server.

Local tools wrap the ``openeye`` CLI via subprocess. Hosted tools call the
OpenEye API at https://openeye.sh/v1 (override with OPENEYE_API_URL) and need
OPENEYE_API_KEY in the server's environment.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ImageContent, TextContent

from openeye_ai import __version__
from openeye_ai.mcp import servers as _servers
from openeye_ai.mcp.images import (
    ImageInputError,
    annotate_png,
    resolved_image,
    to_png,
)
from openeye_ai.mcp.progress import (
    BENCH_STAGES,
    PULL_STAGES,
    ProgressReporter,
    is_progress_bar,
)
from openeye_ai.mcp.tools import openeye_binary, run_cli, run_cli_streaming

mcp = FastMCP(
    "openeye",
    website_url="https://openeye.sh",
    instructions=(
        "Vision AI for agents. Local tools pull, run, serve and benchmark "
        "computer-vision models on this machine, look at the screen or a "
        "camera, and recall what the agent loop observed. Images go in as "
        "image_path, image_url or image_base64; annotate=true returns a PNG "
        "with the detections drawn. Hosted tools (openeye_api_*) "
        "run detection and scene description on https://openeye.sh/v1 using "
        "OPENEYE_API_KEY; they cost credits."
    ),
)
# FastMCP takes no version argument, so serverInfo.version would otherwise be
# the mcp library's own version.
mcp._mcp_server.version = __version__


# Hosted API limit for uploads; checked before upload so the error is clear.
HOSTED_MAX_BYTES = 4 * 1024 * 1024
# `model` value that sends screenshot/camera frames to the hosted API.
HOSTED_MODEL = "api"

Content = list[TextContent | ImageContent]


def _content_tool():
    """``mcp.tool()`` for tools that may return images next to the JSON text.

    These return a list of content blocks, so structured output is off (the
    flag only exists in mcp >= 1.10; older versions have no structured output).
    """
    try:
        return mcp.tool(structured_output=False)
    except TypeError:  # pragma: no cover - mcp < 1.10
        return mcp.tool()


def _image_block(png: bytes) -> ImageContent:
    import base64

    return ImageContent(
        type="image", data=base64.b64encode(png).decode(), mimeType="image/png"
    )


def _with_image(text: str, png: bytes | None) -> str | Content:
    if png is None:
        return text
    return [TextContent(type="text", text=text), _image_block(png)]


async def _annotated(image_path: Path, json_text: str) -> bytes | None:
    """Annotated PNG for a JSON result string, or None if nothing to draw."""
    try:
        result = json.loads(json_text)
    except ValueError:
        return None
    if not isinstance(result, dict):
        return None
    try:
        return await asyncio.to_thread(annotate_png, image_path, result)
    except Exception:
        return None


def _strip_progress(text: str) -> str:
    """Drop tqdm redraw lines from CLI output returned to the client."""
    import re

    lines = [ln for ln in re.split(r"[\r\n]+", text) if ln.strip()]
    return "\n".join(ln for ln in lines if not is_progress_bar(ln))


async def _run_local(
    model: str,
    image: Path,
    *,
    prompt: str | None = None,
    confidence: float | None = None,
    pretty: bool = False,
) -> tuple[bool, str, str]:
    """``openeye run`` on one file.

    Returns (ok, text for the client, JSON from stdout). With ``pretty`` the
    text is the human summary; the JSON is still there for annotation.
    """
    args = ["run", model, str(image)]
    if prompt:
        args.extend(["-p", prompt])
    if confidence is not None:
        args.extend(["-c", str(confidence)])
    if pretty:
        args.append("--pretty")
    result = await run_cli(*args, timeout=120)
    if result["returncode"] != 0:
        return False, f"Error: {result['stderr'] or result['stdout']}", ""
    # `run --pretty` writes the summary to stderr and JSON to stdout.
    if pretty:
        return True, result["stderr"] or result["stdout"], result["stdout"]
    return True, result["stdout"], result["stdout"]


# ── Tools ────────────────────────────────────────────────────────────────


@mcp.tool()
async def openeye_list() -> str:
    """List available and downloaded vision AI models as JSON."""
    result = await run_cli("list", "--json", timeout=30)
    if result["returncode"] != 0:
        return f"Error: {result['stderr']}"
    return result["stdout"] or result["stderr"]


@mcp.tool()
async def openeye_pull(model: str, ctx: Context | None = None) -> str:
    """Download a vision AI model's weights. Reports download progress.

    Args:
        model: Model key, e.g. 'yolov8', 'depth-anything', 'grounding-dino'.
    """
    async with ProgressReporter(ctx, PULL_STAGES) as progress:
        result = await run_cli_streaming(
            "pull", model, timeout=1800, on_output=progress.on_output
        )
    stdout = _strip_progress(result["stdout"])
    stderr = _strip_progress(result["stderr"])
    if result["returncode"] != 0:
        return f"Error: {stderr or stdout}"
    return stdout or stderr or f"Model '{model}' pulled successfully."


@_content_tool()
async def openeye_run(
    model: str,
    image: str | None = None,
    prompt: str | None = None,
    pretty: bool = False,
    image_path: str | None = None,
    image_url: str | None = None,
    image_base64: str | None = None,
    confidence: float | None = None,
    annotate: bool = False,
) -> str | Content:
    """Run a local model on one image and return the result as JSON.

    Give exactly one image source: image_path (or its alias image), image_url
    (public http/https, fetched with a 20 MB cap) or image_base64 (raw base64
    or a data: URL).

    Args:
        model: Model key, e.g. 'yolov8'.
        image: Path to an image file (same as image_path).
        prompt: Optional text prompt (for open-vocab models like grounding-dino).
        pretty: If true, return a human-readable summary instead of JSON.
        image_path: Path to an image file.
        image_url: http(s) URL of an image.
        image_base64: Base64-encoded image bytes, or a data:image/...;base64 URL.
        confidence: Minimum confidence 0-1 for returned objects.
        annotate: Also return a PNG with boxes/masks drawn (depth models
            return the depth map).
    """
    if image and image_path:
        return "Error: give image or image_path, not both."
    try:
        async with resolved_image(image_path or image, image_url, image_base64) as path:
            ok, text, raw = await _run_local(
                model, path, prompt=prompt, confidence=confidence, pretty=pretty
            )
            if not ok or not annotate:
                return text
            return _with_image(text, await _annotated(path, raw))
    except ImageInputError as e:
        return f"Error: {e}"


@mcp.tool()
async def openeye_serve(model: str, port: int = 8000) -> str:
    """Start the OpenEye inference server in the background.

    Args:
        model: Model key to serve.
        port: Port to listen on (default 8000).
    """
    args = ["serve", model, "--port", str(port)]
    log_path = _serve_log_path(port)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Send output to a log file rather than PIPEs: nothing drains pipes once
    # this tool returns, so a chatty server would block on a full buffer.
    with open(log_path, "wb") as log:
        proc = await asyncio.create_subprocess_exec(
            openeye_binary(),
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=log,
            stderr=asyncio.subprocess.STDOUT,
        )
    # Wait briefly for startup, then return
    try:
        await asyncio.wait_for(proc.wait(), timeout=3)
    except asyncio.TimeoutError:
        # Still running — good. Record it so openeye_stop can find it by PID.
        try:
            _servers.record(proc, port=port, model=model, log=log_path)
        except OSError:
            pass
        return (
            f"Server started on port {port} (PID {proc.pid}). "
            f"Logs: {log_path}. Use openeye_health to verify and "
            "openeye_stop to stop it."
        )
    # If it exited within 3s, it likely failed
    output = _tail(log_path)
    return (
        f"Server exited immediately (code {proc.returncode}). "
        f"Error: {output or '(no output)'}\nLogs: {log_path}"
    )


def _serve_log_path(port: int) -> Path:
    from openeye_ai import config

    return config.OPENEYE_HOME / "logs" / f"serve-{port}.log"


def _tail(path: Path, max_chars: int = 2000) -> str:
    try:
        text = path.read_text(errors="replace", encoding="utf-8")
    except OSError:
        return ""
    return text[-max_chars:].strip()


@mcp.tool()
async def openeye_health(port: int = 8000) -> str:
    """Check if the OpenEye server is healthy.

    Args:
        port: Server port (default 8000).
    """
    import httpx

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"http://localhost:{port}/health", timeout=5)
            return resp.text
    except httpx.ConnectError:
        return f"Error: Cannot connect to server on port {port}. Is it running?"
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
async def openeye_bench(model: str, runs: int = 10, ctx: Context | None = None) -> str:
    """Benchmark a model's inference speed. Reports progress while it runs.

    Args:
        model: Model key to benchmark.
        runs: Number of inference runs (default 10).
    """
    async with ProgressReporter(ctx, BENCH_STAGES) as progress:
        result = await run_cli_streaming(
            "bench",
            model,
            "--runs",
            str(runs),
            timeout=600,
            on_output=progress.on_output,
        )
    if result["returncode"] != 0:
        return f"Error: {result['stderr'] or result['stdout']}"
    return result["stdout"] or result["stderr"]


@mcp.tool()
async def openeye_remove(model: str) -> str:
    """Remove a downloaded model's weights from disk.

    Args:
        model: Model key to remove.
    """
    # Pipe 'y' to auto-confirm the deletion prompt
    result = await run_cli("remove", model, timeout=30, stdin_data="y\n")
    if result["returncode"] != 0:
        return f"Error: {result['stderr']}"
    return result["stdout"] or result["stderr"] or f"Model '{model}' removed."


@mcp.tool()
async def openeye_nebius_stats(port: int = 8000) -> str:
    """Get Nebius VLM usage statistics from the running server.

    Args:
        port: Port the server listens on (the one passed to openeye_serve).
    """
    result = await run_cli(
        "nebius-stats", "--server", f"http://localhost:{port}", timeout=15
    )
    if result["returncode"] != 0:
        return f"Error: {result['stderr']}"
    return result["stdout"] or result["stderr"]


@mcp.tool()
async def openeye_stop(
    port: int | None = None, pid: int | None = None, any_session: bool = False
) -> str:
    """Stop a server that openeye_serve started.

    Only servers recorded by openeye_serve are ever signalled, by PID, after
    checking the PID still belongs to that server. Use openeye_servers to see
    them.

    Args:
        port: Port of the server to stop.
        pid: PID of the server to stop (alternative to port).
        any_session: Also stop servers started by another OpenEye MCP session
            (for example one left running after the client restarted).
    """
    if port is None and pid is None:
        return "Error: give the port (or pid) of the server to stop."
    lines = await _servers.stop(port=port, pid=pid, any_session=any_session)
    if not lines:
        target = f"port {port}" if port is not None else f"PID {pid}"
        return (
            f"No server started by openeye_serve is running on {target}. "
            "Servers started some other way are not stopped by this tool."
        )
    return "\n".join(lines)


@mcp.tool()
async def openeye_servers(check_health: bool = True) -> str:
    """List servers started by openeye_serve, with port, model, PID and health.

    Args:
        check_health: Also call each server's /health endpoint (default true).
    """
    rows = await _servers.list_servers(check_health=check_health)
    return json.dumps({"servers": rows}, indent=2)


async def _detect_on_image(
    image: Path,
    model: str,
    *,
    prompt: str | None,
    confidence: float | None,
) -> tuple[bool, str]:
    """Run a local model, or the hosted API when model == 'api'."""
    if model == HOSTED_MODEL:
        text = await _api_call(
            "POST",
            "/v1/detect",
            image=str(image),
            data={"confidence": str(confidence if confidence is not None else 0.25)},
        )
        return not text.startswith("Error"), text
    ok, text, _ = await _run_local(model, image, prompt=prompt, confidence=confidence)
    return ok, text


async def _capture_and_detect(
    img: Any,
    source_info: dict,
    *,
    model: str | None,
    prompt: str | None,
    confidence: float | None,
    annotate: bool,
) -> str | Content:
    import tempfile

    if not model:
        meta = {**source_info, "width": img.width, "height": img.height}
        return [
            TextContent(type="text", text=json.dumps(meta, indent=2)),
            _image_block(await asyncio.to_thread(to_png, img)),
        ]

    # The hosted API takes JPEG/PNG under 4 MB; JPEG keeps big screens small.
    hosted = model == HOSTED_MODEL
    suffix = ".jpg" if hosted else ".png"
    fd, name = tempfile.mkstemp(prefix="openeye-capture-", suffix=suffix)
    os.close(fd)
    path = Path(name)
    try:
        if hosted:
            from openeye_ai.mcp.images import _downscale

            small = _downscale(img, 2048)
            await asyncio.to_thread(small.save, path, "JPEG", quality=90)
        else:
            await asyncio.to_thread(img.save, path, "PNG")
        ok, text = await _detect_on_image(
            path, model, prompt=prompt, confidence=confidence
        )
        if not ok:
            return text
        try:
            result = json.loads(text)
        except ValueError:
            result = None
        if isinstance(result, dict):
            result["capture"] = source_info
            text = json.dumps(result, indent=2 if hosted else None)
        if not annotate:
            return text
        return _with_image(text, await _annotated(path, text))
    finally:
        path.unlink(missing_ok=True)


@_content_tool()
async def openeye_screenshot_detect(
    model: str | None = "yolov8",
    region: list[int] | None = None,
    display: int = 0,
    prompt: str | None = None,
    confidence: float | None = None,
    annotate: bool = True,
) -> str | Content:
    """Capture the screen (or a region) and run a vision model on it.

    Returns the model's JSON plus, with annotate, the screenshot with boxes
    drawn. Uses mss if installed (pip install "openeye-sh[screen]"), else
    Pillow's ImageGrab, else macOS screencapture. On macOS the app running
    this MCP server needs Screen Recording permission; without it macOS
    returns only the desktop wallpaper.

    Args:
        model: Local model key (e.g. 'yolov8', 'grounding-dino'), 'api' for
            the hosted detector (1 credit), or null to only return the
            screenshot.
        region: [x, y, width, height] to capture, in screen points relative
            to the chosen display. Default: the whole screen.
        display: 0 = all displays, 1 = main display, 2 = second, ...
        prompt: Text prompt for open-vocabulary models (grounding-dino).
        confidence: Minimum confidence 0-1 for returned objects.
        annotate: Return an annotated PNG alongside the JSON (default true).
    """
    from openeye_ai.mcp.capture import CaptureError, grab_screen

    try:
        img, backend = await asyncio.to_thread(grab_screen, region, display)
    except CaptureError as e:
        return f"Error: {e}"
    info = {"type": "screen", "backend": backend, "display": display}
    if region:
        info["region"] = region
    return await _capture_and_detect(
        img,
        info,
        model=model,
        prompt=prompt,
        confidence=confidence,
        annotate=annotate,
    )


@_content_tool()
async def openeye_camera_snapshot(
    source: str = "0",
    model: str | None = None,
    prompt: str | None = None,
    confidence: float | None = None,
    annotate: bool = True,
) -> str | Content:
    """Grab one frame from a camera and optionally run a vision model on it.

    Needs OpenCV (pip install "openeye-sh[camera]"). On macOS the app running
    this MCP server needs Camera permission.

    Args:
        source: Camera index ('0', '1', ...) or an rtsp://, http:// or
            https:// stream URL.
        model: Local model key, 'api' for the hosted detector (1 credit), or
            null (default) to just return the frame.
        prompt: Text prompt for open-vocabulary models (grounding-dino).
        confidence: Minimum confidence 0-1 for returned objects.
        annotate: Return an annotated PNG alongside the JSON (default true).
    """
    from openeye_ai.mcp.capture import (
        CaptureError,
        grab_camera_frame,
        parse_camera_source,
    )

    try:
        src = parse_camera_source(source)
        img, info = await asyncio.wait_for(
            asyncio.to_thread(grab_camera_frame, src), timeout=30
        )
    except CaptureError as e:
        return f"Error: {e}"
    except asyncio.TimeoutError:
        return "Error: camera did not return a frame within 30s."
    return await _capture_and_detect(
        img,
        {"type": "camera", **info},
        model=model,
        prompt=prompt,
        confidence=confidence,
        annotate=annotate,
    )


# ── Observation memory (agent loop) ──────────────────────────────────────


def _memory_path() -> Path:
    """The agent's SQLite memory, resolved at call time (follows OPENEYE_HOME).

    OPENEYE_MEMORY_DB (or the older OPENEYE_MEMORY_PATH) overrides it.
    """
    from openeye_ai.memory import store

    env = os.environ.get("OPENEYE_MEMORY_DB") or os.environ.get("OPENEYE_MEMORY_PATH")
    return Path(env).expanduser() if env else store._default_db_path()


def _memory_exists(path: Path) -> bool:
    """A database, or a legacy JSONL file the store will migrate on first use."""
    if path.suffix == ".jsonl":
        return path.exists() or path.with_suffix(".db").exists()
    from openeye_ai.memory.store import LEGACY_JSONL_NAME

    return path.exists() or path.with_name(LEGACY_JSONL_NAME).exists()


@mcp.tool()
async def openeye_recall(
    query: str = "",
    time_range: str | None = None,
    significance_min: float = 0.0,
    limit: int = 10,
    summarize: bool = False,
    question: str | None = None,
) -> str:
    """Search the observations the OpenEye agent loop has stored in memory.

    Two modes, sharing the local SQLite memory with `openeye agent recall`:
    - question: a natural-language question ("when was the red mug last
      seen?", "what did you see in the last hour?"), answered by semantic
      search with label and time filters. Returns an answer plus the hits.
    - query: keywords matched against each observation's scene summary,
      change description and tags; most recent first.

    Args:
        question: Natural-language question (takes precedence over query).
        query: Space-separated keywords; empty matches everything.
        time_range: last_5m, last_15m, last_1h, last_6h, last_24h or last_7d.
        significance_min: Only observations at least this significant (0-1).
        limit: Maximum observations to return (1-100, default 10).
        summarize: Return a compact one-line-per-observation text instead of JSON.
    """
    from openeye_ai.memory.store import _TIME_RANGES, ObservationMemoryStore
    from openeye_ai.schema import RecallQuery

    if time_range and time_range not in _TIME_RANGES:
        return f"Error: time_range must be one of {', '.join(_TIME_RANGES)}."
    if not 0.0 <= significance_min <= 1.0:
        return "Error: significance_min must be between 0 and 1."
    limit = max(1, min(limit, 100))
    path = _memory_path()
    if not _memory_exists(path):
        return json.dumps(
            {
                "observations": [],
                "query": question or query,
                "total_matches": 0,
                "note": f"No memory at {path}. Run `openeye agent run` to "
                "start storing observations.",
            }
        )
    if question:
        try:
            store = ObservationMemoryStore(path)
            answer = await asyncio.to_thread(store.ask, question, limit=limit)
        except Exception as e:
            return f"Error: could not read {path}: {e}"
        finally:
            with contextlib.suppress(Exception):
                store.close()
        return json.dumps(answer.to_dict(), indent=2, default=str)
    q = RecallQuery(
        query=query,
        time_range=time_range,
        significance_min=significance_min,
        limit=limit,
    )
    try:
        store = ObservationMemoryStore(path)
        result = await asyncio.to_thread(store.recall, q)
    except Exception as e:
        return f"Error: could not read {path}: {e}"
    if summarize:
        header = (
            f"{result.total_matches} match(es); showing {len(result.observations)}."
        )
        return header + "\n" + store.summarize(result.observations)
    return result.model_dump_json(indent=2)


def _memory_stats(path: Path) -> dict:
    from collections import Counter
    from datetime import datetime, timedelta, timezone

    from openeye_ai.memory.store import ObservationMemoryStore
    from openeye_ai.schema import Observation

    stats: dict[str, Any] = {"path": str(path), "exists": _memory_exists(path)}
    if not stats["exists"]:
        stats["observations"] = 0
        return stats
    store = ObservationMemoryStore(path)
    try:
        obs: list[Observation] = store._load_all()
    finally:
        store.close()
    if store.path.exists():
        stats["path"] = str(store.path)
        stats["size_bytes"] = store.path.stat().st_size
    stats["observations"] = len(obs)
    if not obs:
        return stats

    def ts(o: Observation) -> datetime | None:
        try:
            t = datetime.fromisoformat(o.timestamp.replace("Z", "+00:00"))
        except ValueError:
            return None
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)

    times = sorted(t for t in (ts(o) for o in obs) if t)
    if times:
        stats["first"] = times[0].isoformat()
        stats["last"] = times[-1].isoformat()
        now = datetime.now(timezone.utc)
        stats["recent"] = {
            name: sum(1 for t in times if t >= now - delta)
            for name, delta in (
                ("last_1h", timedelta(hours=1)),
                ("last_24h", timedelta(hours=24)),
                ("last_7d", timedelta(days=7)),
            )
        }
    sig = [o.significance for o in obs]
    stats["significance"] = {
        "mean": round(sum(sig) / len(sig), 3),
        "max": max(sig),
        "at_least_0.5": sum(1 for v in sig if v >= 0.5),
    }
    labels = Counter(d.label for o in obs for d in o.detections)
    tags = Counter(t for o in obs for t in o.tags)
    stats["top_labels"] = dict(labels.most_common(10))
    stats["top_tags"] = dict(tags.most_common(10))
    return stats


@mcp.tool()
async def openeye_memory_stats() -> str:
    """Summarise the agent's observation memory: count, time span, top labels and tags."""
    path = _memory_path()
    try:
        stats = await asyncio.to_thread(_memory_stats, path)
    except OSError as e:
        return f"Error: could not read {path}: {e}"
    return json.dumps(stats, indent=2)


# ── Hosted API (https://openeye.sh/v1) ───────────────────────────────────


def _api_url() -> str:
    return os.environ.get("OPENEYE_API_URL", "https://openeye.sh").rstrip("/")


async def _api_call(
    method: str,
    path: str,
    *,
    image: str | None = None,
    data: dict | None = None,
    params: dict | None = None,
    timeout: float = 60,
    auth: bool = True,
) -> str:
    """Call the hosted API and return the JSON response (or an error) as text."""
    import httpx

    key = os.environ.get("OPENEYE_API_KEY", "")
    headers = {"User-Agent": f"openeye-mcp/{__version__}"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    elif auth:
        return (
            "Error: OPENEYE_API_KEY is not set. Create a key at "
            "https://openeye.sh/dashboard/settings/api-keys and add it to the "
            "MCP server's environment."
        )

    files = None
    if image is not None:
        path_obj = Path(image).expanduser()
        if not path_obj.is_file():
            return f"Error: image not found: {path_obj}"
        from openeye_ai.utils.redaction import redact_outgoing

        # Governance: blur faces/plates before the image leaves this machine
        # when a visual_redaction policy is active (OPENEYE_GOVERNANCE_CONFIG).
        files = {"file": (path_obj.name, redact_outgoing(path_obj.read_bytes()))}

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.request(
                method,
                f"{_api_url()}{path}",
                headers=headers,
                files=files,
                data=data,
                params=params,
            )
    except httpx.HTTPError as e:
        return f"Error: could not reach {_api_url()}: {e}"

    if resp.status_code >= 400:
        try:
            detail = resp.json().get("error", resp.text)
        except ValueError:
            detail = resp.text
        return f"Error {resp.status_code}: {detail}"
    return json.dumps(resp.json(), indent=2)


@_content_tool()
async def openeye_api_detect(
    image_path: str | None = None,
    confidence: float = 0.25,
    image_url: str | None = None,
    image_base64: str | None = None,
    annotate: bool = False,
    model: str | None = None,
    prompt: str | None = None,
) -> str | Content:
    """Detect objects in an image with the hosted OpenEye API (1 credit; 3 with prompt).

    Returns JSON with objects (label, confidence, bbox normalized 0-1 as
    x, y, w, h), image size and inference time. Give exactly one of
    image_path, image_url or image_base64 (JPEG or PNG under 4 MB).

    Args:
        image_path: Path to a local image.
        confidence: Minimum confidence 0-1 (default 0.25).
        image_url: Public http(s) URL of an image.
        image_base64: Base64-encoded image bytes, or a data:image/...;base64 URL.
        annotate: Also return a PNG with the boxes drawn.
        model: Hosted detector id (see openeye_api_models); default rfdetr-nano.
        prompt: Comma-separated labels for open-vocabulary detection.
    """
    data = {"confidence": str(confidence)}
    if model:
        data["model"] = model
    if prompt:
        data["prompt"] = prompt
    try:
        async with resolved_image(
            image_path, image_url, image_base64, max_bytes=HOSTED_MAX_BYTES
        ) as path:
            text = await _api_call("POST", "/v1/detect", image=str(path), data=data)
            if not annotate or text.startswith("Error"):
                return text
            return _with_image(text, await _annotated(path, text))
    except ImageInputError as e:
        return f"Error: {e}"


@mcp.tool()
async def openeye_api_describe(
    image_path: str | None = None,
    prompt: str = "Describe what you see in this image.",
    image_url: str | None = None,
    image_base64: str | None = None,
) -> str:
    """Describe an image or answer a question about it with the hosted API (3 credits).

    Give exactly one of image_path, image_url or image_base64 (JPEG or PNG
    under 4 MB).

    Args:
        image_path: Path to a local image.
        prompt: Question or instruction for the vision-language model.
        image_url: Public http(s) URL of an image.
        image_base64: Base64-encoded image bytes, or a data:image/...;base64 URL.
    """
    try:
        async with resolved_image(
            image_path, image_url, image_base64, max_bytes=HOSTED_MAX_BYTES
        ) as path:
            return await _api_call(
                "POST",
                "/v1/describe",
                image=str(path),
                data={"prompt": prompt},
                timeout=120,
            )
    except ImageInputError as e:
        return f"Error: {e}"


async def _hosted_image_task(
    endpoint: str,
    image_path: str | None,
    image_url: str | None,
    image_base64: str | None,
    data: dict | None = None,
    timeout: float = 120,
) -> str:
    try:
        async with resolved_image(
            image_path, image_url, image_base64, max_bytes=HOSTED_MAX_BYTES
        ) as path:
            return await _api_call(
                "POST", endpoint, image=str(path), data=data or {}, timeout=timeout
            )
    except ImageInputError as e:
        return f"Error: {e}"


@mcp.tool()
async def openeye_api_depth(
    image_path: str | None = None,
    image_url: str | None = None,
    image_base64: str | None = None,
) -> str:
    """Monocular depth with the hosted API (2 credits).

    Returns depth statistics and a base64 PNG depth map (brighter = closer,
    relative not metric). Give exactly one of image_path, image_url or
    image_base64.
    """
    return await _hosted_image_task("/v1/depth", image_path, image_url, image_base64)


@mcp.tool()
async def openeye_api_segment(
    image_path: str | None = None,
    image_url: str | None = None,
    image_base64: str | None = None,
    boxes: list[dict] | None = None,
    points: list[dict] | None = None,
) -> str:
    """SAM 2 segmentation with the hosted API (4 credits).

    Args:
        boxes: Optional prompts [{x, y, w, h}] normalized 0-1 (same as detect bboxes).
        points: Optional prompts [{x, y, label}] normalized 0-1; label 1 = foreground, 0 = background.
        With neither, segments everything.
    """
    data = {}
    if boxes:
        data["boxes"] = json.dumps(boxes)
    if points:
        data["points"] = json.dumps(points)
    return await _hosted_image_task(
        "/v1/segment", image_path, image_url, image_base64, data
    )


@mcp.tool()
async def openeye_api_ocr(
    image_path: str | None = None,
    image_url: str | None = None,
    image_base64: str | None = None,
) -> str:
    """Read text in an image with the hosted API (2 credits): lines with boxes and confidences."""
    return await _hosted_image_task("/v1/ocr", image_path, image_url, image_base64)


@mcp.tool()
async def openeye_api_embed(
    image_path: str | None = None,
    image_url: str | None = None,
    image_base64: str | None = None,
    texts: list[str] | None = None,
) -> str:
    """CLIP embeddings for an image and/or texts with the hosted API (1 credit per input).

    Give at most one image source; texts is an optional list of strings embedded
    in the same space (useful for zero-shot matching).
    """
    data = {"texts": json.dumps(texts)} if texts else {}
    if not (image_path or image_url or image_base64):
        if not texts:
            return "Error: give an image, texts, or both"
        return await _api_call("POST", "/v1/embed", data=data, timeout=60)
    return await _hosted_image_task(
        "/v1/embed", image_path, image_url, image_base64, data
    )


@mcp.tool()
async def openeye_api_models() -> str:
    """List hosted API models, their credit cost and whether each is available."""
    return await _api_call("GET", "/v1/models", timeout=15, auth=False)


@mcp.tool()
async def openeye_api_usage(days: int = 30) -> str:
    """Show the hosted API credit balance and usage for the last N days.

    Args:
        days: Period to report, 1-365 (default 30).
    """
    return await _api_call("GET", "/v1/usage", params={"days": days}, timeout=15)


# ── Entry point ──────────────────────────────────────────────────────────


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
