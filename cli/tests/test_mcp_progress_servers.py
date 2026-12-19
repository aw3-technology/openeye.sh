"""MCP progress notifications (pull/bench) and openeye_stop / openeye_servers.

Server tests spawn a harmless ``python -c 'sleep'`` child and only ever
signal PIDs they started themselves.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("mcp")

from openeye_ai.mcp import progress, server, servers, tools


class FakeCtx:
    def __init__(self):
        self.events: list[tuple[float, float | None, str | None]] = []

    async def report_progress(self, value, total=None, message=None):
        self.events.append((value, total, message))


def _assert_increasing(events):
    values = [e[0] for e in events]
    assert values == sorted(values) and len(set(values)) == len(values), values


# ── ProgressReporter ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_pull_progress_parses_tqdm_and_stages():
    ctx = FakeCtx()
    async with progress.ProgressReporter(ctx, progress.PULL_STAGES, heartbeat_s=0) as p:
        for line in [
            "Pulling YOLOv8...",
            "yolov8n.pt:  10%|█         | 0.6M/6.2M [00:01<00:09, 600kB/s]",
            "yolov8n.pt:  10%|█         | 0.6M/6.2M [00:01<00:09, 600kB/s]",  # dup
            "yolov8n.pt:  55%|█████▌    | 3.4M/6.2M [00:03<00:02, 1.1MB/s]",
            "yolov8n.pt: 100%|██████████| 6.2M/6.2M [00:05<00:00, 1.2MB/s]",
            "\x1b[32mChecksum OK for yolov8n.pt\x1b[0m",
            "Successfully pulled YOLOv8.",
        ]:
            await p.on_output(line)
    _assert_increasing(ctx.events)
    assert ctx.events[-1][:2] == (100, 100)
    assert any(m and m.startswith("55%") for _, _, m in ctx.events)
    assert all(total == 100 for _, total, _ in ctx.events)


@pytest.mark.asyncio
async def test_heartbeat_creeps_but_never_passes_stage():
    ctx = FakeCtx()
    async with progress.ProgressReporter(
        ctx, progress.BENCH_STAGES, heartbeat_s=0.01
    ) as p:
        await p.on_output("Loading YOLOv8...")
        await asyncio.sleep(0.15)
    _assert_increasing(ctx.events)
    assert len(ctx.events) > 3
    assert max(v for v, _, _ in ctx.events) < 25  # Loading stage ceiling
    assert "Loading model (" in ctx.events[-1][2]


@pytest.mark.asyncio
async def test_reporter_without_ctx_and_failing_ctx():
    async with progress.ProgressReporter(None, progress.PULL_STAGES) as p:
        await p.on_output("50%|")

    class Broken:
        async def report_progress(self, *a):
            raise RuntimeError("client went away")

    async with progress.ProgressReporter(
        Broken(), progress.PULL_STAGES, heartbeat_s=0
    ) as p:
        await p.on_output("Pulling X...")  # must not raise


def test_is_progress_bar():
    assert progress.is_progress_bar("x.pt:  45%|████ | 1M/2M [00:01, 1MB/s]")
    assert not progress.is_progress_bar("Accuracy improved 5%")


# ── Streaming runner + tools ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_cli_streaming_splits_carriage_returns(monkeypatch):
    monkeypatch.setattr(tools, "openeye_binary", lambda: sys.executable)
    seen = []
    script = (
        "import sys,time\n"
        "for i in (10, 50, 100):\n"
        "    sys.stderr.write(f'\\rfile: {i}%|##| {i}/100'); sys.stderr.flush()\n"
        "print('done ✓')\n"
    )
    result = await tools.run_cli_streaming(
        "-c", script, timeout=30, on_output=seen.append
    )
    assert result["returncode"] == 0
    assert result["stdout"] == "done ✓"
    assert [s for s in seen if "%" in s] == [
        "file: 10%|##| 10/100",
        "file: 50%|##| 50/100",
        "file: 100%|##| 100/100",
    ]


@pytest.mark.asyncio
async def test_run_cli_streaming_timeout(monkeypatch):
    monkeypatch.setattr(tools, "openeye_binary", lambda: sys.executable)
    result = await tools.run_cli_streaming(
        "-c", "import time; time.sleep(30)", timeout=0.5
    )
    assert result["returncode"] == -1
    assert "timed out" in result["stderr"]


@pytest.mark.asyncio
async def test_pull_tool_reports_progress_and_strips_bars(monkeypatch):
    async def fake_stream(*args, timeout, on_output):
        assert args == ("pull", "yolov8")
        for line in (
            "Pulling YOLOv8...",
            "y.pt: 40%|████ | 2M/5M",
            "Successfully pulled YOLOv8.",
        ):
            await on_output(line)
        return {
            "returncode": 0,
            "stdout": "Pulling YOLOv8...\nSuccessfully pulled YOLOv8.",
            "stderr": "y.pt: 40%|████ | 2M/5M\ry.pt: 100%|█████| 5M/5M",
        }

    monkeypatch.setattr(server, "run_cli_streaming", fake_stream)
    ctx = FakeCtx()
    out = await server.openeye_pull("yolov8", ctx=ctx)
    assert out == "Pulling YOLOv8...\nSuccessfully pulled YOLOv8."
    _assert_increasing(ctx.events)
    assert ctx.events[-1][0] == 100


@pytest.mark.asyncio
async def test_bench_tool_reports_progress(monkeypatch):
    async def fake_stream(*args, timeout, on_output):
        assert args == ("bench", "yolov8", "--runs", "5")
        for line in (
            "Loading YOLOv8...",
            "Benchmarking YOLOv8 (3 warmup, 5 runs)",
            "Benchmark: YOLOv8",
        ):
            await on_output(line)
        return {"returncode": 0, "stdout": "Benchmark: YOLOv8\nMean 3 ms", "stderr": ""}

    monkeypatch.setattr(server, "run_cli_streaming", fake_stream)
    ctx = FakeCtx()
    out = await server.openeye_bench("yolov8", runs=5, ctx=ctx)
    assert "Mean 3 ms" in out
    msgs = [m for _, _, m in ctx.events]
    assert (
        "Loading model" in msgs and "Running benchmark" in msgs and msgs[-1] == "Done"
    )


# ── openeye_servers / openeye_stop ──────────────────────────────────────


@pytest.fixture()
def openeye_home(tmp_path, monkeypatch):
    from openeye_ai import config

    monkeypatch.setattr(config, "OPENEYE_HOME", tmp_path / ".openeye")

    async def fake_health(port, timeout=2.0):
        return {"ok": True, "status": 200, "body": {"status": "ok", "port": port}}

    monkeypatch.setattr(servers, "health", fake_health)
    yield tmp_path / ".openeye"
    servers._children.clear()


@pytest.fixture()
def spawned():
    """Track PIDs this test started so teardown kills only those."""
    procs: list = []
    yield procs
    for p in procs:
        try:
            if isinstance(p, subprocess.Popen):
                p.kill()
                p.wait(5)
            elif p.returncode is None:
                p.kill()
        except (ProcessLookupError, OSError):
            pass


async def _spawn_sleeper(spawned):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-c", "import time; time.sleep(60)"
    )
    spawned.append(proc)
    return proc


@pytest.mark.asyncio
async def test_serve_records_list_and_stop(openeye_home, spawned, monkeypatch):
    proc = await _spawn_sleeper(spawned)

    async def fake_exec(*args, **kwargs):
        return proc

    real_wait_for = asyncio.wait_for
    real_exec = asyncio.create_subprocess_exec

    async def quick_wait_for(aw, timeout):
        return await real_wait_for(aw, timeout=min(timeout, 0.05))

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(asyncio, "wait_for", quick_wait_for)
    out = await server.openeye_serve("yolov8", port=8765)
    # Restore asyncio before stop() waits for real.
    monkeypatch.setattr(asyncio, "create_subprocess_exec", real_exec)
    monkeypatch.setattr(asyncio, "wait_for", real_wait_for)
    assert "openeye_stop" in out

    listed = json.loads(await server.openeye_servers())["servers"]
    assert len(listed) == 1
    row = listed[0]
    assert (row["pid"], row["port"], row["model"]) == (proc.pid, 8765, "yolov8")
    assert row["this_session"] is True and row["health"]["ok"] is True

    assert "No server started by openeye_serve" in await server.openeye_stop(port=9999)
    msg = await server.openeye_stop(port=8765)
    assert msg == f"Stopped yolov8 on port 8765 (PID {proc.pid})."
    assert proc.returncode is not None
    assert json.loads(await server.openeye_servers())["servers"] == []


@pytest.mark.asyncio
async def test_stop_requires_target(openeye_home):
    assert (await server.openeye_stop()).startswith("Error:")


@pytest.mark.asyncio
async def test_dead_and_recycled_pids_are_pruned_not_signalled(openeye_home, spawned):
    # A live process we did *not* record as a child, with a create_time that
    # doesn't match: it stands in for a recycled PID and must not be touched.
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    spawned.append(other)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    servers.registry_path().parent.mkdir(parents=True, exist_ok=True)
    servers._write(
        [
            {"pid": dead.pid, "port": 8001, "model": "m", "owner_pid": os.getpid()},
            {
                "pid": other.pid,
                "port": 8002,
                "model": "m",
                "owner_pid": os.getpid(),
                "create_time": 1.0,
            },
        ]
    )
    assert json.loads(await server.openeye_servers(check_health=False))["servers"] == []
    assert "No server started" in await server.openeye_stop(port=8002)
    assert other.poll() is None  # still running
    assert servers._read() == []


@pytest.mark.asyncio
async def test_other_session_needs_any_session(openeye_home, spawned):
    pytest.importorskip("psutil")  # tells a reaped-later zombie from a live server
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import time; time.sleep(60)",
            "openeye",
            "serve",
            "m",
            "8003",
        ]
    )
    spawned.append(proc)
    entry = {
        "pid": proc.pid,
        "port": 8003,
        "model": "m",
        "owner_pid": 1,  # some other MCP process
        "create_time": servers._create_time(proc.pid),
    }
    servers.registry_path().parent.mkdir(parents=True, exist_ok=True)
    servers._write([entry])

    listed = json.loads(await server.openeye_servers(check_health=False))["servers"]
    assert listed[0]["this_session"] is False

    msg = await server.openeye_stop(port=8003)
    assert "another OpenEye MCP session" in msg and proc.poll() is None

    msg = await server.openeye_stop(port=8003, any_session=True)
    assert msg.startswith("Stopped m on port 8003")
    assert proc.wait(5) is not None


def test_identity_uses_cmdline_without_create_time(openeye_home, spawned, monkeypatch):
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import time; time.sleep(60)",
            "openeye",
            "serve",
            "m",
            "8004",
        ]
    )
    spawned.append(proc)
    monkeypatch.setattr(servers, "_create_time", lambda pid: None)
    assert servers.identity({"pid": proc.pid, "port": 8004, "model": "m"}) == "match"
    assert servers.identity({"pid": proc.pid, "port": 9999, "model": "m"}) == "other"
