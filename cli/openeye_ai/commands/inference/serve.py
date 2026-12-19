"""Serve command — FastAPI inference server."""

from __future__ import annotations

import os
import signal
import time

import typer
from rich import print as rprint

from openeye_ai._cli_helpers import console, dependency_error, warmup_adapter
from openeye_ai.config import MODELS_DIR
from openeye_ai.registry import get_adapter, get_model_info, is_downloaded

_PUBLIC_HOSTS = ("0.0.0.0", "::", "[::]")


def _split_models(spec: str) -> list[str]:
    names: list[str] = []
    for part in spec.split(","):
        name = part.strip()
        if name and name not in names:
            names.append(name)
    return names


def _load_adapter(model: str):
    """Load ``model`` from MODELS_DIR. Raises on failure (used for lazy loads)."""
    info = get_model_info(model)
    if not is_downloaded(model):
        raise RuntimeError(f"Model '{model}' not downloaded. Run: openeye pull {model}")
    adapter = get_adapter(model)
    adapter.load(MODELS_DIR / model)
    return adapter, info


def serve(
    model: str = typer.Argument(
        help="Model to serve, or several comma-separated (yolov8,sam2,depth-anything). "
        "The first is the default and loads at startup; the others load on first request."
    ),
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        help="Bind host. Use 0.0.0.0 to accept connections from other machines "
        "(set --api-key when you do).",
    ),
    port: int = typer.Option(8000, "--port", help="Bind port"),
    demo: bool = typer.Option(
        False, "--demo", help="Demo mode: warm up model, show live status bar"
    ),
    vlm_model: str | None = typer.Option(
        None,
        "--vlm-model",
        help="VLM model ID for perception (e.g. qwen/qwen3.5-9b, nvidia/nemotron-3.5-super-vl:free)",
    ),
    vlm_provider: str | None = typer.Option(
        None,
        "--vlm-provider",
        help="VLM provider: nebius, openrouter, or local ollama / llamacpp / mlx",
    ),
    cortex_llm: str | None = typer.Option(
        None,
        "--cortex-llm",
        help="Cortex LLM model ID for reasoning (e.g. z-ai/glm-5-turbo, openai/gpt-5.4)",
    ),
    max_loaded: int | None = typer.Option(
        None,
        "--max-loaded",
        min=1,
        help="Max models resident at once; least recently used idle models are "
        "evicted (the default model stays). Default: no limit.",
    ),
    max_batch: int = typer.Option(
        1,
        "--max-batch",
        min=1,
        help="Dynamic batching: coalesce up to N concurrent requests for the same "
        "model into one predict_batch call. 1 = off.",
    ),
    batch_window_ms: float = typer.Option(
        5.0,
        "--batch-window-ms",
        min=0.0,
        help="How long a batch waits to fill (with --max-batch > 1).",
    ),
    api_key: str | None = typer.Option(
        None,
        "--api-key",
        envvar="OPENEYE_SERVER_API_KEY",
        help="Require this key (Authorization: Bearer / X-API-Key, or ?token= on "
        "WebSockets) on every route except /health.",
    ),
    job_workers: int = typer.Option(
        2, "--job-workers", min=1, help="Async jobs (POST /jobs) run at once."
    ),
    webhook_secret: str | None = typer.Option(
        None,
        "--webhook-secret",
        envvar="OPENEYE_WEBHOOK_SECRET",
        help="Sign job webhooks: X-OpenEye-Signature = sha256 HMAC of '<timestamp>.<body>'.",
    ),
    webhook_allow_private: bool = typer.Option(
        False,
        "--webhook-allow-private",
        help="Allow job webhooks to private/loopback addresses (refused by default).",
    ),
    source: list[str] | None = typer.Option(
        None,
        "--source",
        help="Ingest a video source continuously and broadcast results on "
        "/ws/streams: rtsp://..., http(s)://... (MJPEG/HLS), a file, or a "
        "camera index. Repeatable.",
    ),
    source_fps: float | None = typer.Option(
        None, "--source-fps", min=0.1, help="Inference rate cap per stream (default 5)."
    ),
    grpc_port: int | None = typer.Option(
        None,
        "--grpc-port",
        help="Also serve gRPC (Predict, Health, StreamPredict) on this port. "
        "Needs: pip install 'openeye-sh[grpc]'",
    ),
    config: str | None = typer.Option(
        None,
        "--config",
        help="YAML/JSON config file (runtime keys + optional 'server' section). "
        "Re-read on POST /config/reload (any OS) or SIGHUP (macOS/Linux).",
    ),
) -> None:
    """Start a FastAPI server with REST API, WebSocket, and browser dashboard."""
    if port < 1 or port > 65535:
        rprint(f"[red]Invalid port {port}. Must be between 1 and 65535.[/red]")
        raise typer.Exit(code=1)
    if grpc_port is not None and not (1 <= grpc_port <= 65535):
        rprint(f"[red]Invalid --grpc-port {grpc_port}.[/red]")
        raise typer.Exit(code=1)

    import uvicorn
    from rich.panel import Panel

    from openeye_ai.server.app import create_app

    models = _split_models(model)
    if not models:
        rprint("[red]No model given.[/red]")
        raise typer.Exit(code=1)
    model = models[0]

    infos: dict[str, dict] = {}
    for name in models:
        try:
            infos[name] = get_model_info(name)
        except KeyError as e:
            rprint(f"[red]{e}[/red]")
            raise typer.Exit(code=1)
        if not is_downloaded(name):
            rprint(
                f"[yellow]Model '{name}' not downloaded. Run: openeye pull {name}[/yellow]"
            )
            raise typer.Exit(code=1)
    info = infos[model]

    if grpc_port is not None:
        try:
            import grpc  # noqa: F401
        except ImportError:
            rprint(
                "[red]--grpc-port needs grpcio: pip install 'openeye-sh[grpc]'[/red]"
            )
            raise typer.Exit(code=1)

    model_dir = MODELS_DIR / model

    try:
        adapter = get_adapter(model)
    except ImportError as e:
        dependency_error(model, e)

    with console.status(f"[bold]Loading {info['name']}...[/bold]"):
        try:
            adapter.load(model_dir)
        except ImportError as e:
            dependency_error(model, e)
        except Exception as e:
            rprint(f"[red]Failed to load model: {e}[/red]")
            raise typer.Exit(code=1)

    if demo:
        try:
            with console.status("[bold]Warming up model (demo mode)...[/bold]"):
                warmup_adapter(adapter, model)
        except Exception as e:
            rprint(f"[yellow]Warm-up failed ({e}), continuing anyway...[/yellow]")

    if vlm_provider:
        import os

        from openeye_ai.vlm.providers import normalize_provider

        try:
            os.environ["OPENEYE_VLM_PROVIDER"] = normalize_provider(vlm_provider)
        except ValueError as e:
            rprint(f"[red]{e}[/red]")
            raise typer.Exit(code=1)

    fastapi_app = create_app(
        adapter=adapter,
        model_name=model,
        model_info=info,
        vlm_model=vlm_model,
        cortex_llm=cortex_llm,
        models=models,
        loader=_load_adapter,
        model_infos=infos,
        model_info_fn=get_model_info,
        max_loaded=max_loaded,
        max_batch=max_batch,
        batch_window_ms=batch_window_ms,
        api_key=api_key,
        job_workers=job_workers,
        webhook_secret=webhook_secret,
        webhook_allow_private=webhook_allow_private,
        sources=list(source or []),
        source_fps=source_fps,
        grpc_port=grpc_port,
        # gRPC listens on the same interface as HTTP
        grpc_host=f"[{host}]" if ":" in host and not host.startswith("[") else host,
        config_path=config,
    )

    state = fastapi_app.state.server
    if config:
        try:
            state.reload_config_file()
        except Exception as e:
            rprint(f"[red]Cannot apply --config {config}: {e}[/red]")
            raise typer.Exit(code=1)
        _install_sighup(state)

    if host in _PUBLIC_HOSTS and not api_key:
        console.print(
            "[bold yellow]Warning:[/bold yellow] binding to "
            f"{host} without an API key: anyone who can reach this machine can "
            "use the server. Set --api-key (or OPENEYE_SERVER_API_KEY), or bind "
            "--host 127.0.0.1."
        )

    banner = (
        f"[bold green]* {info['name']}[/bold green] ready on "
        f"[bold]http://{host}:{port}[/bold]\n"
        f"  [dim]Dashboard[/dim]  -> http://localhost:{port}/\n"
        f"  [dim]API[/dim]       -> http://localhost:{port}/predict  "
        f"[dim](docs: /docs)[/dim]\n"
        f"  [dim]WebSocket[/dim] -> ws://localhost:{port}/ws\n"
        f"  [dim]Metrics[/dim]   -> http://localhost:{port}/metrics"
    )
    if len(models) > 1:
        lazy = ", ".join(models[1:])
        banner += (
            f"\n  [dim]Models[/dim]    -> {model} (default), {lazy} (on first request)"
        )
        if max_loaded:
            banner += f" [dim]max loaded {max_loaded}[/dim]"
    if max_batch > 1:
        banner += (
            f"\n  [dim]Batching[/dim]  -> up to {max_batch} per {batch_window_ms:g} ms"
        )
    if source:
        banner += f"\n  [dim]Streams[/dim]   -> {len(source)} source(s), results on ws://localhost:{port}/ws/streams"
    if grpc_port is not None:
        banner += f"\n  [dim]gRPC[/dim]      -> {host}:{grpc_port}"
    if api_key:
        banner += "\n  [dim]Auth[/dim]      -> API key required (except /health)"
    if config:
        reload_hint = (
            f"kill -HUP {os.getpid()} or POST /config/reload"
            if hasattr(signal, "SIGHUP")
            else "POST /config/reload"  # Windows has no SIGHUP
        )
        banner += f"\n  [dim]Config[/dim]    -> {config} (reload: {reload_hint})"
    if demo:
        banner += (
            "\n  [bold yellow]Demo mode[/bold yellow] -- model is warm, zero cold-start"
        )
    console.print(
        Panel(banner, title="[bold]OpenEye Server[/bold]", border_style="green")
    )

    if not demo:
        uvicorn.run(fastapi_app, host=host, port=port, log_level="info")
    else:
        _run_demo_mode(fastapi_app, host, port, model, console)


