"""Model chaining for ``openeye run a+b`` (e.g. ``grounding-dino+sam2``).

The first model in a chain must be a detector. Every later model is a *stage*
that consumes the detections so far and enriches the result:

* ``sam2``           - each detection box becomes a SAM2 box prompt; one mask
                       per object (``segmentation_masks[i]`` and
                       ``objects[i].mask_index``).
* ``depth-anything`` - runs depth once and attaches ``depth_median`` (relative
                       0-1, higher = closer for Depth Anything) per detection.

Add a stage by registering it in :data:`CHAIN_STAGES`.
"""

from __future__ import annotations

import base64
import io
import time
from dataclasses import dataclass
from typing import Any, Callable

from PIL import Image

DETECTOR_TASKS = {"detection"}


class ChainError(ValueError):
    """Raised for unsupported or malformed model chains."""


@dataclass(frozen=True)
class ChainStage:
    name: str
    task: str
    description: str
    apply: Callable[[Any, Image.Image, dict[str, Any]], dict[str, Any]]


def parse_chain(model: str) -> list[str]:
    """Split ``"a+b"`` into ``["a", "b"]``; a single model gives ``["a"]``."""
    parts = [p.strip() for p in model.split("+")]
    if any(not p for p in parts):
        raise ChainError(
            f"Malformed model chain '{model}'. Use e.g. grounding-dino+sam2."
        )
    return parts


# ── SAM2: boxes -> masks ─────────────────────────────────────────────


def _mask_to_entry(mask, width: int, height: int, score: float) -> dict[str, Any]:
    import numpy as np

    mask = np.asarray(mask).astype(bool)
    ys, xs = np.nonzero(mask)
    if len(xs):
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    else:
        x0 = y0 = x1 = y1 = 0
    buf = io.BytesIO()
    Image.fromarray((mask * 255).astype(np.uint8), mode="L").save(buf, format="PNG")
    return {
        "mask": base64.b64encode(buf.getvalue()).decode("utf-8"),
        "area": int(mask.sum()),
        "bbox": {
            "x": round(x0 / width, 4),
            "y": round(y0 / height, 4),
            "w": round((x1 - x0) / width, 4),
            "h": round((y1 - y0) / height, 4),
        },
        "stability_score": round(float(score), 4),
    }


def _boxes_px(objects: list[dict], width: int, height: int) -> list[list[float]]:
    boxes = []
    for o in objects:
        b = o["bbox"]
        boxes.append(
            [
                b["x"] * width,
                b["y"] * height,
                (b["x"] + b["w"]) * width,
                (b["y"] + b["h"]) * height,
            ]
        )
    return boxes


def _segment_boxes(
    adapter, image: Image.Image, result: dict[str, Any]
) -> dict[str, Any]:
    """Prompt SAM2 with every detected box.

    Prefers an adapter-level ``predict_with_boxes(image, boxes_xyxy_px)``; else
    drives the ``SAM2ImagePredictor`` inside the built-in adapter's automatic
    mask generator; else falls back to automatic masks matched to boxes by IoU.
    """
    from openeye_ai.inference.postprocess import box_iou

    objects = list(result.get("objects") or [])
    width, height = image.size
    start = time.perf_counter()
    if not objects:
        return {**result, "segmentation_masks": []}

    boxes = _boxes_px(objects, width, height)
    masks: list[dict[str, Any]] | None = None

    if hasattr(adapter, "predict_with_boxes"):
        out = adapter.predict_with_boxes(image, boxes)
        masks = list(out.get("segmentation_masks") or [])
    else:
        predictor = getattr(getattr(adapter, "_predictor", None), "predictor", None)
        if predictor is not None and hasattr(predictor, "set_image"):
            import numpy as np

            predictor.set_image(np.array(image.convert("RGB")))
            masks = []
            for box in boxes:
                m, scores, _ = predictor.predict(
                    box=np.array(box, dtype=np.float32), multimask_output=False
                )
                m = np.asarray(m)
                masks.append(
                    _mask_to_entry(
                        m[0] if m.ndim == 3 else m, width, height, float(np.max(scores))
                    )
                )

    if masks is None:
        # Fallback: automatic masks, pick best IoU match per detection.
        auto = adapter.predict(image).get("segmentation_masks") or []
        masks = []
        for o in objects:
            best = max(auto, key=lambda m: box_iou(m["bbox"], o["bbox"]), default=None)
            if best is not None and box_iou(best["bbox"], o["bbox"]) > 0:
                masks.append(best)
            else:
                masks.append(None)

    masks = list(masks) + [None] * (len(objects) - len(masks))
    new_objects, seg = [], []
    for obj, mask in zip(objects, masks):
        obj = dict(obj)
        if mask is not None:
            obj["mask_index"] = len(seg)
            seg.append(mask)
        new_objects.append(obj)

    elapsed = (time.perf_counter() - start) * 1000
    return {
        **result,
        "objects": new_objects,
        "segmentation_masks": seg,
        "inference_ms": round(float(result.get("inference_ms", 0.0)) + elapsed, 2),
    }


