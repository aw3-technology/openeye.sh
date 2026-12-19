"""Offline mode: OPENEYE_OFFLINE=1 (or ``openeye --offline``) never touches the network.

Every code path that fetches weights or registry data calls
:func:`ensure_online` first, so it fails with one clear message instead of a
DNS timeout. Offline mode also sets the Hugging Face / transformers /
ultralytics offline switches so libraries don't phone home at load time.
"""

from __future__ import annotations

import os

OFFLINE_ENV = "OPENEYE_OFFLINE"
_TRUTHY = {"1", "true", "yes", "on"}

# Library switches that make HF Hub, transformers and ultralytics stay local.
_LIBRARY_OFFLINE_ENV = {
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1",
    "YOLO_OFFLINE": "true",
}


class OfflineError(RuntimeError):
    """A network operation was attempted in offline mode."""


def is_offline() -> bool:
    return os.environ.get(OFFLINE_ENV, "").strip().lower() in _TRUTHY


def set_offline(enabled: bool = True) -> None:
    """Turn offline mode on for this process (used by ``--offline``)."""
    if enabled:
        os.environ[OFFLINE_ENV] = "1"
        apply_offline_env()


def apply_offline_env() -> None:
    """If offline, set the third-party offline env vars (without overriding)."""
    if not is_offline():
        return
    for key, value in _LIBRARY_OFFLINE_ENV.items():
        os.environ.setdefault(key, value)


def ensure_online(action: str) -> None:
    """Raise OfflineError if offline mode is on. ``action`` says what needed it."""
    if is_offline():
        raise OfflineError(
            f"Offline mode is on (OPENEYE_OFFLINE=1 / --offline): cannot {action}, "
            "which needs network access. Copy the weights in with "
            "`openeye unpack <bundle.tar>` (made on a connected machine with "
            "`openeye pack`), import a local file with `openeye pull ./model.pt --as NAME`, "
            "or unset OPENEYE_OFFLINE."
        )
