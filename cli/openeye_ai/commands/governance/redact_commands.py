"""``openeye govern redact`` and ``openeye govern fetch-face-model``."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich import print as rprint


def redact(
    image: Path = typer.Argument(..., help="Image to redact"),
    config: Path = typer.Option(
        None,
        "--config",
        "-c",
        help="Governance YAML with a visual_redaction policy "
        "(default: the privacy_redaction preset)",
    ),
    output: Path = typer.Option(None, "--output", "-o", help="Output image path"),
    detections: Path = typer.Option(
        None,
        "--detections",
        help="JSON file of detections ({objects: [...]} or a list) for the "
        "person-head / vehicle-plate rules",
    ),
) -> None:
    """Blur faces / license plates in an image as the governance policy would."""
    from governance.engine import GovernanceEngine
    from governance.redaction import apply_redaction, redaction_config_from_engine
    from PIL import Image

    if not image.exists():
        rprint(f"[red]File not found: {image}[/red]")
        raise typer.Exit(code=1)
    engine = GovernanceEngine(config_path=str(config)) if config else GovernanceEngine()
    if not config:
        engine.load_preset("privacy_redaction")
    cfg = redaction_config_from_engine(engine)
    if cfg is None:
        rprint("[red]No enabled visual_redaction policy in that config.[/red]")
        raise typer.Exit(code=1)
    dets = None
    if detections:
        raw = json.loads(detections.read_text(encoding="utf-8"))
        dets = raw.get("objects", []) if isinstance(raw, dict) else raw
    report: list = []
    out = apply_redaction(Image.open(image), cfg, detections=dets, report=report)
    dest = output or image.with_name(f"{image.stem}.redacted{image.suffix}")
    out.save(dest)
    info = report[0].to_dict() if report else {}
    rprint(
        f"[green]Wrote {dest}[/green] — {info.get('regions', 0)} region(s)"
        f"{' (full frame: no face detector)' if info.get('full_frame') else ''}, "
        f"face detector: {info.get('face_detector') or '-'}"
    )


def fetch_face_model() -> None:
    """Download the OpenCV YuNet face model (~230 KB) used for redaction."""
    from governance.redaction import YUNET_URL, fetch_yunet_model

    rprint(f"Downloading {YUNET_URL}")
    path = fetch_yunet_model()
    rprint(f"[green]Saved {path}[/green]")
