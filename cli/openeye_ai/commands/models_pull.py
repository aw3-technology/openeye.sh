from __future__ import annotations

import shutil

import typer
from rich import print as rprint

from openeye_ai._cli_helpers import _EXTRAS, _install_hint
from openeye_ai.config import MODELS_DIR
from openeye_ai.registry import (
    get_adapter,
    get_model_info,
    get_variant_info,
    is_downloaded,
    is_variant_downloaded,
    load_registry,
)


def _pull_single(
    model: str,
    *,
    variant: str | None = None,
    force: bool = False,
) -> bool:
    """Pull a single model (or variant). Returns True on success, False on failure."""
    try:
        if variant:
            info = get_variant_info(model, variant)
        else:
            info = get_model_info(model)
    except KeyError as e:
        rprint(f"[red]{e}[/red]")
        return False

    if variant:
        model_dir = MODELS_DIR / model / f".variant-{variant}"
        already = is_variant_downloaded(model, variant)
        display_name = f"{info['name']} ({variant})"
    else:
        model_dir = MODELS_DIR / model
        already = is_downloaded(model)
        display_name = info["name"]

    if already and not force:
        rprint(f"[yellow]Model '{display_name}' is already downloaded.[/yellow]")
        return True

    # fp16/int8 built locally from the base ONNX weights — no download.
    if variant and info.get("derive"):
        return _derive_variant(model, variant, force=force)

    # Imported (bring-your-own) models are re-fetched from their recorded source.
    if not variant and isinstance(info.get("source"), dict):
        return _reimport(model, info, force=force)

    from openeye_ai.utils.offline import OfflineError, ensure_online

    try:
        ensure_online(f"download '{display_name}'")
    except OfflineError as e:
        rprint(f"[red]{e}[/red]")
        return False

    if force and model_dir.exists():
        rprint(f"[yellow]Force re-downloading {display_name}...[/yellow]")
        shutil.rmtree(model_dir, ignore_errors=True)

    if model_dir.exists() and not (model_dir / ".pulled").exists():
        rprint(f"[cyan]Resuming download of {display_name}...[/cyan]")
    else:
        rprint(f"[bold]Pulling {display_name}...[/bold]")

    # Check available disk space before downloading
    expected_size_mb = info.get("size_mb", 0)
    if expected_size_mb:
        disk_usage = shutil.disk_usage(MODELS_DIR)
        free_mb = disk_usage.free / (1024 * 1024)
        # Require at least 2x model size as buffer for extraction/temp files
        required_mb = expected_size_mb * 2
        if free_mb < required_mb:
            rprint(
                f"[red]Insufficient disk space. "
                f"Need ~{required_mb:.0f} MB but only {free_mb:.0f} MB available.[/red]"
            )
            return False

    try:
        adapter = get_adapter(model, variant=variant)
        adapter.pull(model_dir)
    except ImportError as e:
        extra = _EXTRAS.get(model, model)
        rprint(
            f"[red]Missing dependencies for '{model}': {e.name or e}[/red]\n"
            + _install_hint(extra)
        )
        return False
    except Exception as e:
        rprint(f"[red]Download failed for '{display_name}': {e}[/red]")
        return False

    filename = info.get("filename")
    checksum_info = info.get("checksum")
    if filename and checksum_info:
        from openeye_ai.utils.checksum import verify_checksum

        if not verify_checksum(model_dir, filename, checksum_info):
            rprint(
                f"[red]Checksum verification failed for '{display_name}': {filename} "
                "does not match the sha256 recorded in the registry, so it was not "
                "marked as pulled. The download may be corrupt or the file changed upstream. "
                f"Re-run with: openeye pull {model} --force[/red]"
            )
            return False

    from openeye_ai.utils.download import mark_pulled

    mark_pulled(model_dir)
    rprint(f"[green]Successfully pulled {display_name}.[/green]")
    return True


def _derive_variant(model: str, variant: str, *, force: bool = False) -> bool:
    """Build an fp16/int8 variant from the base ONNX weights (pulling them first)."""
    if not is_downloaded(model):
        rprint(f"[dim]Base weights for '{model}' needed first.[/dim]")
        if not _pull_single(model, force=False):
            return False
    from openeye_ai.utils.quantize import derive_variant, record_variant

    rprint(f"[bold]Building {variant} variant of {model}...[/bold]")
    try:
        meta = derive_variant(
            MODELS_DIR / model, MODELS_DIR / model / f".variant-{variant}", variant
        )
    except ImportError as e:
        rprint(
            f"[red]Building the {variant} variant needs onnxruntime and onnx "
            f"({e.name or e} missing).[/red]\n" + _install_hint("quantize")
        )
        return False
    except Exception as e:
        rprint(f"[red]Could not build {variant} variant of '{model}': {e}[/red]")
        return False
    record_variant(model, meta)
    rprint(
        f"[green]Built {variant} variant of {model}: {meta['filename']} "
        f"({meta['size_mb']} MB, sha256 {meta['sha256'][:12]}...).[/green]"
    )
    return True