def _install_sighup(state) -> None:
    """Re-read --config on SIGHUP. Installed only with --config, so without it
    SIGHUP keeps its default (terminate on terminal hang-up). Windows has no
    SIGHUP: there POST /config/reload is the way to reload."""
    if not hasattr(signal, "SIGHUP"):
        return

    def _reload():
        try:
            applied = state.reload_config_file()
            console.print(f"[green]Config reloaded[/green] {applied}")
        except Exception as e:
            console.print(f"[red]Config reload failed: {e}[/red]")

    def _handler(signum, frame):
        loop = state.loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(_reload)
        else:
            _reload()

    signal.signal(signal.SIGHUP, _handler)


def _run_demo_mode(fastapi_app, host: str, port: int, model: str, console) -> None:
    """Run uvicorn in a background thread with a live Rich status bar."""
    import threading

    import uvicorn
    from rich.live import Live
    from rich.panel import Panel
    from rich.text import Text

    from openeye_ai.server.metrics import ACTIVE_CONNECTIONS, REQUEST_COUNT

    server_start = time.monotonic()
    server_config = uvicorn.Config(
        fastapi_app,
        host=host,
        port=port,
        log_level="info",
    )
    server = uvicorn.Server(server_config)

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    def _format_uptime(seconds: float) -> str:
        h, rem = divmod(int(seconds), 3600)
        m, s = divmod(rem, 60)
        if h > 0:
            return f"{h}h {m:02d}m {s:02d}s"
        return f"{m}m {s:02d}s"

    def _get_total_requests() -> int:
        total = 0.0
        try:
            for sample in REQUEST_COUNT.collect()[0].samples:
                total += sample.value
        except Exception:
            pass
        return int(total)

    def _get_active_connections() -> int:
        try:
            return int(ACTIVE_CONNECTIONS._value.get())
        except Exception:
            return 0

    try:
        with Live(console=console, refresh_per_second=2) as live:
            while server_thread.is_alive():
                elapsed = time.monotonic() - server_start
                total_reqs = _get_total_requests()
                active_conns = _get_active_connections()

                conn_style = "bold green" if active_conns > 0 else "dim"

                status_bar = Text.assemble(
                    ("  Uptime ", "dim"),
                    (_format_uptime(elapsed), "bold cyan"),
                    ("  |  Requests ", "dim"),
                    (f"{total_reqs:,}", "bold"),
                    ("  |  Connections ", "dim"),
                    (f"{active_conns}", conn_style),
                    ("  |  Model ", "dim"),
                    (model, "bold cyan"),
                    ("  |  ", "dim"),
                    ("LIVE", "bold green"),
                )

                live.update(
                    Panel(
                        status_bar,
                        title="[bold]OpenEye Server Status[/bold]",
                        border_style="green",
                    )
                )
                time.sleep(0.5)
    except KeyboardInterrupt:
        console.print("\n[dim]Shutting down server...[/dim]")
        server.should_exit = True
        server_thread.join(timeout=5)