# ── Depth: median depth per detection ────────────────────────────────


def _attach_depth(
    adapter, image: Image.Image, result: dict[str, Any]
) -> dict[str, Any]:
    import numpy as np

    depth_out = adapter.predict(image)
    depth_b64 = depth_out.get("depth_map")
    objects = [dict(o) for o in (result.get("objects") or [])]
    if depth_b64:
        depth = Image.open(io.BytesIO(base64.b64decode(depth_b64))).convert("L")
        if depth.size != image.size:
            depth = depth.resize(image.size, Image.BILINEAR)
        arr = np.asarray(depth, dtype=np.float32) / 255.0
        h, w = arr.shape
        for o in objects:
            b = o["bbox"]
            x0 = max(0, min(w - 1, int(b["x"] * w)))
            y0 = max(0, min(h - 1, int(b["y"] * h)))
            x1 = max(x0 + 1, min(w, int(round((b["x"] + b["w"]) * w))))
            y1 = max(y0 + 1, min(h, int(round((b["y"] + b["h"]) * h))))
            o["depth_median"] = round(float(np.median(arr[y0:y1, x0:x1])), 4)
    return {
        **result,
        "objects": objects,
        "depth_map": depth_b64,
        "inference_ms": round(
            float(result.get("inference_ms", 0.0))
            + float(depth_out.get("inference_ms", 0.0)),
            2,
        ),
    }


CHAIN_STAGES: dict[str, ChainStage] = {
    "sam2": ChainStage(
        "sam2", "segmentation", "detection boxes -> SAM2 masks", _segment_boxes
    ),
    "depth-anything": ChainStage(
        "depth-anything", "depth", "median relative depth per detection", _attach_depth
    ),
}


def supported_chains_help() -> str:
    stages = ", ".join(sorted(CHAIN_STAGES))
    return (
        "Supported chains: <detector>+<stage>[+<stage>...] where the detector is a "
        f"detection model (yolov8, yolo26, rfdetr, grounding-dino) and stages are: {stages}. "
        "Examples: grounding-dino+sam2, yolov8+depth-anything."
    )


def validate_chain(names: list[str], tasks: list[str]) -> list[ChainStage]:
    """Check a chain and return its stages (everything after the detector)."""
    if len(names) < 2:
        return []
    if tasks[0] not in DETECTOR_TASKS:
        raise ChainError(
            f"'{names[0]}' ({tasks[0]}) cannot start a chain; the first model must be "
            f"a detector. {supported_chains_help()}"
        )
    stages = []
    for name in names[1:]:
        stage = CHAIN_STAGES.get(name)
        if stage is None:
            raise ChainError(
                f"Unsupported chain stage '{name}'. {supported_chains_help()}"
            )
        stages.append(stage)
    if len({s.name for s in stages}) != len(stages):
        raise ChainError("Each chain stage may appear only once.")
    return stages


def run_stages(
    stages: list[ChainStage],
    adapters: list[Any],
    image: Image.Image,
    result: dict[str, Any],
) -> dict[str, Any]:
    for stage, adapter in zip(stages, adapters):
        result = stage.apply(adapter, image, result)
    return result
