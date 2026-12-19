"""YOLO classification adapter — ImageNet-1k top-k labels (Ultralytics YOLO26n-cls)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters.base import ModelAdapter

HF_REPO = "Ultralytics/YOLO26"
WEIGHTS = "yolo26n-cls.pt"
DEFAULT_TOP_K = 5


class Adapter(ModelAdapter):
    def __init__(self, top_k: int = DEFAULT_TOP_K) -> None:
        self._model = None
        self.top_k = top_k

    def pull(self, model_dir: Path) -> None:
        from openeye_ai.utils.download import download_from_hf

        download_from_hf(HF_REPO, model_dir, filename=WEIGHTS)

    def _do_load(self, model_dir: Path) -> None:
        from ultralytics import YOLO

        model_path = model_dir / WEIGHTS
        if not model_path.exists():
            raise FileNotFoundError(
                f"Weights not found at {model_path}. Re-run: openeye pull yolo26-cls"
            )
        self._model = YOLO(str(model_path))

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        start = time.perf_counter()
        results = self._model(image, verbose=False)
        elapsed = (time.perf_counter() - start) * 1000

        classifications: list[dict[str, Any]] = []
        for r in results[:1]:
            probs = r.probs.data.tolist()
            ranked = sorted(range(len(probs)), key=lambda k: probs[k], reverse=True)
            for cls_id in ranked[: self.top_k]:
                classifications.append(
                    {
                        "label": r.names[cls_id],
                        "confidence": round(float(probs[cls_id]), 4),
                        "class_id": cls_id,
                    }
                )

        return {
            "objects": [],
            "classifications": classifications,
            "inference_ms": round(elapsed, 2),
        }
