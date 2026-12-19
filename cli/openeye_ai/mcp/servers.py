"""Servers started by ``openeye_serve``, tracked so they can be listed and stopped.

Every server the MCP tool starts is recorded in ``~/.openeye/mcp-servers.json``
with its PID, port, model and process start time. ``openeye_stop`` only ever
signals a PID from that file, and only after checking the process is still
the one that was recorded (same start time, or a command line of
``openeye serve <model> --port <port>``), so a recycled PID is never hit.
Nothing here finds processes by name or pattern.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

# Live asyncio handles for servers this MCP process started. A child that has
# not been reaped keeps its PID, so these are always safe to signal.
_children: dict[int, asyncio.subprocess.Process] = {}


def registry_path() -> Path:
    from openeye_ai import config

    return config.OPENEYE_HOME / "mcp-servers.json"


@contextlib.contextmanager
def _locked() -> Iterator[None]:
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    try:
        import fcntl
    except ImportError:  # Windows: lock the first byte with msvcrt
        import msvcrt

        with open(lock_path, "a+b") as lock:
            lock.seek(0)
            # LK_LOCK retries for ~10 s, then raises; loop until we get it.
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    continue
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        return
    with open(lock_path, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _read() -> list[dict[str, Any]]:
    try:
        data = json.loads(registry_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict) and isinstance(e.get("pid"), int)]


def _write(entries: list[dict[str, Any]]) -> None:
    path = registry_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# ── Process inspection (by PID only) ─────────────────────────────────────


def _create_time(pid: int) -> float | None:
    try:
        import psutil

        return psutil.Process(pid).create_time()
    except Exception:
        return None


def _cmdline(pid: int) -> list[str] | None:
    """The process's argv, or None if it can't be read."""
    try:
        import psutil

        return psutil.Process(pid).cmdline()
    except ImportError:
        pass
    except Exception:
        return None
    if sys.platform == "win32":
        return None
    try:
        out = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    return out.stdout.split()


def _alive(pid: int) -> bool:
    child = _children.get(pid)
    if child is not None:
        return child.returncode is None
    try:
        import psutil

        try:
            return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False
        except psutil.Error:
            pass
    except ImportError:
        pass
    if sys.platform == "win32":
        return _cmdline(pid) is not None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def identity(entry: dict[str, Any]) -> str:
    """'ours' / 'match' (safe to signal), 'gone', 'other' or 'unknown'."""
    pid = entry["pid"]
    child = _children.get(pid)
    if child is not None:
        return "ours" if child.returncode is None else "gone"
    if not _alive(pid):
        return "gone"
    recorded = entry.get("create_time")
    actual = _create_time(pid)
    if recorded is not None and actual is not None:
        return "match" if abs(actual - recorded) < 1.0 else "other"
    argv = _cmdline(pid)
    if argv is None:
        return "unknown"
    joined = " ".join(argv)
    expected = ("serve", str(entry.get("model", "")), str(entry.get("port", "")))
    if "openeye" in joined and all(tok in argv for tok in expected):
        return "match"
    return "other"


# ── Registry operations ──────────────────────────────────────────────────


def record(
    proc: asyncio.subprocess.Process, *, port: int, model: str, log: Path
) -> dict[str, Any]:
    _children[proc.pid] = proc
    entry = {
        "pid": proc.pid,
        "port": port,
        "model": model,
        "log": str(log),
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "create_time": _create_time(proc.pid),
        "owner_pid": os.getpid(),
    }
    with _locked():
        entries = [e for e in _read() if e["pid"] != proc.pid]
        entries.append(entry)
        _write(entries)
    return entry


def prune() -> list[dict[str, Any]]:
    """Drop entries whose process exited or whose PID now belongs to
    something else; return the rest, each with an ``identity`` field."""
    with _locked():
        kept = []
        for e in _read():
            ident = identity(e)
            if ident in ("gone", "other"):
                _children.pop(e["pid"], None)
                continue
            kept.append(e)
        _write(kept)
    return [{**e, "identity": identity(e)} for e in kept]


def _forget(pid: int) -> None:
    _children.pop(pid, None)
    with _locked():
        _write([e for e in _read() if e["pid"] != pid])


async def _wait_exit(pid: int, timeout: float) -> bool:
    child = _children.get(pid)
    if child is not None:
        try:
            await asyncio.wait_for(child.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        await asyncio.sleep(0.2)
    return not _alive(pid)


async def stop(
    *,
    port: int | None = None,
    pid: int | None = None,
    any_session: bool = False,
    timeout: float = 10.0,
) -> list[str]:
    """Stop recorded servers matching ``port``/``pid``. Returns status lines.

    By default only servers started by this MCP process are touched;
    ``any_session`` widens that to every server recorded by any openeye MCP
    process (e.g. one left running after a client restart).
    """
    entries = prune()
    me = os.getpid()
    matches = [
        e
        for e in entries
        if (port is None or e["port"] == port) and (pid is None or e["pid"] == pid)
    ]
    if not matches:
        return []
    lines = []
    for e in matches:
        label = f"{e['model']} on port {e['port']} (PID {e['pid']})"
        if e.get("owner_pid") != me and e["pid"] not in _children and not any_session:
            lines.append(
                f"Skipped {label}: started by another OpenEye MCP session "
                f"(PID {e.get('owner_pid')}). Pass any_session=true to stop it."
            )
            continue
        if e["identity"] not in ("ours", "match"):
            lines.append(
                f"Skipped {label}: cannot confirm that PID still belongs to the "
                "server that was started (install psutil to check). Not signalled."
            )
            continue
        try:
            os.kill(e["pid"], signal.SIGTERM)
        except ProcessLookupError:
            _forget(e["pid"])
            lines.append(f"{label} had already exited.")
            continue
        except PermissionError as err:
            lines.append(f"Could not stop {label}: {err}")
            continue
        if await _wait_exit(e["pid"], timeout):
            lines.append(f"Stopped {label}.")
        elif hasattr(signal, "SIGKILL"):
            with contextlib.suppress(ProcessLookupError):
                os.kill(e["pid"], signal.SIGKILL)
            await _wait_exit(e["pid"], 3)
            lines.append(f"Killed {label} (it ignored SIGTERM for {timeout:.0f}s).")
        else:
            lines.append(f"Sent stop to {label}; it has not exited yet.")
            continue
        _forget(e["pid"])
    return lines


async def health(port: int, timeout: float = 2.0) -> dict[str, Any]:
    import httpx

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"http://127.0.0.1:{port}/health")
    except httpx.HTTPError as e:
        return {"ok": False, "error": type(e).__name__}
    try:
        body: Any = resp.json()
    except ValueError:
        body = resp.text[:200]
    return {"ok": resp.status_code == 200, "status": resp.status_code, "body": body}


async def list_servers(check_health: bool = True) -> list[dict[str, Any]]:
    entries = prune()
    me = os.getpid()
    out = []
    healths = await asyncio.gather(
        *(health(e["port"]) for e in entries) if check_health else []
    )
    for i, e in enumerate(entries):
        row = {
            "pid": e["pid"],
            "port": e["port"],
            "model": e["model"],
            "started_at": e.get("started_at"),
            "log": e.get("log"),
            "this_session": e.get("owner_pid") == me or e["pid"] in _children,
        }
        if check_health:
            row["health"] = healths[i]
        out.append(row)
    return out
