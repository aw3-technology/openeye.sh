"""Gated canary rollouts — `openeye fleet rollout` / `rollout-status`."""

from __future__ import annotations

import re
import time

import typer
from rich import print as rprint
from rich.markup import escape

from . import _helpers
from ._helpers import fleet_app

_HIGHER_IS_BETTER = {
    "fps",
    "accuracy",
    "map",
    "precision",
    "recall",
    "f1",
    "throughput",
}
_GATE_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*(<=|>=|<|>)\s*(-?[\d.]+)\s*$")


def _parse_kv(items: list[str], what: str) -> dict[str, str]:
    out = {}
    for item in items:
        if "=" not in item:
            rprint(f"[red]{what} must be NAME=VALUE, got {item!r}[/red]")
            raise typer.Exit(code=1)
        k, v = item.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def build_policy(
    *,
    canary: float,
    step: float,
    interval: str,
    max_failure_rate: float,
    max_offline_rate: float,
    max_cpu_increase: float | None,
    max_memory_increase: float | None,
    gates: list[str],
    max_regression: list[str],
    baseline: list[str],
    auto_rollback: bool,
) -> dict:
    from openeye_ai.rules.engine import RulesError, parse_duration

    try:
        interval_s = int(parse_duration(interval))
    except RulesError as e:
        rprint(f"[red]--interval: {e}[/red]")
        raise typer.Exit(code=1)
    metric_gates: dict[str, dict] = {}
    for g in gates:
        m = _GATE_RE.match(g)
        if not m:
            rprint(
                f"[red]--gate must look like latency_ms<=80 or fps>=10, got {g!r}[/red]"
            )
            raise typer.Exit(code=1)
        name, op, val = m.group(1), m.group(2), float(m.group(3))
        metric_gates.setdefault(name, {})["max" if op.startswith("<") else "min"] = val
    for name, spec in _parse_kv(max_regression, "--max-regression").items():
        spec, _, direction = spec.partition(":")
        pct = float(spec.rstrip("%")) / (100 if spec.endswith("%") else 1)
        hib = direction == "higher" if direction else name.lower() in _HIGHER_IS_BETTER
        metric_gates.setdefault(name, {}).update(
            {"max_regression": pct, "higher_is_better": hib}
        )
    baselines = {k: float(v) for k, v in _parse_kv(baseline, "--baseline").items()}
    return {
        "canary_percent": canary,
        "step_percent": step,
        "interval_seconds": interval_s,
        "max_failure_rate": max_failure_rate,
        "max_offline_rate": max_offline_rate,
        "max_cpu_increase": max_cpu_increase,
        "max_memory_increase": max_memory_increase,
        "metric_gates": metric_gates,
        "baseline_metrics": baselines,
        "auto_rollback": auto_rollback,
    }


def _print_eval(r: dict) -> None:
    style = {
        "advanced": "green",
        "completed": "bold green",
        "started": "green",
        "rolled_back": "bold red",
        "paused": "yellow",
    }.get(r.get("action", ""), "dim")
    h = r.get("health") or {}
    rprint(
        f"[{style}]{r.get('action')}[/{style}] stage {r.get('current_stage', 0) + 1} "
        f"[dim]{escape(r.get('reason', ''))}[/dim] "
        f"[dim](done {h.get('completed', 0)}, failed {h.get('failed', 0)}, "
        f"targets {h.get('targets', '?')})[/dim]"
    )


def _watch(dep_id: str, poll: float) -> None:
    while True:
        r = _helpers._post(f"/deployments/{dep_id}/rollout/evaluate")
        _print_eval(r)
        if r.get("action") in ("completed", "rolled_back", "paused", "noop"):
            if r.get("action") == "rolled_back":
                raise typer.Exit(code=2)
            return
        time.sleep(poll)


