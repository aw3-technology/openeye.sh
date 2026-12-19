"""YOLO26 adapter — Ultralytics YOLO26 nano object detection."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters.base import ModelAdapter

HF_REPO = "Ultralytics/YOLO26"
WEIGHTS = "yolo26n.pt"
# Before Ultralytics published YOLO26, this entry shipped YOLO11n weights.
# Keep loading them so existing pulls still work until `openeye pull yolo26 --force`.
LEGACY_WEIGHTS = "yolo11n.pt"


class Adapter(ModelAdapter):
    def __init__(self) -> None:
        self._model = None

    def pull(self, model_dir: Path) -> None:
        from openeye_ai.utils.download import download_from_hf

        download_from_hf(HF_REPO, model_dir, filename=WEIGHTS)

    def _do_load(self, model_dir: Path) -> None:
        from ultralytics import YOLO

        model_path = model_dir / WEIGHTS
        if not model_path.exists() and (model_dir / LEGACY_WEIGHTS).exists():
            model_path = model_dir / LEGACY_WEIGHTS
        if not model_path.exists():
            raise FileNotFoundError(
                f"Weights not found at {model_dir / WEIGHTS}. Re-run: openeye pull yolo26"
            )
        self._model = YOLO(str(model_path))
        from openeye_ai.utils.device import ultralytics_device

        self._device = ultralytics_device()

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        start = time.perf_counter()
        results = self._model(
            image, verbose=False, device=getattr(self, "_device", None)
        )
        elapsed = (time.perf_counter() - start) * 1000

        w_img, h_img = image.size
        objects = []
        for r in results:
            boxes = r.boxes
            for i in range(len(boxes)):
                x1, y1, x2, y2 = boxes.xyxy[i].tolist()
                conf = float(boxes.conf[i])
                cls_id = int(boxes.cls[i])
                label = r.names[cls_id]
                objects.append(
                    {
                        "label": label,
                        "confidence": round(conf, 4),
                        "bbox": {
                            "x": round(x1 / w_img, 4),
                            "y": round(y1 / h_img, 4),
                            "w": round((x2 - x1) / w_img, 4),
                            "h": round((y2 - y1) / h_img, 4),
                        },
                    }
                )

        return {
            "objects": objects,
            "depth_map": None,
            "inference_ms": round(elapsed, 2),
        }
