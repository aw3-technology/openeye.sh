"""``--backend coreml``: Apple Silicon acceleration for `openeye run`.

- ONNX models: same weights, ONNX Runtime's CoreMLExecutionProvider.
- Ultralytics models (yolov8, yolo26, imported .pt): exported once to a CoreML
  ``.mlpackage`` cached in ``~/.openeye/models/MODEL/.variant-coreml/`` and run
  through the generic Ultralytics adapter.
- Transformers/torch models: not convertible here; use ``--device mps``.
"""

from __future__ import annotations

import os
import platform
import shutil
import tempfile
from pathlib import Path
from typing import Any

from openeye_ai.utils.device import BACKEND_ENV

ULTRALYTICS_ADAPTERS = {"yolov8", "yolo26", "ultralytics"}


class BackendError(RuntimeError):
    """The backend can't be used for this model/machine (message is user-facing)."""


def is_ultralytics(info: dict[str, Any]) -> bool:
    return (
        info.get("framework") == "ultralytics"
        or str(info.get("adapter", "")) in ULTRALYTICS_ADAPTERS
    )


def wants_coreml(model: str, backend: str | None, variant: str | None) -> bool:
    """True when ``--backend coreml`` should go through prepare_coreml().

    A model that declares its own ``coreml`` variant keeps using it.
    """
    if (backend or "").lower() != "coreml" or variant:
        return False
    from openeye_ai.registry import load_registry

    info = load_registry().get(model) or {}
    return "coreml" not in (info.get("variants") or {})


def _ultralytics_weights(base_dir: Path, info: dict[str, Any]) -> Path:
    if info.get("filename") and (base_dir / info["filename"]).is_file():
        return base_dir / info["filename"]
    found = sorted(base_dir.glob("*.pt"))
    if not found:
        raise BackendError(f"No .pt weights in {base_dir} to export to CoreML.")
    return found[0]


def export_coreml(weights: Path, variant_dir: Path, imgsz: Any = None) -> Path:
    """Export an Ultralytics .pt to .mlpackage inside variant_dir."""
    import importlib.util

    if importlib.util.find_spec("coremltools") is None:
        # Ultralytics would otherwise try to pip-install it at export time.
        raise ImportError("coremltools", name="coremltools")
    from ultralytics import YOLO

    from openeye_ai.utils.download import mark_pulled

    variant_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=variant_dir.parent, prefix=".coreml-") as tmp:
        local = Path(tmp) / weights.name
        shutil.copy2(weights, local)
        kwargs: dict[str, Any] = {"format": "coreml"}
        if imgsz:
            kwargs["imgsz"] = imgsz
        exported = Path(YOLO(str(local)).export(**kwargs))
        staging = Path(tmp) / "variant"
        staging.mkdir()
        shutil.move(str(exported), str(staging / exported.name))
        if variant_dir.exists():
            shutil.rmtree(variant_dir)
        shutil.move(str(staging), str(variant_dir))
    mark_pulled(variant_dir)
    return variant_dir


def prepare_coreml(
    model: str, info: dict[str, Any], models_dir: Path
) -> tuple[dict[str, Any], Path, Any]:
    """Return (info, model_dir, adapter) to run ``model`` with CoreML.

    Raises BackendError / ImportError with user-facing messages.
    """
    from openeye_ai.registry import get_adapter, is_onnx_model

    if platform.system() != "Darwin":
        raise BackendError("--backend coreml needs macOS (Apple Silicon recommended).")
    base_dir = models_dir / model
    if not (base_dir / ".pulled").exists():
        raise BackendError(f"Model '{model}' not downloaded. Run: openeye pull {model}")

    if is_onnx_model(info):
        os.environ[BACKEND_ENV] = "coreml"
        return info, base_dir, get_adapter(model)

    if is_ultralytics(info):
        from openeye_ai.adapters.ultralytics_generic import Adapter

        variant_dir = base_dir / ".variant-coreml"
        if not (variant_dir / ".pulled").exists():
            export_coreml(
                _ultralytics_weights(base_dir, info),
                variant_dir,
                info.get("input_size"),
            )
        merged = dict(info, _variant="coreml")
        return merged, variant_dir, Adapter(task=info.get("task"))

    raise BackendError(
        f"--backend coreml isn't available for '{model}' ({info.get('adapter')}); "
        "it supports ONNX and Ultralytics models. For torch models on Apple "
        "Silicon use --device mps."
    )
