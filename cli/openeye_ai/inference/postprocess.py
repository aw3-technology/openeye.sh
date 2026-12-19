"""Detection post-processing: class/area/confidence filters, NMS, top-k.

All functions work on the adapter result dict format (normalized ``bbox``
dicts with ``x, y, w, h``) and never mutate their input lists.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any


@dataclass
class FilterOptions:
    """Post-processing options shared by every input type."""

    confidence: float | None = None
    classes: list[str] | None = None
    iou: float | None = None
    max_det: int | None = None
    min_area: float | None = None

    @property
    def active(self) -> bool:
        return any(
            v is not None
            for v in (
                self.confidence,
                self.classes,
                self.iou,
                self.max_det,
                self.min_area,
            )
        )


def parse_classes(value: str | None) -> list[str] | None:
    """Parse ``"person, car"`` into ``["person", "car"]`` (None if empty)."""
    if not value:
        return None
    classes = [c.strip() for c in value.split(",") if c.strip()]
    return classes or None


def box_iou(a: dict, b: dict) -> float:
    """IoU of two normalized ``{x, y, w, h}`` boxes."""
    ax2, ay2 = a["x"] + a["w"], a["y"] + a["h"]
    bx2, by2 = b["x"] + b["w"], b["y"] + b["h"]
    iw = min(ax2, bx2) - max(a["x"], b["x"])
    ih = min(ay2, by2) - max(a["y"], b["y"])
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else 0.0


def nms(
    objects: list[dict], iou_threshold: float, *, class_aware: bool = True
) -> list[dict]:
    """Greedy non-maximum suppression, highest confidence first."""
    ordered = sorted(objects, key=lambda o: o.get("confidence", 0.0), reverse=True)
    kept: list[dict] = []
    for obj in ordered:
        suppressed = False
        for k in kept:
            if class_aware and k.get("label") != obj.get("label"):
                continue
            if box_iou(k["bbox"], obj["bbox"]) > iou_threshold:
                suppressed = True
                break
        if not suppressed:
            kept.append(obj)
    return kept


def _min_area_px(min_area: float, width: int, height: int) -> float:
    """``min_area`` < 1 is a fraction of the image area, otherwise pixels."""
    if min_area < 1:
        return min_area * width * height
    return min_area


def apply_filters(
    result: dict[str, Any], opts: FilterOptions, width: int, height: int
) -> dict[str, Any]:
    """Apply ``opts`` to an adapter result dict, returning a new dict."""
    if not opts.active:
        return result
    out = dict(result)
    objects = out.get("objects")
    if objects:
        objs = list(objects)
        if opts.confidence is not None:
            objs = [o for o in objs if o.get("confidence", 0) >= opts.confidence]
        if opts.classes:
            wanted = {c.lower() for c in opts.classes}
            objs = [o for o in objs if str(o.get("label", "")).lower() in wanted]
        if opts.min_area is not None:
            thr = _min_area_px(opts.min_area, width, height)
            objs = [
                o
                for o in objs
                if o["bbox"]["w"] * width * o["bbox"]["h"] * height >= thr
            ]
        if opts.iou is not None:
            objs = nms(objs, opts.iou)
        if opts.max_det is not None:
            objs = sorted(objs, key=lambda o: o.get("confidence", 0), reverse=True)
            objs = objs[: opts.max_det]
        out["objects"] = objs
    masks = out.get("segmentation_masks")
    if masks and opts.min_area is not None:
        thr = _min_area_px(opts.min_area, width, height)
        out["segmentation_masks"] = [m for m in masks if m.get("area", 0) >= thr]
    return out


# Names an adapter's predict()/predict_with_prompt() may accept natively.
_ADAPTER_KWARGS = {
    "confidence": ("conf", "confidence"),
    "classes": ("classes",),
    "iou": ("iou",),
    "max_det": ("max_det",),
}


def adapter_kwargs(fn, opts: FilterOptions) -> dict[str, Any]:
    """Return the subset of ``opts`` that ``fn`` accepts as keyword arguments.

    Built-in adapters take no options today, so this is usually empty; custom
    adapters that declare e.g. ``predict(self, image, classes=None, iou=None)``
    get the values passed through. Post-processing still runs afterwards.
    """
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {}
    kwargs: dict[str, Any] = {}
    for opt_name, names in _ADAPTER_KWARGS.items():
        value = getattr(opts, opt_name)
        if value is None:
            continue
        for name in names:
            if name in params:
                kwargs[name] = value
                break
    # Never forward into a bare **kwargs: adapters may hand those to
    # libraries that reject unknown names.
    return kwargs
