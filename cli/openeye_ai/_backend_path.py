"""Make the backend's ``perception`` and ``governance`` packages importable.

In a repo checkout they come from backend/src. In an installed wheel they come
from the copies bundled under openeye_ai/_vendor at build time (see the sdist
force-include in cli/pyproject.toml). The lookup is relative to this file, not
the working directory, so it behaves the same wherever the CLI is run from.
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_CHECKOUT_SRC = _HERE.parents[1] / "backend" / "src"
_VENDOR = _HERE / "_vendor"


def backend_src(package: str) -> Path | None:
    """Directory that contains ``package`` (checkout first, then the bundled copy)."""
    for src in (_CHECKOUT_SRC, _VENDOR):
        if (src / package).is_dir():
            return src
    return None


def ensure_importable(package: str) -> bool:
    """Put the directory holding ``package`` on sys.path. False if it isn't available."""
    src = backend_src(package)
    if src is None:
        return False
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    return True


def ensure_governance_importable() -> None:
    ensure_importable("governance")
