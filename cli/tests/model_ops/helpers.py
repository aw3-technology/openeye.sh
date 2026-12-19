"""Plain helpers for the model_ops tests (fixtures live in conftest.py)."""

from __future__ import annotations

from pathlib import Path

# Modules that bind MODELS_DIR at import time.
MODELS_DIR_MODULES = (
    "openeye_ai.registry",
    "openeye_ai.commands.models_pull",
    "openeye_ai.commands.models_remove",
    "openeye_ai.commands.inference.run",
)


def fake_onnx_file(path: Path, payload: bytes = b"fake-onnx-bytes") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path
