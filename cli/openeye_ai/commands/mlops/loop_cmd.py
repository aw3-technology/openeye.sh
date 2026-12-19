"""`openeye mlops loop` — feedback -> dataset -> train -> evaluate -> promote."""

from __future__ import annotations

from pathlib import Path

import typer
from rich import print as rprint
from rich.markup import escape
from rich.table import Table

from openeye_ai._cli_helpers import console


def mlops_loop(
    model: str = typer.Argument(help="Model to improve (e.g. yolov8)"),
    work_dir: str | None = typer.Option(
        None,
        "--work-dir",
        "-w",
        help="Working dir (default ~/.openeye/loops/<model>-<ts>)",
    ),
    base_dataset: str | None = typer.Option(
        None, "--base-dataset", help="YOLO dataset dir (with data.yaml) to merge in"
    ),
    eval_dataset: str | None = typer.Option(
        None,
        "--eval-dataset",
        help="Fixed eval set (COCO .json / .jsonl); default: held-out feedback",
    ),
    train_cmd: str | None = typer.Option(
        None,
        "--train-cmd",
        help="Training command template: {data} {weights} {out} {epochs} {model}; "
        "must write weights into {out}. Default: ultralytics fine-tune",
    ),
    epochs: int = typer.Option(10, "--epochs", help="Epochs for the default trainer"),
    metric: str = typer.Option("mAP", "--metric", help="mAP, f1, precision or recall"),
    min_improvement: float = typer.Option(
        0.01, "--min-improvement", help="Required gain over the baseline metric"
    ),
    min_score: float = typer.Option(
        0.0, "--min-score", help="Absolute floor for the candidate metric"
    ),
    min_feedback: int = typer.Option(
        10, "--min-feedback", help="Stop if fewer unfed annotations than this"
    ),
    promote_to: str = typer.Option(
        "staging", "--promote-to", help="Stage to request for registry models"
    ),
    install: bool = typer.Option(
        False, "--install", help="Swap the candidate into the local model (backup kept)"
    ),
    version: str | None = typer.Option(None, "--version", help="New version label"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Plan only: write nothing, consume no feedback"
    ),
) -> None:
    """Run the feedback -> training loop and promote the model only if it improves."""
    from datetime import datetime, timezone

    from openeye_ai.config import OPENEYE_HOME
    from openeye_ai.mlops.feedback_loop import METRICS, LoopConfig, run_feedback_loop

    if metric not in METRICS:
        rprint(f"[red]--metric must be one of: {', '.join(METRICS)}[/red]")
        raise typer.Exit(code=1)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    cfg = LoopConfig(
        model=model,
        work_dir=Path(work_dir)
        if work_dir
        else OPENEYE_HOME / "loops" / f"{model}-{ts}",
        base_dataset=Path(base_dataset) if base_dataset else None,
        eval_dataset=Path(eval_dataset) if eval_dataset else None,
        train_cmd=train_cmd,
        epochs=epochs,
        metric=metric,
        min_improvement=min_improvement,
        min_score=min_score,
        min_feedback=min_feedback,
        promote_to=promote_to,
        install=install,
        version=version,
        dry_run=dry_run,
    )
    rprint(
        f"[bold]Feedback loop[/bold] {model}"
        + (" [yellow](dry run)[/yellow]" if dry_run else "")
        + f" [dim]{cfg.work_dir}[/dim]"
    )
    report = run_feedback_loop(cfg, log=lambda s: rprint(f"  [dim]{escape(s)}[/dim]"))

    table = Table(title=f"Loop: {report.decision}")
    table.add_column("Step", style="cyan")
    table.add_column("Status")
    table.add_column("Detail")
    style = {"ok": "green", "planned": "blue", "skipped": "yellow", "failed": "red"}
    for s in report.steps:
        st = style.get(s.status, "white")
        table.add_row(s.name, f"[{st}]{s.status}[/{st}]", escape(s.detail))
    console.print(table)
    if not dry_run:
        rprint(f"[dim]Report: {cfg.work_dir / 'loop_report.json'}[/dim]")
    if any(s.status == "failed" for s in report.steps):
        raise typer.Exit(code=1)