def _reimport(model: str, info: dict, *, force: bool = False) -> bool:
    """Re-fetch an imported model from the source recorded in the catalog."""
    from openeye_ai.utils.byo import ImportErrorBYO, Source, import_weights
    from openeye_ai.utils.offline import OfflineError

    source = Source.from_entry(info["source"])
    if source.kind == "local" and not source.path.is_file():
        rprint(
            f"[red]'{model}' was imported from {source.path}, which no longer exists. "
            "Import it again with: openeye pull <file> --as "
            f"{model} --force[/red]"
        )
        return False
    try:
        entry = import_weights(
            source,
            model,
            models_dir=MODELS_DIR,
            task=info.get("task"),
            force=True,
            description=info.get("description"),
        )
    except (ImportErrorBYO, OfflineError) as e:
        rprint(f"[red]{e}[/red]")
        return False
    expected = (info.get("checksum") or {}).get("value")
    if expected and entry["checksum"]["value"] != expected:
        rprint(
            f"[yellow]Note: {source.describe()} changed since it was imported "
            f"(sha256 {expected[:12]}... -> {entry['checksum']['value'][:12]}...).[/yellow]"
        )
    rprint(f"[green]Successfully pulled {model}.[/green]")
    return True


def _pull_source(
    source_arg: str, *, as_name: str | None, task: str | None, force: bool
) -> bool:
    """`openeye pull ./best.pt --as NAME` / `openeye pull hf:org/repo:file --as NAME`."""
    from openeye_ai.utils.byo import (
        ImportErrorBYO,
        default_name,
        import_weights,
        parse_source,
    )
    from openeye_ai.utils.offline import OfflineError

    try:
        source = parse_source(source_arg)
        name = as_name or default_name(source)
        rprint(f"[bold]Importing {source.describe()} as '{name}'...[/bold]")
        entry = import_weights(
            source, name, models_dir=MODELS_DIR, task=task, force=force
        )
    except (ImportErrorBYO, OfflineError) as e:
        rprint(f"[red]{e}[/red]")
        return False
    except Exception as e:
        rprint(f"[red]Import failed: {e}[/red]")
        return False

    if entry.get("_warning"):
        rprint(f"[yellow]{entry['_warning']}[/yellow]")
    classes = entry.get("classes") or []
    cls_str = f", {len(classes)} classes" if classes else ""
    rprint(
        f"[green]Imported '{name}' ({entry['task']}{cls_str}, {entry['size_mb']} MB, "
        f"adapter {entry['adapter']}).[/green]\n"
        f"  Run it: [bold]openeye run {name} image.jpg[/bold]"
    )
    return True


def pull(
    model: str | None = typer.Argument(
        None,
        help="Model name (e.g. yolov8), a local .pt/.onnx file, or hf:org/repo[:file]",
    ),
    all_models: bool = typer.Option(
        False, "--all", help="Pull all models in the registry"
    ),
    variant: str | None = typer.Option(
        None, "--variant", help="Pull a specific variant"
    ),
    quantized: bool = typer.Option(
        False,
        "--quantized",
        help="Pull the quantized variant (shortcut for --variant quantized)",
    ),
    force: bool = typer.Option(
        False, "--force", help="Force re-download even if already pulled"
    ),
    as_name: str | None = typer.Option(
        None,
        "--as",
        help="Name to register imported weights under (file/hf: sources only)",
    ),
    task: str | None = typer.Option(
        None,
        "--task",
        help="Task of imported weights (detection, segmentation, classification, "
        "pose, ...). Auto-detected for Ultralytics .pt files.",
    ),
    offline: bool = typer.Option(
        False,
        "--offline",
        help="Never touch the network (same as OPENEYE_OFFLINE=1)",
    ),
) -> None:
    """Download model weights to ~/.openeye/models/, or import your own.

    \b
    openeye pull yolov8                      # registry model
    openeye pull yolov8 --variant quantized  # declared variant
    openeye pull my-model --variant int8     # build int8/fp16 from ONNX weights
    openeye pull ./best.pt --as my-detector  # Ultralytics checkpoint
    openeye pull ./model.onnx --as x --task detection
    openeye pull hf:org/repo:weights.onnx --as x --task detection
    """
    if offline:
        from openeye_ai.utils.offline import set_offline

        set_offline()
    if quantized and variant:
        rprint(
            "[red]Cannot use both --quantized and --variant. Use one or the other.[/red]"
        )
        raise typer.Exit(code=1)
    effective_variant = "quantized" if quantized else variant

    if all_models:
        registry = load_registry()
        failed = []
        for key in registry:
            if effective_variant:
                model_variants = registry[key].get("variants") or {}
                if effective_variant not in model_variants:
                    continue
            if not _pull_single(key, variant=effective_variant, force=force):
                failed.append(key)
        if failed:
            rprint(f"[red]Failed to pull: {', '.join(failed)}[/red]")
            raise typer.Exit(code=1)
        rprint("[green]All models pulled successfully.[/green]")
        return

    if model is None:
        rprint("[red]Provide a model name or use --all.[/red]")
        raise typer.Exit(code=1)

    from openeye_ai.utils.byo import looks_like_source

    if model not in load_registry() and looks_like_source(model):
        if effective_variant:
            rprint(
                "[red]--variant applies after import: run `openeye pull NAME "
                "--variant int8` once the model is imported.[/red]"
            )
            raise typer.Exit(code=1)
        if not _pull_source(model, as_name=as_name, task=task, force=force):
            raise typer.Exit(code=1)
        return
    if as_name or task:
        rprint(
            "[red]--as / --task only apply when pulling a file or hf: reference.[/red]"
        )
        raise typer.Exit(code=1)

    if not _pull_single(model, variant=effective_variant, force=force):
        raise typer.Exit(code=1)
