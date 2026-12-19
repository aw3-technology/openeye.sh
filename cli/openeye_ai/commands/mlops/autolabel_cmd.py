"""`openeye mlops autolabel` — Grounding DINO (+ SAM 2) -> YOLO dataset."""

from __future__ import annotations

from pathlib import Path

import typer
from rich import print as rprint
from rich.markup import escape
from rich.table import Table

from openeye_ai._cli_helpers import console


def mlops_autolabel(
    images: str = typer.Argument(help="Directory of images (searched recursively)"),
    prompt: str = typer.Option(
        ..., "--prompt", "-p", help='Classes, e.g. "mug, laptop"'
    ),
    out: str = typer.Option(..., "--out", "-o", help="Output dataset directory"),
    threshold: float = typer.Option(
        0.3, "--threshold", "-t", help="Minimum box confidence (detector floor is 0.3)"
    ),
    val_fraction: float = typer.Option(0.2, "--val", help="Validation split fraction"),
    sam: bool = typer.Option(False, "--sam", help="Refine boxes with SAM 2"),
    seg: bool = typer.Option(
        False, "--seg", help="Write YOLO-seg polygons (implies --sam, needs opencv)"
    ),
    keep_empty: bool = typer.Option(
        True, "--keep-empty/--drop-empty", help="Keep images with no detections"
    ),
    review: bool = typer.Option(
        False, "--review", help="Write review.html contact sheet"
    ),
    force: bool = typer.Option(False, "--force", help="Write into a non-empty --out"),
) -> None:
    """Auto-label a folder of images into a YOLO dataset (+ data.yaml) for fine-tuning."""
    from openeye_ai.mlops.autolabel import (
        GroundingDinoLabeler,
        SAM2BoxRefiner,
        autolabel_dir,
        parse_prompt,
    )

    src, dst = Path(images), Path(out)
    if not src.is_dir():
        rprint(f"[red]Not a directory: {images}[/red]")
        raise typer.Exit(code=1)
    if dst.exists() and any(dst.iterdir()) and not force:
        rprint(f"[red]{out} is not empty (use --force)[/red]")
        raise typer.Exit(code=1)
    classes = parse_prompt(prompt)
    if not classes:
        rprint("[red]--prompt has no classes[/red]")
        raise typer.Exit(code=1)

    try:
        with console.status("Loading Grounding DINO..."):
            labeler = GroundingDinoLabeler()
        refiner = None
        if sam or seg:
            with console.status("Loading SAM 2..."):
                refiner = SAM2BoxRefiner(polygons=seg)
    except (RuntimeError, ImportError) as e:
        rprint(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1)

    with console.status("Labeling...") as status:
        summary = autolabel_dir(
            src,
            dst,
            classes,
            labeler,
            refiner=refiner,
            min_confidence=threshold,
            val_fraction=val_fraction,
            keep_empty=keep_empty,
            review=review,
            progress=lambda i, n: status.update(f"Labeling {i}/{n}..."),
        )

    table = Table(title=f"Autolabel: {summary.images} images, {summary.boxes} boxes")
    table.add_column("Class", style="cyan")
    table.add_column("Boxes", justify="right")
    for c in classes:
        table.add_row(c, str(summary.per_class.get(c, 0)))
    console.print(table)
    rprint(
        f"  {summary.train} train / {summary.val} val | "
        f"{summary.empty} without detections | data: {summary.data_yaml}"
    )
    if summary.review_html:
        rprint(f"  Review: {summary.review_html}")
    for err in summary.errors[:5]:
        rprint(f"  [yellow]{escape(err)}[/yellow]")
