"""Small helpers shared by adapters (no heavy imports at module level)."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

from PIL import Image


def norm_bbox(
    x1: float, y1: float, x2: float, y2: float, w_img: int, h_img: int
) -> dict[str, float]:
    """Pixel xyxy -> normalized {x, y, w, h}, clamped to the image."""
    x1, x2 = max(0.0, min(x1, w_img)), max(0.0, min(x2, w_img))
    y1, y2 = max(0.0, min(y1, h_img)), max(0.0, min(y2, h_img))
    return {
        "x": round(x1 / w_img, 4),
        "y": round(y1 / h_img, 4),
        "w": round(max(0.0, x2 - x1) / w_img, 4),
        "h": round(max(0.0, y2 - y1) / h_img, 4),
    }


def image_to_b64png(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def hf_snapshot(
    repo_id: str,
    model_dir: Path,
    *,
    allow_patterns: list[str] | None = None,
    ignore_patterns: list[str] | None = None,
) -> Path:
    """snapshot_download with patterns, so we skip duplicate .bin/flax/tf weights."""
    from huggingface_hub import snapshot_download

    model_dir.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, Any] = {"repo_id": repo_id, "local_dir": str(model_dir)}
    if allow_patterns:
        kwargs["allow_patterns"] = allow_patterns
    if ignore_patterns:
        kwargs["ignore_patterns"] = ignore_patterns
    snapshot_download(**kwargs)
    return model_dir


def parse_labels(prompt: str) -> list[str]:
    """Split a prompt like "cat, dog. car | bus" into labels."""
    import re

    parts = re.split(r"[,;|\n]|\.(?:\s|$)", prompt)
    return [p.strip() for p in parts if p.strip()]
