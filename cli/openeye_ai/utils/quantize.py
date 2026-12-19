"""Build fp16 / int8 variants of ONNX models locally.

``openeye pull MODEL --variant int8`` (or ``run MODEL --variant int8`` on
demand) writes ``~/.openeye/models/MODEL/.variant-int8/<stem>_int8.onnx``
next to the base weights, plus a ``variant.json`` recording how it was made
and its sha256. No network access: only the downloaded base file is read.

- int8: dynamic quantization (``onnxruntime.quantization.quantize_dynamic``),
  weights to int8, activations quantized at run time. Best on CPU.
- fp16: ``onnxruntime.transformers.float16.convert_float_to_float16`` with
  float32 inputs/outputs kept, so preprocessing is unchanged. Best on GPU/CoreML.

Needs ``pip install "openeye-sh[quantize]"`` (onnxruntime + onnx).
"""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openeye_ai.registry import DERIVED_VARIANTS


def find_onnx(model_dir: Path) -> Path:
    files = sorted(model_dir.glob("*.onnx"))
    if not files:
        raise FileNotFoundError(f"No .onnx file in {model_dir} to quantize")
    if len(files) > 1:
        raise ValueError(
            f"{model_dir} holds several .onnx files ({', '.join(f.name for f in files)}); "
            "cannot tell which to quantize"
        )
    return files[0]


def convert_onnx(src: Path, dest: Path, variant: str) -> None:
    """Write the ``variant`` (fp16|int8) of ``src`` to ``dest``."""
    if variant == "int8":
        from onnxruntime.quantization import QuantType, quantize_dynamic

        quantize_dynamic(str(src), str(dest), weight_type=QuantType.QInt8)
    elif variant == "fp16":
        import onnx
        from onnxruntime.transformers.float16 import convert_float_to_float16

        model = onnx.load(str(src))
        model16 = convert_float_to_float16(model, keep_io_types=True)
        onnx.save(model16, str(dest))
    else:
        raise ValueError(
            f"Unknown variant '{variant}'. Derivable: {', '.join(DERIVED_VARIANTS)}"
        )


def derive_variant(base_dir: Path, variant_dir: Path, variant: str) -> dict[str, Any]:
    """Build the variant from the ONNX file in base_dir. Returns variant.json data."""
    from openeye_ai.utils.checksum import compute_checksum
    from openeye_ai.utils.download import mark_pulled

    if variant not in DERIVED_VARIANTS:
        raise ValueError(
            f"Unknown variant '{variant}'. Derivable: {', '.join(DERIVED_VARIANTS)}"
        )
    src = find_onnx(base_dir)
    out_name = f"{src.stem}_{variant}.onnx"
    variant_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=variant_dir.parent, prefix=".derive-") as tmp:
        staging = Path(tmp) / "variant"
        staging.mkdir()
        convert_onnx(src, staging / out_name, variant)
        out = staging / out_name
        meta = {
            "variant": variant,
            "quantization": variant,
            "method": "dynamic-int8 (onnxruntime)"
            if variant == "int8"
            else "fp16 (keep_io_types)",
            "filename": out_name,
            "derived_from": src.name,
            "base_sha256": compute_checksum(src),
            "sha256": compute_checksum(out),
            "size_mb": round(out.stat().st_size / (1024 * 1024), 2),
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        (staging / "variant.json").write_text(json.dumps(meta, indent=2), "utf-8")
        if variant_dir.exists():
            shutil.rmtree(variant_dir)
        shutil.move(str(staging), str(variant_dir))
    mark_pulled(variant_dir)
    return meta


def record_variant(model: str, meta: dict[str, Any]) -> None:
    """Record a built variant in the user catalog entry (imported models only).

    Built-in models keep the record in the variant's variant.json instead, so
    their models.yaml entry isn't shadowed by a partial user copy.
    """
    from openeye_ai.registry import load_user_registry, save_user_registry

    user = load_user_registry()
    entry = user["models"].get(model)
    if entry is None:
        return
    variants = entry.setdefault("variants", {}) or {}
    variants[meta["variant"]] = {
        "filename": meta["filename"],
        "size_mb": meta["size_mb"] or 0.01,
        "derive": meta["variant"],
        "quantization": meta["quantization"],
        "checksum": {"algorithm": "sha256", "value": meta["sha256"]},
    }
    entry["variants"] = variants
    save_user_registry(user)
