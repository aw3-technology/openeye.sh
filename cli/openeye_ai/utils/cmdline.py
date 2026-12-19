"""Cross-platform command-line splitting for user-supplied commands.

Commands are always run as an argument list without a shell. On POSIX this
is ``shlex.split``; on Windows ``shlex`` in POSIX mode would eat backslashes
in paths, so it splits in non-POSIX mode and strips the surrounding quotes.
"""

from __future__ import annotations

import os
import shlex


def split_command(cmd: str | list[str], *, windows: bool | None = None) -> list[str]:
    if isinstance(cmd, list):
        return [str(a) for a in cmd]
    if windows is None:
        windows = os.name == "nt"
    if not windows:
        return shlex.split(cmd)
    out = []
    for tok in shlex.split(cmd, posix=False):
        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in "\"'":
            tok = tok[1:-1]
        out.append(tok)
    return out
