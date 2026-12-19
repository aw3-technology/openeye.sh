"""Async subprocess runner for OpenEye CLI commands."""

from __future__ import annotations

import asyncio
import functools
import shutil
import sysconfig


@functools.cache
def openeye_binary() -> str:
    """Find the ``openeye`` binary.

    Checks this interpreter's scripts dir first (``bin/`` on POSIX,
    ``Scripts\\`` on Windows), then PATH. Resolved on first use so the hosted
    ``openeye_api_*`` tools work even when the CLI isn't installed.
    """
    found = shutil.which("openeye", path=sysconfig.get_path("scripts"))
    found = found or shutil.which("openeye")
    if found:
        return found

    raise FileNotFoundError(
        "Could not find the 'openeye' binary. Install it with: "
        'pipx install "openeye-sh[mcp]"'
    )


def _child_env() -> dict[str, str]:
    """The CLI's environment, forced to UTF-8 so Windows consoles' code pages
    can't make it fail on output such as \u2713 (we decode as UTF-8)."""
    import os

    return {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


async def run_cli(
    *args: str,
    timeout: float = 60,
    stdin_data: str | None = None,
) -> dict:
    """Run an ``openeye`` subcommand and return structured output.

    Returns a dict with keys ``returncode``, ``stdout``, ``stderr``.
    """
    try:
        binary = openeye_binary()
    except FileNotFoundError as exc:
        return {"returncode": -1, "stdout": "", "stderr": str(exc)}
    proc = await asyncio.create_subprocess_exec(
        binary,
        *args,
        stdin=asyncio.subprocess.PIPE if stdin_data else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_child_env(),
    )

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(input=stdin_data.encode() if stdin_data else None),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": f"Command timed out after {timeout}s",
        }

    return {
        "returncode": proc.returncode,
        "stdout": stdout_bytes.decode(errors="replace").strip(),
        "stderr": stderr_bytes.decode(errors="replace").strip(),
    }


async def run_cli_streaming(
    *args: str,
    timeout: float = 60,
    on_output=None,
) -> dict:
    """Like ``run_cli`` but calls ``on_output(segment)`` as output arrives.

    Output is split on newlines *and* carriage returns, so tqdm/rich progress
    bars (which redraw with ``\\r``) produce one segment per redraw.
    ``on_output`` may be sync or async; its exceptions are swallowed so a
    broken progress channel never fails the command.
    """
    import codecs
    import inspect
    import re

    try:
        binary = openeye_binary()
    except FileNotFoundError as exc:
        return {"returncode": -1, "stdout": "", "stderr": str(exc)}
    proc = await asyncio.create_subprocess_exec(
        binary,
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_child_env(),
    )
    buffers: dict[str, list[str]] = {"stdout": [], "stderr": []}
    splitter = re.compile(r"[\r\n]+")

    async def emit(segment: str) -> None:
        segment = segment.strip()
        if not segment or on_output is None:
            return
        try:
            res = on_output(segment)
            if inspect.isawaitable(res):
                await res
        except Exception:
            pass

    async def pump(stream, name: str) -> None:
        pending = ""
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while True:
            chunk = await stream.read(4096)
            if not chunk:
                break
            text = decoder.decode(chunk)
            buffers[name].append(text)
            pending += text
            *complete, pending = splitter.split(pending)
            for seg in complete:
                await emit(seg)
        await emit(pending)

    async def run() -> None:
        await asyncio.gather(pump(proc.stdout, "stdout"), pump(proc.stderr, "stderr"))
        await proc.wait()

    try:
        await asyncio.wait_for(run(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return {
            "returncode": -1,
            "stdout": "".join(buffers["stdout"]).strip(),
            "stderr": f"Command timed out after {timeout}s",
        }

    return {
        "returncode": proc.returncode,
        "stdout": "".join(buffers["stdout"]).strip(),
        "stderr": "".join(buffers["stderr"]).strip(),
    }
