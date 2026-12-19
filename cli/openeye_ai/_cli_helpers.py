"""Shared CLI helpers — consoles, constants, and utility functions."""

from __future__ import annotations

import os
from pathlib import Path

import typer
from rich import print as rprint
from rich.console import Console

console = Console()
# Separate console for status/progress in commands whose primary output is JSON
# to stdout, so spinners don't corrupt piped output.
err_console = Console(stderr=True)

# ── Centralized server URLs ──────────────────────────────────────────
# All default ports/URLs in one place; each can be overridden by env var.

SERVER_URL = os.environ.get("OPENEYE_SERVER_URL", "http://localhost:8000")
API_URL = os.environ.get("OPENEYE_API_URL", "https://openeye.sh")
FLEET_URL = os.environ.get("OPENEYE_FLEET_URL", "http://localhost:8001")


# ── Backend sys.path helper ─────────────────────────────────────────


def ensure_backend_path(package: str = "perception") -> Path:
    """Make a backend/src package (``perception`` by default) importable.

    Uses the repo checkout's backend/src when present, otherwise the copy
    bundled in the wheel (perception and governance are bundled; fleet is not).
    Exits with a message when the package isn't available.
    """
    from openeye_ai._backend_path import backend_src, ensure_importable

    if ensure_importable(package):
        return backend_src(package)  # type: ignore[return-value]
    rprint(
        f"[red]This command needs the backend '{package}' package, which only ships in a "
        "source checkout.[/red] Clone https://github.com/aw3-technology/openeye.sh and "
        "run `pip install -e cli` from it."
    )
    raise typer.Exit(code=1)


_EXTRAS = {
    "yolov8": "yolo",
    "yolo26": "yolo",
    "depth-anything": "depth",
    "grounding-dino": "grounding",
    "sam2": "sam",
    "rfdetr": "rfdetr",
    "smolvla": "smolvla",
    "yolo26-pose": "yolo",
    "yolo26-cls": "yolo",
    "rapidocr": "ocr",
    "yunet": "face",
    "clip": "embedding",
    "grounded-sam2": "grounded-sam",
}

_DEMO_WARMUP_RUNS = 5


def warmup_adapter(adapter, name: str, runs: int = _DEMO_WARMUP_RUNS) -> float:
    """Run dummy inference passes to warm up the model. Returns mean latency in ms."""
    import time

    import numpy as np
    from PIL import Image

    arr = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
    test_img = Image.fromarray(arr)

    times: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        adapter.predict(test_img)
        times.append((time.perf_counter() - t0) * 1000)

    mean = sum(times) / len(times) if times else 0.0
    fps_str = f"{1000 / mean:.0f}" if mean > 0 else "∞"
    rprint(
        f"  [dim]Warm-up complete:[/dim] {runs} passes, "
        f"mean [bold cyan]{mean:.1f} ms[/bold cyan] "
        f"([bold cyan]{fps_str} FPS[/bold cyan])"
    )
    return mean


def _install_hint(extra: str) -> str:
    """Return install instructions that cover pip, pipx, and zsh quoting."""
    return (
        f'Install with: [bold]pip install "openeye-sh\\[{extra}]"[/bold]\n'
        f'  or (pipx): [bold]pipx install "openeye-sh\\[{extra}]" --force[/bold]\n'
        f"  [dim](Quotes required in zsh/fish due to bracket expansion)[/dim]"
    )


def dependency_error(model: str, exc: ImportError) -> None:
    extra = _EXTRAS.get(model, model)
    rprint(
        f"[red]Missing dependencies for '{model}': {exc.name or exc}[/red]\n"
        + _install_hint(extra)
    )
    raise typer.Exit(code=1)


# ── Centralised HTTP request with error handling ───────────────────


def http_request(
    method: str,
    url: str,
    *,
    timeout: int = 30,
    **kwargs,
):
    """Make an HTTP request with standardised CLI error handling.

    Wraps :func:`httpx.request` and translates connection errors,
    HTTP status errors, and timeouts into user-friendly Rich messages
    followed by ``typer.Exit(code=1)``.

    All *kwargs* are forwarded verbatim to ``httpx.request`` (e.g.
    ``headers``, ``json``, ``data``, ``files``, ``params``).

    Returns the :class:`httpx.Response` on success.
    """
    import httpx

    try:
        r = httpx.request(method, url, timeout=timeout, **kwargs)
        r.raise_for_status()
        return r
    except httpx.ConnectError:
        rprint(f"[red]Cannot connect to {url}[/red]")
        raise typer.Exit(code=1)
    except httpx.HTTPStatusError as exc:
        rprint(
            f"[red]Error {exc.response.status_code}: {exc.response.text[:200]}[/red]"
        )
        raise typer.Exit(code=1)
    except httpx.TimeoutException:
        rprint("[red]Error: Request timed out[/red]")
        raise typer.Exit(code=1)
