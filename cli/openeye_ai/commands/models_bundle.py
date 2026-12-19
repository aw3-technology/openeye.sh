"""`openeye pack` / `openeye unpack` — move models to air-gapped machines."""

from __future__ import annotations

import tarfile
from pathlib import Path

import typer
from rich import print as rprint


def pack(
    models: list[str] = typer.Argument(help="Downloaded models to bundle"),
    output: Path = typer.Option(
        ..., "--output", "-o", help="Bundle path (.tar, or .tar.gz to compress)"
    ),
    no_variants: bool = typer.Option(
        False, "--no-variants", help="Leave out downloaded variants (int8, fp16, ...)"
    ),
) -> None:
    """Bundle downloaded models (weights + registry entries + sha256s) into a tar."""
    from openeye_ai import registry
    from openeye_ai.utils.bundle import BundleError
    from openeye_ai.utils.bundle import pack as do_pack

    try:
        manifest = do_pack(
            models,
            output,
            models_dir=registry.MODELS_DIR,
            include_variants=not no_variants,
        )
    except BundleError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(code=1)
    n_files = sum(len(m["files"]) for m in manifest["models"].values())
    size_mb = output.stat().st_size / (1024 * 1024)
    rprint(
        f"[green]Packed {len(manifest['models'])} model(s), {n_files} files, "
        f"into {output} ({size_mb:.1f} MB).[/green]\n"
        f"  On the target machine: [bold]openeye unpack {output.name}[/bold]"
    )


def unpack(
    bundle: Path = typer.Argument(help="Bundle made by `openeye pack`"),
    force: bool = typer.Option(
        False, "--force", help="Replace models that are already installed"
    ),
) -> None:
    """Verify (sha256) and install models from a bundle. Never uses the network."""
    from openeye_ai import registry
    from openeye_ai.utils.bundle import BundleError
    from openeye_ai.utils.bundle import unpack as do_unpack

    try:
        names = do_unpack(bundle, models_dir=registry.MODELS_DIR, force=force)
    except BundleError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(code=1)
    except (OSError, EOFError, tarfile.TarError) as e:
        rprint(f"[red]Could not read bundle {bundle}: {e}[/red]")
        raise typer.Exit(code=1)
    rprint(
        f"[green]Installed {len(names)} model(s), all files verified: "
        f"{', '.join(names)}.[/green]"
    )