@fleet_app.command("rollout")
def rollout(
    model_id: str = typer.Argument(..., help="Model ID to roll out"),
    model_version: str = typer.Option(..., "--version", "-v", help="Model version"),
    canary: float = typer.Option(10, "--canary", help="Canary stage, % of devices"),
    step: float = typer.Option(25, "--step", help="Then grow in steps of this %"),
    interval: str = typer.Option("30m", "--interval", help="Soak time per stage"),
    group_id: str | None = typer.Option(None, "--group", "-g", help="Device group"),
    device_ids: str | None = typer.Option(
        None, "--devices", "-d", help="Comma-separated device IDs"
    ),
    model_url: str | None = typer.Option(None, "--url", help="Model weights URL"),
    checksum: str | None = typer.Option(None, "--checksum", help="SHA-256 of weights"),
    name: str | None = typer.Option(None, "--name", "-n", help="Deployment name"),
    max_failure_rate: float = typer.Option(
        0.2, "--max-failure-rate", help="Roll back above this failed-deploy share"
    ),
    max_offline_rate: float = typer.Option(
        0.25, "--max-offline-rate", help="Roll back above this offline/error share"
    ),
    max_cpu_increase: float | None = typer.Option(
        25.0, "--max-cpu-increase", help="CPU %-points over not-yet-updated devices"
    ),
    max_memory_increase: float | None = typer.Option(
        25.0, "--max-memory-increase", help="Memory %-points over old version"
    ),
    gate: list[str] = typer.Option(
        [], "--gate", help="Metric gate on device-reported metrics: latency_ms<=80"
    ),
    max_regression: list[str] = typer.Option(
        [], "--max-regression", help="NAME=20%[:higher|:lower] vs --baseline"
    ),
    baseline: list[str] = typer.Option([], "--baseline", help="NAME=VALUE baseline"),
    auto_rollback: bool = typer.Option(
        True, "--auto-rollback/--no-auto-rollback", help="Roll back on failed gates"
    ),
    watch: bool = typer.Option(
        False, "--watch", "-w", help="Drive and follow the rollout until it ends"
    ),
    poll: str = typer.Option("30s", "--poll", help="Polling interval with --watch"),
) -> None:
    """Gated canary rollout: canary %, step %, soak interval, auto-rollback."""
    if not group_id and not device_ids:
        rprint("[red]Give --group or --devices.[/red]")
        raise typer.Exit(code=1)
    policy = build_policy(
        canary=canary,
        step=step,
        interval=interval,
        max_failure_rate=max_failure_rate,
        max_offline_rate=max_offline_rate,
        max_cpu_increase=max_cpu_increase,
        max_memory_increase=max_memory_increase,
        gates=gate,
        max_regression=max_regression,
        baseline=baseline,
        auto_rollback=auto_rollback,
    )
    payload: dict = {
        "model_id": model_id,
        "model_version": model_version,
        "policy": policy,
    }
    if name:
        payload["name"] = name
    if group_id:
        payload["target_group_id"] = group_id
    if device_ids:
        payload["target_device_ids"] = [d.strip() for d in device_ids.split(",")]
    if model_url:
        payload["model_url"] = model_url
    if checksum:
        payload["model_checksum"] = checksum

    dep = _helpers._post("/deployments/rollout", payload)
    stages = " -> ".join(f"{s['percentage']:g}%" for s in dep.get("rollout_stages", []))
    rprint(f"[green]Rollout created:[/green] {dep['id']}  [dim]{stages}[/dim]")
    rprint(
        f"  every {policy['interval_seconds']}s | rollback to "
        f"{dep.get('rollback_version') or '—'} on failed gates"
    )
    if watch:
        from openeye_ai.rules.engine import parse_duration

        _watch(dep["id"], parse_duration(poll))


@fleet_app.command("rollout-status")
def rollout_status(
    deployment_id: str = typer.Argument(..., help="Deployment UUID"),
    evaluate: bool = typer.Option(
        True, "--evaluate/--no-evaluate", help="Run a gate check (may advance)"
    ),
) -> None:
    """Show a rollout's stage, health and history (and run one gate check)."""
    if evaluate:
        _print_eval(_helpers._post(f"/deployments/{deployment_id}/rollout/evaluate"))
    dep = _helpers._get(f"/deployments/{deployment_id}")
    state = dep.get("rollout_policy") or {}
    for h in state.get("history", [])[-10:]:
        rprint(
            f"  [dim]{h['at'][:19]}[/dim] {h['action']:<11} stage {h['stage'] + 1} "
            f"{escape(h.get('reason', ''))}"
        )
