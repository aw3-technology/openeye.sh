"""Watch command — live camera feed with real-time detections."""

from __future__ import annotations

import collections
import contextlib
import json
import signal
import sys
import time

import typer
from rich import print as rprint
from rich.table import Table

from openeye_ai._cli_helpers import console
from openeye_ai.commands.inference.watch_helpers import (
    build_tracked_rows,
    init_safety_guardian,
    init_tracking,
    load_adapters,
    open_input_source,
    run_detections,
)
from openeye_ai.commands.inference.watch_safety import (
    build_safety_panel,
    build_zones_panel,
    print_session_summary,
)


def watch(
    models: str = typer.Option(
        "yolov8", "--models", "-m", help="Comma-separated model names"
    ),
    camera: int = typer.Option(0, "--camera", "-c", help="Camera index"),
    video: str | None = typer.Option(
        None, "--video", "-v", help="Video file path (fallback if camera fails)"
    ),
    safety: bool = typer.Option(
        False, "--safety", "-s", help="Enable Safety Guardian overlay"
    ),
    danger_m: float = typer.Option(
        0.5, "--danger-m", help="Danger zone threshold in metres (requires --safety)"
    ),
    caution_m: float = typer.Option(
        1.5, "--caution-m", help="Caution zone threshold in metres (requires --safety)"
    ),
    demo: bool = typer.Option(
        False, "--demo", help="Demo mode: warm up models for zero cold-start"
    ),
    track: bool = typer.Option(
        False,
        "--track",
        help="Track objects across frames (ByteTrack) and show track IDs",
    ),
    zone: list[str] | None = typer.Option(
        None,
        "--zone",
        help="Polygon zone NAME:x1,y1,x2,y2,x3,y3,... in 0-1 coords (repeatable; implies --track)",
    ),
    line: list[str] | None = typer.Option(
        None,
        "--line",
        help="Counting line NAME:x1,y1,x2,y2 in 0-1 coords (repeatable; implies --track)",
    ),
    zones_file: str | None = typer.Option(
        None, "--zones-file", help="YAML file with zones/lines (implies --track)"
    ),
    events: str | None = typer.Option(
        None, "--events", help="Append enter/exit/cross events to this JSONL file"
    ),
    json_out: bool = typer.Option(
        False,
        "--json",
        help="Print one JSON object per frame to stdout instead of the live TUI",
    ),
    rules: str | None = typer.Option(
        None, "--rules", help="Rules YAML: trigger webhooks/Slack/MQTT on detections"
    ),
    allow_shell: bool = typer.Option(
        False, "--allow-shell", help="Allow shell actions in --rules"
    ),
) -> None:
    """Live camera feed with real-time detections displayed in terminal."""
    if json_out:
        # Keep stdout clean for JSON lines: route banners/summary to stderr.
        json_stream = sys.stdout
        with contextlib.redirect_stdout(sys.stderr):
            _watch(**locals())
        return
    _watch(**locals())


