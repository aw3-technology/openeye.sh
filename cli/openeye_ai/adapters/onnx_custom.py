"""ONNX adapters for user-supplied models (``openeye pull ./model.onnx --as NAME``).

- ``DetectionAdapter`` decodes YOLO-style heads: ``(1, 4+nc, N)`` / ``(1, N, 4+nc)``
  with NMS, or NMS-free ``(1, N, 6)`` rows of ``x1, y1, x2, y2, score, class``.
- ``ClassificationAdapter`` returns the top-5 classes of a ``(1, nc)`` output.

Class names and input size come from the model's metadata when it was
exported by Ultralytics (``names`` / ``imgsz``), else ``class_N`` and the
input tensor's shape.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters.onnx_runtime import ONNXAdapter


def read_onnx_metadata(session) -> dict[str, Any]:
    """Return {'names': {id: label}, 'imgsz': (h, w), 'task': str|None}."""
    meta: dict[str, Any] = {"names": {}, "imgsz": None, "task": None}
    try:
        custom = session.get_modelmeta().custom_metadata_map or {}
    except Exception:
        custom = {}
    if "names" in custom:
        try:
            names = ast.literal_eval(custom["names"])
            if isinstance(names, dict):
                meta["names"] = {int(k): str(v) for k, v in names.items()}
            elif isinstance(names, (list, tuple)):
                meta["names"] = {i: str(v) for i, v in enumerate(names)}
        except (ValueError, SyntaxError):
            pass
    if "imgsz" in custom:
        try:
            sz = ast.literal_eval(custom["imgsz"])
            if isinstance(sz, int):
                meta["imgsz"] = (sz, sz)
            elif isinstance(sz, (list, tuple)) and len(sz) == 2:
                meta["imgsz"] = (int(sz[0]), int(sz[1]))
        except (ValueError, SyntaxError):
            pass
    if custom.get("task"):
        meta["task"] = str(custom["task"])
    if meta["imgsz"] is None:
        shape = session.get_inputs()[0].shape
        if len(shape) == 4 and all(isinstance(d, int) for d in shape[2:]):
            meta["imgsz"] = (int(shape[2]), int(shape[3]))
    return meta


def _nms(boxes, scores, iou_threshold: float) -> list[int]:
    import numpy as np

    order = scores.argsort()[::-1]
    keep: list[int] = []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = (x2 - x1).clip(0) * (y2 - y1).clip(0)
    while order.size:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = (xx2 - xx1).clip(0) * (yy2 - yy1).clip(0)
        iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-9)
        order = order[1:][iou <= iou_threshold]
    return keep


class _CustomONNX(ONNXAdapter):
    def __init__(self) -> None:
        super().__init__()
        self._names: dict[int, str] = {}
        self._imgsz: tuple[int, int] = (640, 640)

    def pull(self, model_dir: Path) -> None:
        raise RuntimeError(
            "Imported ONNX models are fetched from their recorded source by "
            "`openeye pull`; import one with `openeye pull ./model.onnx --as NAME`."
        )

    def _do_load(self, model_dir: Path) -> None:
        super()._do_load(model_dir)
        meta = read_onnx_metadata(self._session)
        self._names = meta["names"]
        if meta["imgsz"]:
            self._imgsz = meta["imgsz"]

    def _label(self, cls_id: int) -> str:
        return self._names.get(cls_id, f"class_{cls_id}")

    def preprocess(self, image: Image.Image):
        import numpy as np

        h, w = self._imgsz
        arr = np.asarray(image.convert("RGB").resize((w, h)), dtype=np.float32) / 255.0
        arr = arr.transpose(2, 0, 1)[None]
        # fp16 models exported without keep_io_types take half inputs.
        if "float16" in (self._session.get_inputs()[0].type or ""):
            arr = arr.astype(np.float16)
        return arr


class DetectionAdapter(_CustomONNX):
    conf_threshold = 0.25
    iou_threshold = 0.45
    max_detections = 300

    def postprocess(self, outputs: list, image: Image.Image) -> dict[str, Any]:
        import numpy as np

        pred = np.asarray(outputs[0], dtype=np.float32)
        if pred.ndim == 3:
            pred = pred[0]
        in_h, in_w = self._imgsz
        objects: list[dict] = []

        if pred.ndim == 2 and pred.shape[1] == 6 and pred.shape[0] != 6:
            # NMS-free head: x1, y1, x2, y2, score, class (input pixel coords)
            for x1, y1, x2, y2, score, cls in pred:
                if score < self.conf_threshold:
                    continue
                objects.append(self._obj(int(cls), score, x1, y1, x2, y2, in_w, in_h))
        else:
            # Anchor head: (4+nc, N) or (N, 4+nc), boxes as cx, cy, w, h.
            if pred.shape[0] < pred.shape[1]:
                pred = pred.T
            boxes_cxcywh, scores_all = pred[:, :4], pred[:, 4:]
            if scores_all.shape[1] == 0:
                return {"objects": [], "depth_map": None}
            cls_ids = scores_all.argmax(axis=1)
            scores = scores_all[np.arange(len(cls_ids)), cls_ids]
            mask = scores >= self.conf_threshold
            boxes_cxcywh, scores, cls_ids = (
                boxes_cxcywh[mask],
                scores[mask],
                cls_ids[mask],
            )
            if len(scores):
                cx, cy, bw, bh = boxes_cxcywh.T
                xyxy = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], 1)
                keep: list[int] = []
                for c in np.unique(cls_ids):  # class-aware NMS
                    idx = np.where(cls_ids == c)[0]
                    keep.extend(idx[_nms(xyxy[idx], scores[idx], self.iou_threshold)])
                for i in keep:
                    objects.append(
                        self._obj(int(cls_ids[i]), scores[i], *xyxy[i], in_w, in_h)
                    )

        objects.sort(key=lambda o: o["confidence"], reverse=True)
        return {"objects": objects[: self.max_detections], "depth_map": None}

    def _obj(self, cls_id, score, x1, y1, x2, y2, in_w, in_h) -> dict:
        x1, x2 = max(0.0, float(x1) / in_w), min(1.0, float(x2) / in_w)
        y1, y2 = max(0.0, float(y1) / in_h), min(1.0, float(y2) / in_h)
        return {
            "label": self._label(cls_id),
            "confidence": round(float(score), 4),
            "bbox": {
                "x": round(x1, 4),
                "y": round(y1, 4),
                "w": round(max(0.0, x2 - x1), 4),
                "h": round(max(0.0, y2 - y1), 4),
            },
        }


class ClassificationAdapter(_CustomONNX):
    top_k = 5

    def preprocess(self, image: Image.Image):
        if self._imgsz == (640, 640):
            self._imgsz = (224, 224)  # sensible default for classifiers
        return super().preprocess(image)

    def postprocess(self, outputs: list, image: Image.Image) -> dict[str, Any]:
        import numpy as np

        logits = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        if logits.min() < 0 or abs(float(logits.sum()) - 1.0) > 1e-3:
            e = np.exp(logits - logits.max())
            probs = e / e.sum()
        else:
            probs = logits
        top = probs.argsort()[::-1][: self.top_k]
        return {
            "objects": [
                {
                    "label": self._label(int(i)),
                    "confidence": round(float(probs[i]), 4),
                    "bbox": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
                }
                for i in top
            ],
            "depth_map": None,
        }


Adapter = DetectionAdapter
