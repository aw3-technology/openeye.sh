"""Run command — inference on images, batches, URLs, and video.

``openeye run MODEL INPUT`` where INPUT is an image, directory, glob, video,
http(s) URL, ``data:``/``base64:`` payload, or ``-`` for stdin. MODEL can be a
chain such as ``grounding-dino+sam2`` (see ``openeye_ai.inference.chain``).
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

import typer
from rich import print as rprint

from openeye_ai._cli_helpers import dependency_error, err_console
from openeye_ai.commands.inference.result_formatter import (
    _format_pretty,
    _merge_pipeline,
    _save_visualization,
)
from openeye_ai.commands.inference.stdin_resolver import _resolve_stdin
from openeye_ai.config import MODELS_DIR
from openeye_ai.inference.postprocess import (
    FilterOptions,
    adapter_kwargs,
    apply_filters,
    parse_classes,
)
from openeye_ai.registry import (
    get_adapter,
    get_model_info,
    get_variant_info,
    is_downloaded,
    is_variant_downloaded,
)

_BASE_OBJECT_KEYS = {"label", "confidence", "bbox"}


class _ItemError(Exception):
    """Inference failed for one input (skipped in batch / video mode)."""


# ── Model loading ────────────────────────────────────────────────────


def _resolve_model(model: str, variant: str | None) -> tuple[dict, Path]:
    try:
        info = get_variant_info(model, variant) if variant else get_model_info(model)
    except KeyError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(code=1)

    if variant:
        model_dir = MODELS_DIR / model / f".variant-{variant}"
        if not is_variant_downloaded(model, variant) and info.get("derive"):
            # fp16/int8 of an ONNX model: build it now from the local base weights.
            from contextlib import redirect_stdout

            from openeye_ai.commands.models_pull import _derive_variant

            with redirect_stdout(sys.stderr):  # keep stdout for the JSON result
                built = _derive_variant(model, variant)
            if not built:
                raise typer.Exit(code=1)
        if not is_variant_downloaded(model, variant):
            rprint(
                f"[yellow]Variant '{variant}' not downloaded. Run: openeye pull {model} --variant {variant}[/yellow]"
            )
            raise typer.Exit(code=1)
    else:
        model_dir = MODELS_DIR / model
        if not is_downloaded(model):
            rprint(
                f"[yellow]Model '{model}' not downloaded. Run: openeye pull {model}[/yellow]"
            )
            raise typer.Exit(code=1)
    return info, model_dir


def _load_adapter(
    model: str, variant: str | None, info: dict, model_dir: Path, adapter=None
):
    try:
        if adapter is None:
            adapter = get_adapter(model, variant=variant)
    except ImportError as e:
        dependency_error(model, e)

    try:
        with err_console.status(f"Loading {info['name']}..."):
            adapter.load(model_dir)
    except ImportError as e:
        dependency_error(model, e)
    except Exception as e:
        rprint(f"[red]Failed to load model: {e}[/red]")
        raise typer.Exit(code=1)
    return adapter


# ── Inference engine ─────────────────────────────────────────────────


@dataclass
class _Engine:
    """Detector (+ optional tiling, filters, chain stages) for one image."""

    adapter: Any
    prompt: str | None
    filters: FilterOptions
    tile: int | None = None
    overlap: float = 0.2
    stages: list = field(default_factory=list)
    stage_adapters: list = field(default_factory=list)

    def _predict_fn(self) -> Callable:
        if self.prompt and hasattr(self.adapter, "predict_with_prompt"):
            fn = self.adapter.predict_with_prompt
            kw = adapter_kwargs(fn, self.filters)
            return lambda im: fn(im, self.prompt, **kw)
        fn = self.adapter.predict
        kw = adapter_kwargs(fn, self.filters)
        return lambda im: fn(im, **kw)

    def __call__(self, img) -> dict[str, Any]:
        predict = self._predict_fn()
        if self.tile:
            from openeye_ai.inference.tiling import predict_tiled

            data = predict_tiled(
                predict, img, self.tile, self.overlap, merge_iou=self.filters.iou
            )
        else:
            data = predict(img)
        w, h = img.size
        data = apply_filters(data, self.filters, w, h)
        if self.stages:
            from openeye_ai.inference.chain import run_stages

            data = run_stages(self.stages, self.stage_adapters, img, data)
        return data


def _build_result(
    model: str, task: str, data: dict, w: int, h: int, source: str, piped: dict | None
):
    """Return (PredictionResult, object extras list) for adapter output ``data``."""
    from openeye_ai.schema import ImageInfo, PredictionResult

    fields = PredictionResult.model_fields
    clean = {k: v for k, v in data.items() if k in fields}
    extras = [
        {k: v for k, v in o.items() if k not in _BASE_OBJECT_KEYS}
        for o in (data.get("objects") or [])
    ]
    result = PredictionResult(
        model=model,
        task=task,
        image=ImageInfo(width=w, height=h, source=source),
        **clean,
    )
    if piped is not None:
        result = _merge_pipeline(result, piped)
    return result, extras


def _to_record(
    result, extras: list[dict], frame: dict | None = None, tiles: int | None = None
) -> dict:
    record = result.model_dump(mode="json")
    for obj, extra in zip(record.get("objects") or [], extras):
        obj.update(extra)
    if frame is not None:
        record["frame"] = frame
    if tiles:
        record["tiles"] = tiles
    return record


def _open_image(path: Path):
    from PIL import Image

    try:
        return Image.open(path).convert("RGB")
    except Exception as e:
        raise _ItemError(f"Cannot open image: {e}") from e


def _infer(engine: _Engine, img) -> dict:
    try:
        return engine(img)
    except Exception as e:
        raise _ItemError(f"Inference failed: {e}") from e


# ── Output helpers ───────────────────────────────────────────────────


def _write_text(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as e:
        rprint(f"[red]Failed to write output file: {e}[/red]", file=sys.stderr)
        raise typer.Exit(code=1)


def _emit_collected(
    records: list[dict],
    fmt: str,
    output: Path | None,
    *,
    single: bool,
    pretty: bool,
    classes: list[str] | None,
) -> None:
    """Write/print every non-streaming format once all records are known."""
    from openeye_ai.io import exporters

    if fmt in exporters.DIR_FORMATS:
        written = exporters.write_dir_format(records, fmt, output, classes)
        rprint(
            f"[green]Wrote {len(written)} {fmt.upper()} label files to {output}[/green]",
            file=sys.stderr,
        )
        return

    if fmt == "json":
        # Legacy behaviour: a single result is written indented; a batch only
        # with --pretty. stdout always gets compact JSON.
        if output is not None:
            _write_text(
                output,
                exporters.render(
                    records, "json", single=single, pretty=single or pretty
                ),
            )
            label = "Results" if single else "Batch results"
            rprint(f"[green]{label} written to {output}[/green]", file=sys.stderr)
        print(exporters.render(records, "json", single=single, pretty=False))
        return

    text = exporters.render(records, fmt, single=single, pretty=pretty, classes=classes)
    if output is not None:
        _write_text(output, text)
        rprint(f"[green]Results written to {output}[/green]", file=sys.stderr)
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def _progress():
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )

    return Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=err_console,
    )


# ── The command ──────────────────────────────────────────────────────


def run(
    model: str = typer.Argument(
        help="Model name (e.g. yolov8), or a chain such as grounding-dino+sam2"
    ),
    image: str | None = typer.Argument(
        None,
        help="Image, video, directory, quoted glob, http(s) URL, data:/base64: payload, or '-' for stdin",
    ),
    prompt: str | None = typer.Option(
        None, "--prompt", "-p", help="Text prompt (for grounding-dino)"
    ),
    pretty: bool = typer.Option(
        False, "--pretty", help="Human-readable colored output"
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Write output to this file (a directory for --format yolo/voc)",
    ),
    visualize: bool = typer.Option(
        False,
        "--visualize",
        help="Save annotated image(s); for video input, an annotated MP4",
    ),
    backend: str | None = typer.Option(
        None, "--backend", "-b", help="Backend: onnx, tensorrt, coreml"
    ),
    variant: str | None = typer.Option(
        None, "--variant", help="Use a specific model variant"
    ),
    confidence: float | None = typer.Option(
        None, "--confidence", "-c", help="Minimum confidence threshold (0.0-1.0)"
    ),
    fmt: str | None = typer.Option(
        None,
        "--format",
        "-f",
        help="Output format: json, jsonl, coco, yolo, voc, csv, geojson (default json)",
    ),
    stride: int = typer.Option(
        1, "--stride", min=1, help="Video: run on every Nth frame"
    ),
    start: float | None = typer.Option(
        None, "--start", min=0.0, help="Video: start time in seconds"
    ),
    end: float | None = typer.Option(
        None, "--end", min=0.0, help="Video: end time in seconds"
    ),
    resume: bool = typer.Option(
        False,
        "--resume",
        help="Skip inputs already present in the --output JSONL file and append",
    ),
    track: bool = typer.Option(
        False, "--track", help="Video: assign track IDs across frames (ByteTrack)"
    ),
    zone: list[str] | None = typer.Option(
        None,
        "--zone",
        help="Video: polygon zone NAME:x1,y1,x2,y2,... (normalized; repeatable)",
    ),
    line: list[str] | None = typer.Option(
        None,
        "--line",
        help="Video: counting line NAME:x1,y1,x2,y2 (normalized; repeatable)",
    ),
    zones_file: Path | None = typer.Option(
        None, "--zones-file", help="Video: YAML file of zones and lines"
    ),
    events: Path | None = typer.Option(
        None, "--events", help="Video: append zone/line events to this JSONL file"
    ),
    tile: int | None = typer.Option(
        None, "--tile", min=32, help="Sliced inference: tile size in pixels"
    ),
    overlap: float = typer.Option(
        0.2, "--overlap", min=0.0, max=0.9, help="Tile overlap ratio (with --tile)"
    ),
    classes: str | None = typer.Option(
        None,
        "--classes",
        help="Keep only these labels, comma-separated (e.g. person,car)",
    ),
    iou: float | None = typer.Option(
        None,
        "--iou",
        min=0.0,
        max=1.0,
        help="Apply class-aware NMS at this IoU threshold",
    ),
    max_det: int | None = typer.Option(
        None, "--max-det", min=1, help="Keep at most N detections (highest confidence)"
    ),
    device: str | None = typer.Option(
        None,
        "--device",
        help="Compute device: auto (cuda > mps > cpu), cpu, cuda, cuda:N, mps. "
        "Env: OPENEYE_DEVICE",
    ),
    min_area: float | None = typer.Option(
        None,
        "--min-area",
        min=0.0,
        help="Drop boxes/masks smaller than this many pixels (values < 1: fraction of image area)",
    ),
) -> None:
    """Run inference on images, directories, globs, URLs or video and output unified JSON."""
    from openeye_ai.inference.chain import ChainError, parse_chain, validate_chain
    from openeye_ai.io import exporters
    from openeye_ai.io.sources import (
        InputError,
        InputItem,
        ResolvedInput,
        resolve_input,
    )

    # ── Validate options ─────────────────────────────────────────────
    if fmt is not None:
        fmt = fmt.lower()
        if fmt not in exporters.FORMATS:
            rprint(
                f"[red]Unknown format '{fmt}'. Choose one of: {', '.join(exporters.FORMATS)}[/red]"
            )
            raise typer.Exit(code=1)
    if resume:
        if output is None:
            rprint(
                "[red]--resume needs --output FILE.jsonl to know what is already done.[/red]"
            )
            raise typer.Exit(code=1)
        if fmt not in (None, "jsonl"):
            rprint("[red]--resume only works with --format jsonl.[/red]")
            raise typer.Exit(code=1)
        fmt = "jsonl"
    if fmt in exporters.DIR_FORMATS and output is None:
        rprint(
            f"[red]--format {fmt} writes one file per image; pass --output DIR.[/red]"
        )
        raise typer.Exit(code=1)
    if start is not None and end is not None and end <= start:
        rprint("[red]--end must be greater than --start.[/red]")
        raise typer.Exit(code=1)
    out_fmt = fmt or "json"
    class_list = parse_classes(classes)
    filters = FilterOptions(
        confidence=confidence,
        classes=class_list,
        iou=iou,
        max_det=max_det,
        min_area=min_area,
    )

    # ── Resolve model(s) ─────────────────────────────────────────────
    from openeye_ai.utils.accel import wants_coreml
    from openeye_ai.utils.device import DeviceError, set_requested_device

    try:
        names = parse_chain(model)
    except ChainError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(code=1)

    try:
        if device:
            set_requested_device(device)
    except DeviceError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(code=1)
    use_coreml = wants_coreml(names[0], backend, variant)

    effective_variant = variant
    if backend and not effective_variant and not use_coreml:
        effective_variant = backend

    resolved = [
        _resolve_model(n, effective_variant if i == 0 else None)
        for i, n in enumerate(names)
    ]
    infos = [r[0] for r in resolved]
    try:
        stages = validate_chain(names, [i["task"] for i in infos])
    except ChainError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(code=1)
    if tile and infos[0]["task"] != "detection":
        rprint("[red]--tile only supports detection models.[/red]")
        raise typer.Exit(code=1)
    task = "+".join(i["task"] for i in infos) if stages else infos[0]["task"]

    first_adapter = None
    if use_coreml:
        from openeye_ai.utils.accel import BackendError, prepare_coreml

        try:
            cm_info, cm_dir, first_adapter = prepare_coreml(
                names[0], resolved[0][0], MODELS_DIR
            )
        except ImportError as e:
            from openeye_ai._cli_helpers import _install_hint

            rprint(
                f"[red]--backend coreml needs {e.name or e}.[/red]\n"
                + _install_hint("coreml")
            )
            raise typer.Exit(code=1)
        except (BackendError, DeviceError) as e:
            rprint(f"[red]{e}[/red]")
            raise typer.Exit(code=1)
        resolved[0] = (cm_info, cm_dir)

    # ── Resolve input ────────────────────────────────────────────────
    piped_data = None
    if image is None or image == "-":
        if sys.stdin.isatty():
            rprint(
                "[red]No image provided. Pass a file path or pipe data from a previous run.[/red]"
            )
            rprint("[dim]  Usage: openeye run yolov8 photo.jpg[/dim]")
            rprint("[dim]         cat photo.jpg | openeye run yolov8 -[/dim]")
            rprint(
                "[dim]         openeye run yolov8 photo.jpg | openeye run depth-anything -[/dim]"
            )
            raise typer.Exit(code=1)
        image_path, piped_data, _ = _resolve_stdin()
        inputs = ResolvedInput(
            items=[InputItem(path=image_path, source=str(image_path))]
        )
    else:
        try:
            with err_console.status("Resolving input..."):
                inputs = resolve_input(image)
        except InputError as e:
            rprint(f"[red]{e}[/red]")
            raise typer.Exit(code=1)
        if inputs.batch:
            err_console.print(f"[dim]Found {len(inputs.items)} images in {image}[/dim]")

    is_video = len(inputs.items) == 1 and inputs.items[0].kind == "video"

    # ── Load adapter(s) ──────────────────────────────────────────────
    adapters = [
        _load_adapter(
            n,
            effective_variant if i == 0 else None,
            info,
            mdir,
            adapter=first_adapter if i == 0 else None,
        )
        for i, (n, (info, mdir)) in enumerate(zip(names, resolved))
    ]
    engine = _Engine(
        adapter=adapters[0],
        prompt=prompt,
        filters=filters,
        tile=tile,
        overlap=overlap,
        stages=stages,
        stage_adapters=adapters[1:],
    )

    # ── Resume bookkeeping ───────────────────────────────────────────
    done: set = set()
    if resume:
        done = exporters.load_done_keys(output)
        if done:
            err_console.print(
                f"[dim]Resuming: {len(done)} records already in {output}[/dim]"
            )

    ctx = _RunContext(
        model=model,
        task=task,
        engine=engine,
        fmt=out_fmt,
        output=output,
        pretty=pretty,
        visualize=visualize,
        classes=class_list,
        done=done,
        resume=resume,
    )

    tracking_opts = None
    if track or zone or line or zones_file or events:
        if not is_video:
            rprint(
                "[red]--track/--zone/--line/--zones-file/--events need a video input[/red]"
            )
            raise typer.Exit(code=1)
        tracking_opts = {
            "zone_specs": zone or [],
            "line_specs": line or [],
            "zones_file": zones_file,
            "events_path": events,
        }

    if is_video:
        ctx.run_video(
            inputs.items[0], stride=stride, start=start, end=end, tracking=tracking_opts
        )
    elif not inputs.batch:
        ctx.run_single(inputs.items[0], piped_data)
    else:
        ctx.run_batch(inputs.items)


@dataclass
class _RunContext:
    model: str
    task: str
    engine: _Engine
    fmt: str
    output: Path | None
    pretty: bool
    visualize: bool
    classes: list[str] | None
    done: set
    resume: bool

    # ── shared ───────────────────────────────────────────────────────

    def _record(self, data: dict, img, source: str, piped=None, frame=None):
        tiles = data.get("_tiles")
        result, extras = _build_result(
            self.model, self.task, data, img.size[0], img.size[1], source, piped
        )
        return result, _to_record(result, extras, frame=frame, tiles=tiles)

    def _sink(self):
        from openeye_ai.io.exporters import JsonlSink

        return JsonlSink(self.output, append=self.resume)

    def _finish(self, records: list[dict], sink, *, single: bool) -> None:
        if sink is not None:
            sink.close()
            if self.output is not None:
                rprint(
                    f"[green]{sink.count} records written to {self.output}[/green]",
                    file=sys.stderr,
                )
            return
        _emit_collected(
            records,
            self.fmt,
            self.output,
            single=single,
            pretty=self.pretty,
            classes=self.classes,
        )

    @staticmethod
    def _vis_path(item) -> Path:
        return (
            item.artifact_path(item.path.suffix or ".png") if item.remote else item.path
        )

    # ── single image ─────────────────────────────────────────────────

    def run_single(self, item, piped_data) -> None:
        try:
            img = _open_image(item.path)
            with err_console.status("Running inference..."):
                data = _infer(self.engine, img)
        except _ItemError as e:
            rprint(f"[red]{e}[/red]")
            raise typer.Exit(code=1)

        result, record = self._record(data, img, item.source, piped=piped_data)
        if self.visualize:
            _save_visualization(result, img, self._vis_path(item))
        if self.pretty:
            rprint(_format_pretty(result), file=sys.stderr)

        if self.fmt == "jsonl":
            sink = self._sink()
            sink.write(record)
            self._finish([record], sink, single=True)
        else:
            self._finish([record], None, single=True)

    # ── batch (directory / glob) ─────────────────────────────────────

    def run_batch(self, items) -> None:
        from openeye_ai.io.exporters import record_key

        todo = [
            i
            for i in items
            if record_key({"image": {"source": i.source}}) not in self.done
        ]
        if self.done and len(todo) < len(items):
            err_console.print(
                f"[dim]Skipping {len(items) - len(todo)} already-processed images[/dim]"
            )
        sink = self._sink() if self.fmt == "jsonl" else None
        records: list[dict] = []
        failed = 0

        with _progress() as progress:
            task_id = progress.add_task("Running inference", total=len(todo))
            for item in todo:
                progress.update(task_id, description=item.path.name)
                try:
                    img = _open_image(item.path)
                    data = _infer(self.engine, img)
                except _ItemError as e:
                    failed += 1
                    progress.console.print(
                        f"[yellow]Skipping {item.path.name}: {e}[/yellow]"
                    )
                    progress.advance(task_id)
                    continue
                result, record = self._record(data, img, item.source)
                if self.visualize:
                    _save_visualization(result, img, self._vis_path(item))
                if self.pretty:
                    progress.console.print(_format_pretty(result))
                if sink is not None:
                    sink.write(record)
                else:
                    records.append(record)
                progress.advance(task_id)

        if failed:
            err_console.print(
                f"[yellow]{failed} image(s) failed and were skipped[/yellow]"
            )
        self._finish(records, sink, single=False)

    # ── video ────────────────────────────────────────────────────────

    def run_video(
        self,
        item,
        *,
        stride: int,
        start: float | None,
        end: float | None,
        tracking: dict | None = None,
    ) -> None:
        from openeye_ai.io import video as vid

        try:
            info = vid.probe(item.path)
        except ImportError as e:
            rprint(f"[red]{e}[/red]")
            raise typer.Exit(code=1)
        except vid.VideoError as e:
            rprint(f"[red]{e}[/red]")
            raise typer.Exit(code=1)

        pipe = None
        if tracking is not None:
            from openeye_ai.tracking import TrackingPipeline

            try:
                pipe = TrackingPipeline.from_options(
                    **tracking, frame_rate=max(info.fps / stride, 1.0)
                )
            except ValueError as e:
                rprint(f"[red]{e}[/red]")
                raise typer.Exit(code=1)

        total = vid.planned_frames(info, start, end, stride) or None
        sink = self._sink() if self.fmt == "jsonl" else None
        records: list[dict] = []
        writer = None
        if self.visualize:
            vis_out = item.artifact_path("_annotated.mp4")
            try:
                writer = vid.AnnotatedVideoWriter(
                    vis_out, info.fps, (info.width, info.height)
                )
            except vid.VideoError as e:
                rprint(f"[red]{e}[/red]")
                raise typer.Exit(code=1)

        last: dict | None = None
        processed = failed = 0
        frames: Iterator = vid.iter_frames(
            item.path,
            stride=stride,
            start=start,
            end=end,
            include_skipped=writer is not None,
        )
        try:
            with _progress() as progress:
                task_id = progress.add_task(f"Video {item.stem}", total=total)
                for frame in frames:
                    if frame.process:
                        key = (item.source, frame.index)
                        if key not in self.done:
                            try:
                                data = _infer(self.engine, frame.image)
                            except _ItemError as e:
                                failed += 1
                                progress.console.print(
                                    f"[yellow]Frame {frame.index}: {e}[/yellow]"
                                )
                                data = None
                            if data is not None:
                                _, record = self._record(
                                    data,
                                    frame.image,
                                    item.source,
                                    frame={
                                        "index": frame.index,
                                        "timestamp_s": frame.timestamp_s,
                                    },
                                )
                                if pipe is not None:
                                    step = pipe.step(
                                        record.get("objects", []), ts=frame.timestamp_s
                                    )
                                    record["objects"] = step["objects"]
                                    if step["events"]:
                                        record["events"] = step["events"]
                                    if step["counts"]:
                                        record["counts"] = step["counts"]
                                last = record
                                processed += 1
                                if sink is not None:
                                    sink.write(record)
                                else:
                                    records.append(record)
                        progress.advance(task_id)
                    if writer is not None:
                        writer.write(frame.image, last)
        finally:
            if writer is not None:
                writer.close()
            if pipe is not None:
                pipe.close()

        if failed:
            err_console.print(f"[yellow]{failed} frame(s) failed[/yellow]")
        err_console.print(
            f"[dim]Processed {processed} frame(s) at {info.fps:.2f} fps (stride {stride})[/dim]"
        )
        if writer is not None:
            rprint(
                f"[green]Annotated video saved to {writer.path} ({writer.frames} frames)[/green]",
                file=sys.stderr,
            )
        self._finish(records, sink, single=False)
