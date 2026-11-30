"""Make the backend's ``governance`` package importable.

In a repo checkout it comes from backend/src. In an installed wheel it comes
from the copy bundled under openeye_ai/_vendor at build time.
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_CHECKOUT_SRC = _HERE.parents[1] / "backend" / "src"
_VENDOR = _HERE / "_vendor"


def ensure_governance_importable() -> None:
    src = _CHECKOUT_SRC if (_CHECKOUT_SRC / "governance").is_dir() else _VENDOR
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