def _watch(
    *,
    models: str,
    camera: int,
    video: str | None,
    safety: bool,
    danger_m: float,
    caution_m: float,
    demo: bool,
    track: bool,
    zone: list[str] | None,
    line: list[str] | None,
    zones_file: str | None,
    events: str | None,
    json_out: bool,
    rules: str | None = None,
    allow_shell: bool = False,
    json_stream=None,
) -> None:
    if camera < 0:
        rprint(f"[red]Invalid camera index {camera}. Must be >= 0.[/red]")
        raise typer.Exit(code=1)
    if safety and danger_m >= caution_m:
        rprint(
            f"[red]danger-m ({danger_m}) must be less than caution-m ({caution_m}).[/red]"
        )
        raise typer.Exit(code=1)

    from rich.columns import Columns
    from rich.console import Group
    from rich.live import Live
    from rich.markup import escape as rich_escape
    from rich.panel import Panel
    from rich.text import Text

    model_list = [m.strip() for m in models.split(",")]

    adapters = load_adapters(model_list, demo)
    guardian, _DetectedObject3D, _BBox2D, _Position3D = init_safety_guardian(
        safety, danger_m, caution_m
    )

    if (zone or line or zones_file or events) and not track:
        track = True
    pipeline = (
        init_tracking(
            zone_specs=zone, line_specs=line, zones_file=zones_file, events_path=events
        )
        if track
        else None
    )
    zones_active = pipeline is not None and pipeline.monitor.enabled
    recent_events: collections.deque[dict] = collections.deque(maxlen=6)
    track_ids_seen: set[int] = set()

    # Handle SIGTERM for graceful shutdown (e.g. systemd stop)
    def _sigterm_handler(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _sigterm_handler)

    from openeye_ai.rules.hook import make_rules_hook

    rules_hook = make_rules_hook(rules, allow_shell=allow_shell)

    cam, source_label = open_input_source(camera, video)

    model_label = ", ".join(model_list)
    header = (
        f"[bold green]* LIVE[/bold green]  "
        f"Models: [bold cyan]{model_label}[/bold cyan]  "
        f"Source: [dim]{source_label}[/dim]  "
        f"Press [bold]Ctrl+C[/bold] to stop"
    )
    if safety:
        header += "  [bold red]Safety[/bold red]"
    if demo:
        header += "  [bold yellow]Demo[/bold yellow]"
    if track:
        header += "  [bold magenta]Track[/bold magenta]"

    frame_times: collections.deque[float] = collections.deque(maxlen=60)
    dropped = 0
    frame_count = 0
    session_start = time.perf_counter()
    total_detections = 0
    latency_samples: list[float] = []
    safety_danger_count = 0
    safety_caution_count = 0

    live_ctx = (
        contextlib.nullcontext(None)
        if json_out
        else Live(console=console, refresh_per_second=12)
    )

    try:
        console.print(Panel(header, border_style="green"))
        with live_ctx as live:
            while True:
                loop_start = time.perf_counter()

                frame = cam.read_pil()
                if frame is None:
                    dropped += 1
                    if dropped > 30:
                        rprint("[red]Input source stopped responding. Exiting.[/red]")
                        break
                    time.sleep(0.1)
                    continue
                dropped = 0
                frame_count += 1

                model_ms: dict[str, float] = {}
                all_rows, all_objects, total_inference_ms = run_detections(
                    adapters, frame, rich_escape, model_ms
                )
                total_detections += len(all_rows)

                frame_events: list[dict] = []
                counts: dict = {}
                if pipeline is not None:
                    step = pipeline.step(all_objects)
                    tracked = step["objects"]
                    frame_events, counts = step["events"], step["counts"]
                    recent_events.extend(frame_events)
                    track_ids_seen.update(o["track_id"] for o in tracked)
                    all_rows = build_tracked_rows(tracked, model_ms, rich_escape)
                    # Downstream consumers (safety, JSON) see stable IDs.
                    all_objects = tracked

                if json_out:
                    record = {
                        "frame": frame_count,
                        "ts": time.time(),
                        "inference_ms": round(total_inference_ms, 2),
                        "objects": all_objects,
                    }
                    if pipeline is not None:
                        record["events"] = frame_events
                        if zones_active:
                            record["counts"] = counts
                    json_stream.write(json.dumps(record) + "\n")
                    json_stream.flush()

                rules_hook(all_objects)
                if total_inference_ms > 0:
                    latency_samples.append(total_inference_ms)

                now = time.perf_counter()
                frame_times.append(now)
                if len(frame_times) >= 2:
                    elapsed = frame_times[-1] - frame_times[0]
                    fps = (len(frame_times) - 1) / elapsed if elapsed > 0 else 0.0
                else:
                    fps = 0.0

                if total_inference_ms < 50:
                    lat_color = "bold green"
                elif total_inference_ms < 100:
                    lat_color = "bold yellow"
                else:
                    lat_color = "bold red"

                stats = Text.assemble(
                    ("  FPS ", "dim"),
                    (f"{fps:.1f}", "bold cyan"),
                    ("  |  Latency ", "dim"),
                    (f"{total_inference_ms:.1f} ms", lat_color),
                    ("  |  Objects ", "dim"),
                    (f"{len(all_rows)}", "bold"),
                    ("  |  Frames ", "dim"),
                    (f"{frame_count}", "dim"),
                )

                table = Table(
                    show_header=True,
                    header_style="bold",
                    border_style="bright_black",
                    title_style="bold",
                    pad_edge=True,
                    expand=True,
                )
                if pipeline is not None:
                    table.add_column("Track", style="bold magenta", ratio=1)
                table.add_column("Model", style="cyan", ratio=2)
                table.add_column("Detection", style="bold white", ratio=3)
                table.add_column("Conf", justify="right", ratio=1)
                table.add_column("Position", style="dim", ratio=2)
                table.add_column("ms", justify="right", style="dim", ratio=1)

                for row in all_rows:
                    table.add_row(*row)

                if not all_rows:
                    empty = ["--", "[dim]No detections[/dim]", "", "", ""]
                    if pipeline is not None:
                        empty.insert(0, "--")
                    table.add_row(*empty)

                layout = Columns(
                    [
                        Panel(
                            table, title="[bold]Detections[/bold]", border_style="blue"
                        )
                    ],
                    expand=True,
                )

                display_parts: list = [stats, layout]

                if guardian is not None and _DetectedObject3D is not None:
                    safety_panel, n_danger, n_caution = build_safety_panel(
                        guardian,
                        all_objects,
                        _DetectedObject3D,
                        _BBox2D,
                        _Position3D,
                        Group,
                    )
                    safety_danger_count += n_danger
                    safety_caution_count += n_caution
                    display_parts.append(safety_panel)

                if zones_active:
                    display_parts.append(
                        build_zones_panel(counts, recent_events, Group)
                    )

                display = Group(*display_parts)
                if live is not None:
                    live.update(
                        Panel(
                            display,
                            title="[bold]OpenEye Watch[/bold]",
                            subtitle=f"[dim]{model_label} | {source_label}[/dim]",
                            border_style="green",
                        )
                    )

                elapsed_loop = time.perf_counter() - loop_start
                sleep_time = max(0, 0.05 - elapsed_loop)
                if sleep_time > 0:
                    time.sleep(sleep_time)

    except KeyboardInterrupt:
        pass
    finally:
        cam.release()
        zone_counts = None
        if pipeline is not None:
            final_events = pipeline.close()
            if json_out and final_events:
                json_stream.write(
                    json.dumps({"frame": frame_count, "events": final_events}) + "\n"
                )
                json_stream.flush()
            zone_counts = pipeline.monitor.counts() if zones_active else None
        print_session_summary(
            unique_tracks=len(track_ids_seen) if pipeline is not None else None,
            zone_counts=zone_counts,
            frame_count=frame_count,
            session_start=session_start,
            latency_samples=latency_samples,
            total_detections=total_detections,
            safety=safety,
            safety_danger_count=safety_danger_count,
            safety_caution_count=safety_caution_count,
        )
