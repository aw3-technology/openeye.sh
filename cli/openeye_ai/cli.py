"""OpenEye CLI — Ollama for vision AI models."""

from __future__ import annotations

import sys
from typing import Optional

import typer
from rich import print as rprint

from openeye_ai import __version__
from openeye_ai.config import ensure_dirs

# Redirected output (`openeye docs > ref.md`, JSON piped to another tool) uses
# the locale encoding, which is cp1252 on Windows and can't encode "→" or "—".
for _stream in (sys.stdout, sys.stderr):
    try:
        if not _stream.isatty():
            _stream.reconfigure(encoding="utf-8")
    except (AttributeError, OSError, ValueError):
        pass  # replaced or closed stream (tests, embedding)

app = typer.Typer(
    name="openeye",
    help="Ollama for vision AI models. Pull, run, and serve computer-vision models from your terminal.",
    add_completion=False,
    no_args_is_help=True,
)


def version_callback(value: bool) -> None:
    if value:
        rprint(f"[bold]openeye-sh[/bold] v{__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        "-v",
        help="Show version.",
        callback=version_callback,
        is_eager=True,
    ),
    offline: bool = typer.Option(
        False,
        "--offline",
        help="Never use the network (same as OPENEYE_OFFLINE=1).",
    ),
) -> None:
    """OpenEye — Ollama for vision AI models."""
    from openeye_ai.utils.offline import apply_offline_env, set_offline

    if offline:
        set_offline()
    apply_offline_env()
    ensure_dirs()


# ── Model management commands ─────────────────────────────────────────

from openeye_ai.commands.models import (
    add_model,
    list_models,
    pull,
    register_adapter,
    remove,
    update_registry,
)

app.command("list")(list_models)
app.command()(pull)
app.command()(remove)
app.command("add-model")(add_model)
app.command("register-adapter")(register_adapter)
app.command("update-registry")(update_registry)

# `openeye models info|list|pull|remove` and air-gapped bundles
from openeye_ai.commands.models_bundle import pack as pack_models
from openeye_ai.commands.models_bundle import unpack as unpack_models
from openeye_ai.commands.models_info import models_info

models_app = typer.Typer(help="Inspect and manage models.", no_args_is_help=True)
models_app.command("info")(models_info)
models_app.command("list")(list_models)
models_app.command("pull")(pull)
models_app.command("remove")(remove)
app.add_typer(models_app, name="models")
app.command("pack")(pack_models)
app.command("unpack")(unpack_models)

# ── Inference commands ────────────────────────────────────────────────

from openeye_ai.commands.inference import bench, run, serve, watch

app.command()(run)
app.command()(bench)
app.command()(serve)
app.command()(watch)

# ── Demo commands ─────────────────────────────────────────────────────

from openeye_ai.commands.demo import g1_demo, vlm_demo

app.command("g1-demo")(g1_demo)
app.command("vlm-demo")(vlm_demo)

# ── Config subcommands ────────────────────────────────────────────────

from openeye_ai.commands.config import config_app

app.add_typer(config_app, name="config")

# ── Fleet subcommands ─────────────────────────────────────────────────

from openeye_ai.commands.fleet import fleet_app

app.add_typer(fleet_app, name="fleet")

# ── MLOps subcommands ─────────────────────────────────────────────────

from openeye_ai.commands.mlops import mlops_app

app.add_typer(mlops_app, name="mlops")

# ── Governance subcommands ───────────────────────────────────────────

from openeye_ai.commands.governance import govern_app

app.add_typer(govern_app, name="govern")

# ── Agent subcommands ────────────────────────────────────────────────

from openeye_ai.commands.agent_cli import agent_app

app.add_typer(agent_app, name="agent")

# ── Hosted API subcommands ───────────────────────────────────────────

from openeye_ai.commands.api_cli import api_app

app.add_typer(api_app, name="api")

# ── Server utility commands ──────────────────────────────────────────

from openeye_ai.commands.server_cli import (
    health,
    nebius_stats,
    server_config_get,
    server_config_set,
)

app.command("health")(health)
app.command("nebius-stats")(nebius_stats)
app.command("server-config-get")(server_config_get)
app.command("server-config-set")(server_config_set)

# ── Docs command ─────────────────────────────────────────────────

from openeye_ai.commands.docs import docs

app.command("docs")(docs)

# ── Doctor command ───────────────────────────────────────────────

from openeye_ai.commands.doctor import doctor

app.command("doctor")(doctor)

# ── Rules (triggers & actions) ───────────────────────────────────

from openeye_ai.commands.rules_cli import rules_app

app.add_typer(rules_app, name="rules")
