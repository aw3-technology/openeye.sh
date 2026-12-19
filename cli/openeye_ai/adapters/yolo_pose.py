"""YOLO pose adapter — person boxes + 17 COCO keypoints (Ultralytics YOLO26n-pose)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters._common import norm_bbox
from openeye_ai.adapters.base import ModelAdapter

HF_REPO = "Ultralytics/YOLO26"
WEIGHTS = "yolo26n-pose.pt"

COCO_KEYPOINTS = [
    "nose",
    "left_eye",
    "right_eye",
    "left_ear",
    "right_ear",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_wrist",
    "right_wrist",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
]


class Adapter(ModelAdapter):
    weights = WEIGHTS
    hf_repo = HF_REPO
    model_key = "yolo26-pose"

    def __init__(self) -> None:
        self._model = None

    def pull(self, model_dir: Path) -> None:
        from openeye_ai.utils.download import download_from_hf

        download_from_hf(self.hf_repo, model_dir, filename=self.weights)

    def _do_load(self, model_dir: Path) -> None:
        from ultralytics import YOLO

        model_path = model_dir / self.weights
        if not model_path.exists():
            raise FileNotFoundError(
                f"Weights not found at {model_path}. Re-run: openeye pull {self.model_key}"
            )
        self._model = YOLO(str(model_path))

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        start = time.perf_counter()
        results = self._model(image, verbose=False)
        elapsed = (time.perf_counter() - start) * 1000

        w_img, h_img = image.size
        objects: list[dict[str, Any]] = []
        poses: list[dict[str, Any]] = []
        for r in results:
            boxes = r.boxes
            kpts = getattr(r, "keypoints", None)
            xy = kpts.xy.tolist() if kpts is not None else []
            kconf = (
                kpts.conf.tolist()
                if kpts is not None and getattr(kpts, "conf", None) is not None
                else None
            )
            for i in range(len(boxes)):
                x1, y1, x2, y2 = boxes.xyxy[i].tolist()
                conf = round(float(boxes.conf[i]), 4)
                label = r.names[int(boxes.cls[i])]
                bbox = norm_bbox(x1, y1, x2, y2, w_img, h_img)
                keypoints = []
                for j, (kx, ky) in enumerate(xy[i] if i < len(xy) else []):
                    kc = float(kconf[i][j]) if kconf is not None else 1.0
                    keypoints.append(
                        {
                            "name": COCO_KEYPOINTS[j]
                            if j < len(COCO_KEYPOINTS)
                            else str(j),
                            "x": round(kx / w_img, 4),
                            "y": round(ky / h_img, 4),
                            "confidence": round(kc, 4),
                        }
                    )
                objects.append({"label": label, "confidence": conf, "bbox": bbox})
                poses.append(
                    {
                        "label": label,
                        "confidence": conf,
                        "bbox": bbox,
                        "keypoints": keypoints,
                    }
                )

        return {
            "objects": objects,
            "poses": poses,
            "inference_ms": round(elapsed, 2),
        }
