"""MCP progress notifications for long CLI calls (pull, bench).

The CLI has no machine-readable progress, so this reads its human output:
tqdm/huggingface_hub bars (``45%|████``), "Pulling X...", "Loading X...",
"Benchmarking X..." and success lines. Between recognisable lines a
heartbeat keeps the client informed (and its request alive) while the value
creeps toward the current stage's ceiling, since the spec requires the
progress value to increase with every notification.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

_PERCENT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)%")
_FRACTION = re.compile(r"\b(\d+)\s*/\s*(\d+)\b")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def clean(segment: str) -> str:
    return _ANSI.sub("", segment).strip()


def is_progress_bar(line: str) -> bool:
    """True for tqdm-style redraw lines, which don't belong in a final result."""
    return bool(_PERCENT.search(line)) and (
        "|" in line or "it/s" in line or "B/s" in line
    )


# Stage markers: (substring, progress floor, ceiling for that stage, message)
PULL_STAGES = [
    ("already downloaded", 100, 100, "Already downloaded"),
    ("Resuming download", 5, 95, "Resuming download"),
    ("Pulling", 5, 95, "Downloading weights"),
    ("Downloading", 5, 95, "Downloading weights"),
    ("Checksum OK", 97, 99, "Checksum verified"),
    ("Successfully pulled", 100, 100, "Done"),
]
BENCH_STAGES = [
    ("Loading", 5, 25, "Loading model"),
    ("Benchmarking", 30, 95, "Running benchmark"),
    ("Benchmark:", 100, 100, "Done"),
]


class ProgressReporter:
    """Turns CLI output segments into ``ctx.report_progress`` calls (0-100)."""

    def __init__(
        self,
        ctx: Any,
        stages: list[tuple[str, int, int, str]],
        *,
        heartbeat_s: float = 5.0,
        bar_range: tuple[int, int] = (5, 95),
    ) -> None:
        self.ctx = ctx
        self.stages = stages
        self.heartbeat_s = heartbeat_s
        self.bar_range = bar_range
        self.value = 0.0
        self.ceiling = 5.0
        self.message = "Starting"
        self.started = time.monotonic()
        self._last_sent = 0.0
        self._task: asyncio.Task | None = None

    async def _send(self, value: float, message: str) -> None:
        if self.ctx is None:
            return
        if value <= self.value and self._last_sent:
            return  # must strictly increase
        self.value = min(value, 100.0)
        self.message = message
        self._last_sent = time.monotonic()
        try:
            await self.ctx.report_progress(self.value, 100, message)
        except Exception:
            pass  # progress is best-effort; never fail the tool

    async def on_output(self, segment: str) -> None:
        line = clean(segment)
        if not line:
            return
        for marker, floor, ceiling, message in self.stages:
            if marker in line:
                self.ceiling = max(self.ceiling, ceiling)
                await self._send(max(floor, self.value + 0.01), message)
                return
        m = _PERCENT.search(line)
        if m and is_progress_bar(line):
            pct = min(float(m.group(1)), 100.0)
            lo, hi = self.bar_range
            frac = _FRACTION.search(line)
            detail = f" ({frac.group(1)}/{frac.group(2)})" if frac else ""
            await self._send(lo + (hi - lo) * pct / 100, f"{pct:.0f}%{detail}")

    async def _heartbeat(self) -> None:
        while True:
            await asyncio.sleep(self.heartbeat_s)
            if time.monotonic() - self._last_sent < self.heartbeat_s:
                continue
            elapsed = int(time.monotonic() - self.started)
            # Creep 10% of the way to the stage ceiling.
            nxt = self.value + max(0.01, (self.ceiling - self.value) * 0.1)
            if nxt >= self.ceiling:
                nxt = self.value + 0.01
            base = self.message.split(" (")[0]
            await self._send(nxt, f"{base} ({elapsed}s)")

    async def __aenter__(self) -> "ProgressReporter":
        await self._send(1, "Starting")
        if self.ctx is not None and self.heartbeat_s > 0:
            self._task = asyncio.create_task(self._heartbeat())
        return self

    async def __aexit__(self, *exc) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
