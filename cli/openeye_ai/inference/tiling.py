"""Sliced (tiled) inference for large images, SAHI-style.

The image is cut into overlapping ``tile x tile`` windows, the detector runs on
each window (plus once on the full image so large objects are not lost), boxes
are mapped back to full-image normalized coordinates and merged with NMS.
"""

from __future__ import annotations

from typing import Any, Callable

from PIL import Image

from openeye_ai.inference.postprocess import nms

DEFAULT_MERGE_IOU = 0.5


def _starts(length: int, tile: int, stride: int) -> list[int]:
    if length <= tile:
        return [0]
    starts = list(range(0, length - tile + 1, stride))
    if starts[-1] + tile < length:
        starts.append(length - tile)  # last window flush with the edge
    return starts


def tile_windows(
    width: int, height: int, tile: int, overlap: float
) -> list[tuple[int, int, int, int]]:
    """Return ``(x0, y0, x1, y1)`` pixel windows covering the image."""
    if tile <= 0:
        raise ValueError("tile size must be positive")
    if not 0 <= overlap < 1:
        raise ValueError("overlap must be in [0, 1)")
    stride = max(1, int(round(tile * (1 - overlap))))
    windows = []
    for y0 in _starts(height, tile, stride):
        for x0 in _starts(width, tile, stride):
            windows.append((x0, y0, min(x0 + tile, width), min(y0 + tile, height)))
    return windows


def _to_global(
    obj: dict, window: tuple[int, int, int, int], width: int, height: int
) -> dict:
    x0, y0, x1, y1 = window
    tw, th = x1 - x0, y1 - y0
    b = obj["bbox"]
    out = dict(obj)
    out["bbox"] = {
        "x": round((x0 + b["x"] * tw) / width, 4),
        "y": round((y0 + b["y"] * th) / height, 4),
        "w": round(b["w"] * tw / width, 4),
        "h": round(b["h"] * th / height, 4),
    }
    return out


def predict_tiled(
    predict: Callable[[Image.Image], dict[str, Any]],
    image: Image.Image,
    tile: int,
    overlap: float = 0.2,
    *,
    merge_iou: float | None = None,
    include_full: bool = True,
) -> dict[str, Any]:
    """Run ``predict`` per tile and merge detections into one result dict."""
    width, height = image.size
    windows = tile_windows(width, height, tile, overlap)
    objects: list[dict] = []
    total_ms = 0.0
    passes = 0

    if include_full and len(windows) > 1:
        res = predict(image)
        objects.extend(res.get("objects") or [])
        total_ms += float(res.get("inference_ms", 0.0))
        passes += 1

    for window in windows:
        crop = image.crop(window) if window != (0, 0, width, height) else image
        res = predict(crop)
        total_ms += float(res.get("inference_ms", 0.0))
        passes += 1
        for obj in res.get("objects") or []:
            objects.append(_to_global(obj, window, width, height))

    merged = nms(objects, merge_iou if merge_iou is not None else DEFAULT_MERGE_IOU)
    return {
        "objects": merged,
        "depth_map": None,
        "inference_ms": round(total_ms, 2),
        "_tiles": passes,
    }
