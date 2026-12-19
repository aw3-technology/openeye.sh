"""Glue between a live detection loop (``openeye watch``) and the rules engine.

``watch`` calls :func:`make_rules_hook` once and then ``hook(objects)`` per
frame. Actions run on a small thread pool so a slow webhook never stalls the
video loop.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from openeye_ai.rules.actions import run_action
from openeye_ai.rules.engine import Firing, RulesEngine, RulesError

logger = logging.getLogger(__name__)


class RulesHook:
    def __init__(
        self,
        engine: RulesEngine,
        *,
        allow_shell: bool = False,
        background: bool = True,
        on_fire: Callable[[Firing], None] | None = None,
    ) -> None:
        self.engine = engine
        self.allow_shell = allow_shell
        self.on_fire = on_fire
        self.fired: list[Firing] = []
        self._pool = (
            ThreadPoolExecutor(max_workers=4, thread_name_prefix="openeye-rules")
            if background
            else None
        )

    def _execute(self, firing: Firing) -> None:
        firing.results = [
            run_action(a, firing, allow_shell=self.allow_shell) for a in firing.actions
        ]

    def __call__(self, objects: list[dict], ts: float | None = None) -> list[Firing]:
        firings = self.engine.evaluate(objects, time.time() if ts is None else ts)
        for f in firings:
            self.fired.append(f)
            if self.on_fire:
                try:
                    self.on_fire(f)
                except Exception:
                    logger.exception("on_fire callback failed")
            if self._pool is not None:
                self._pool.submit(self._execute, f)
            else:
                self._execute(f)
        return firings

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True)


def _noop(objects: list[dict], ts: float | None = None) -> list[Firing]:
    return []


def make_rules_hook(
    rules_path: str | Path | None,
    *,
    allow_shell: bool = False,
    on_fire: Callable[[Firing], None] | None = None,
) -> Callable[..., list[Firing]]:
    """Return a per-frame callable; a no-op when ``rules_path`` is None."""
    if not rules_path:
        return _noop
    try:
        engine = RulesEngine.from_file(rules_path)
    except (RulesError, OSError) as e:
        import typer
        from rich import print as rprint

        rprint(f"[red]Rules: {e}[/red]")
        raise typer.Exit(code=1)
    if engine.has_shell_actions and not allow_shell:
        logger.warning(
            "%s has shell actions; they will be skipped (pass --allow-shell)",
            rules_path,
        )
    if on_fire is None:

        def on_fire(f: Firing) -> None:
            from rich.markup import escape

            from openeye_ai._cli_helpers import console

            console.print(f"[bold magenta]rule[/bold magenta] {escape(f.message)}")

    return RulesHook(engine, allow_shell=allow_shell, on_fire=on_fire)
