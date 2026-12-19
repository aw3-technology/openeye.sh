"""Generic Ultralytics adapter — any YOLO checkpoint or export the user brings.

Used by ``openeye pull ./best.pt --as NAME`` and by the CoreML variant that
``openeye run MODEL --backend coreml`` exports. Loads the one weights file in
the model directory (.pt, .mlpackage, .onnx, .engine) and handles detect,
segment, classify, pose and obb results.
"""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters.base import ModelAdapter

# Order matters: a CoreML variant dir holds only the .mlpackage.
_WEIGHT_PATTERNS = ("*.pt", "*.mlpackage", "*.onnx", "*.engine", "*.torchscript")


def find_weights(model_dir: Path) -> Path:
    for pattern in _WEIGHT_PATTERNS:
        found = sorted(model_dir.glob(pattern))
        if found:
            return found[0]
    raise FileNotFoundError(
        f"No Ultralytics weights (.pt/.mlpackage/.onnx/.engine) in {model_dir}"
    )


def _bbox(x1: float, y1: float, x2: float, y2: float, w: int, h: int) -> dict:
    return {
        "x": round(x1 / w, 4),
        "y": round(y1 / h, 4),
        "w": round((x2 - x1) / w, 4),
        "h": round((y2 - y1) / h, 4),
    }


def results_to_dict(results, image: Image.Image) -> dict[str, Any]:
    """Convert ultralytics Results into OpenEye's result dict."""
    import numpy as np

    w_img, h_img = image.size
    objects: list[dict] = []
    masks_out: list[dict] = []
    keypoints_out: list[list[list[float]]] = []

    for r in results:
        names = r.names or {}
        boxes = getattr(r, "boxes", None)
        obb = getattr(r, "obb", None)
        probs = getattr(r, "probs", None)

        if boxes is not None and len(boxes):
            for i in range(len(boxes)):
                x1, y1, x2, y2 = boxes.xyxy[i].tolist()
                cls_id = int(boxes.cls[i])
                objects.append(
                    {
                        "label": str(names.get(cls_id, cls_id)),
                        "confidence": round(float(boxes.conf[i]), 4),
                        "bbox": _bbox(x1, y1, x2, y2, w_img, h_img),
                    }
                )
        elif obb is not None and len(obb):
            for i in range(len(obb)):
                x1, y1, x2, y2 = obb.xyxy[i].tolist()
                cls_id = int(obb.cls[i])
                objects.append(
                    {
                        "label": str(names.get(cls_id, cls_id)),
                        "confidence": round(float(obb.conf[i]), 4),
                        "bbox": _bbox(x1, y1, x2, y2, w_img, h_img),
                    }
                )
        elif probs is not None:
            # Classification: top-5 labels, each spanning the whole image.
            for cls_id, conf in zip(probs.top5, probs.top5conf.tolist()):
                objects.append(
                    {
                        "label": str(names.get(int(cls_id), cls_id)),
                        "confidence": round(float(conf), 4),
                        "bbox": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
                    }
                )

        masks = getattr(r, "masks", None)
        if masks is not None and boxes is not None:
            for i, m in enumerate(masks.data):
                arr = (m.cpu().numpy() > 0.5).astype(np.uint8) * 255
                mask_img = Image.fromarray(arr, mode="L").resize((w_img, h_img))
                buf = io.BytesIO()
                mask_img.save(buf, format="PNG")
                masks_out.append(
                    {
                        "mask": base64.b64encode(buf.getvalue()).decode(),
                        "area": int((np.array(mask_img) > 127).sum()),
                        "bbox": objects[i]["bbox"]
                        if i < len(objects)
                        else _bbox(0, 0, w_img, h_img, w_img, h_img),
                        "stability_score": objects[i]["confidence"]
                        if i < len(objects)
                        else 0.0,
                    }
                )

        kpts = getattr(r, "keypoints", None)
        if kpts is not None and getattr(kpts, "xyn", None) is not None:
            keypoints_out.extend(kpts.xyn.tolist())

    out: dict[str, Any] = {"objects": objects, "depth_map": None}
    if masks_out:
        out["segmentation_masks"] = masks_out
    if keypoints_out:
        out["keypoints"] = keypoints_out
    return out


# OpenEye task -> ultralytics task (exported formats can't always tell).
_TASKS = {
    "detection": "detect",
    "segmentation": "segment",
    "classification": "classify",
    "pose": "pose",
}


class Adapter(ModelAdapter):
    def __init__(self, task: str | None = None) -> None:
        self._model = None
        self._device: str | None = None
        self._task = _TASKS.get(task or "", None)

    def pull(self, model_dir: Path) -> None:
        raise RuntimeError(
            "Imported Ultralytics models are fetched from their recorded source by "
            "`openeye pull`; import one with `openeye pull ./best.pt --as NAME`."
        )

    def _do_load(self, model_dir: Path) -> None:
        import logging

        from ultralytics import YOLO

        # Ultralytics logs "Loading ... for CoreML inference" to stdout, which
        # would corrupt `openeye run`'s JSON output.
        logging.getLogger("ultralytics").setLevel(logging.WARNING)
        weights = find_weights(model_dir)
        self._model = YOLO(str(weights), task=self._task)
        if weights.suffix == ".pt":
            from openeye_ai.utils.device import ultralytics_device

            self._device = ultralytics_device()
        else:
            self._device = None  # exported formats pick their own runtime

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"verbose": False}
        if self._device is not None:
            kwargs["device"] = self._device
        start = time.perf_counter()
        results = self._model(image, **kwargs)
        elapsed = (time.perf_counter() - start) * 1000
        out = results_to_dict(results, image)
        out["inference_ms"] = round(elapsed, 2)
        return out
