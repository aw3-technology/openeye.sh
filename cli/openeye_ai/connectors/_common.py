"""Helpers shared by detection connectors (ROS 2, MQTT)."""

from __future__ import annotations

from typing import Any


def extract_objects(result: Any) -> tuple[list[dict], int | None, int | None, str]:
    """Accept a PredictionResult dict/model, ``{"objects": [...]}`` or a list.

    Returns ``(objects, width, height, model)``; width/height are None when the
    result carries no image info.
    """
    if hasattr(result, "model_dump"):
        result = result.model_dump()
    if isinstance(result, list):
        return result, None, None, ""
    if not isinstance(result, dict):
        raise TypeError(f"Unsupported detection result: {type(result).__name__}")
    img = result.get("image") or {}
    return (
        list(result.get("objects") or result.get("detections") or []),
        img.get("width"),
        img.get("height"),
        str(result.get("model", "")),
    )


def bbox_pixels(
    obj: dict, width: int | None, height: int | None
) -> tuple[float, float, float, float]:
    """Return (center_x, center_y, size_x, size_y) in pixels (or normalised
    units when the image size is unknown)."""
    b = obj.get("bbox") or {}
    sx, sy = (width or 1), (height or 1)
    x, y = float(b.get("x", 0.0)), float(b.get("y", 0.0))
    w, h = float(b.get("w", 0.0)), float(b.get("h", 0.0))
    return (x + w / 2) * sx, (y + h / 2) * sy, w * sx, h * sy
