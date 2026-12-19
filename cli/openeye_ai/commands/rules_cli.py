"""`openeye rules ...` — validate and dry-run trigger rules."""

from __future__ import annotations

import json

import typer
from rich import print as rprint
from rich.markup import escape
from rich.table import Table

from openeye_ai._cli_helpers import console

rules_app = typer.Typer(help="Triggers & actions: YAML rules over detections.")


def _load(path: str):
    from openeye_ai.rules.engine import RulesEngine, RulesError

    try:
        return RulesEngine.from_file(path)
    except (RulesError, OSError) as e:
        rprint(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1)


@rules_app.command("validate")
def rules_validate(path: str = typer.Argument(help="Rules YAML file")) -> None:
    """Check a rules file and list its rules."""
    engine = _load(path)
    table = Table(title=f"{len(engine.rules)} rule(s)")
    for col in ("Rule", "Class", "Zone", "Count", "For", "Cooldown", "Actions"):
        table.add_column(col)
    for r in engine.rules:
        table.add_row(
            r.name,
            ", ".join(sorted(r.classes)) if r.classes else "any",
            r.zone or "—",
            f"{r.count_op} {r.count_n}",
            f"{r.hold_s:g}s",
            f"{r.cooldown_s:g}s",
            ", ".join(a["type"] for a in r.actions),
        )
    console.print(table)


@rules_app.command("test")
def rules_test(
    path: str = typer.Argument(help="Rules YAML file"),
    events: str = typer.Option(
        ..., "--events", "-e", help='JSONL frames: {"ts": ..., "objects": [...]}'
    ),
    execute: bool = typer.Option(
        False, "--execute", help="Actually run actions (default: dry run)"
    ),
    allow_shell: bool = typer.Option(
        False, "--allow-shell", help="Allow shell actions with --execute"
    ),
    as_json: bool = typer.Option(False, "--json", help="Print firings as JSON lines"),
) -> None:
    """Replay recorded frames through the rules and show what would fire."""
    from openeye_ai.rules.actions import run_action
    from openeye_ai.rules.engine import RulesError, load_events

    engine = _load(path)
    try:
        frames = load_events(events)
    except (RulesError, OSError) as e:
        rprint(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1)

    total = 0
    for ts, objects in frames:
        for f in engine.evaluate(objects, ts):
            total += 1
            if execute:
                f.results = [
                    run_action(a, f, allow_shell=allow_shell) for a in f.actions
                ]
            if as_json:
                print(json.dumps(f.to_dict()))
                continue
            acts = ", ".join(a["type"] for a in f.actions)
            rprint(
                f"[magenta]{f.context()['ts']}[/magenta] "
                f"[bold]{escape(f.message)}[/bold] -> {acts}"
                + ("" if execute else " [dim](dry run)[/dim]")
            )
            for res in f.results:
                style = "green" if res["ok"] else "red"
                rprint(f"    [{style}]{res['type']}: {escape(res['detail'])}[/{style}]")
    if not as_json:
        rprint(f"[dim]{len(frames)} frames, {total} firing(s)[/dim]")
