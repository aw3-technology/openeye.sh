"""OCR adapter — RapidOCR (PaddleOCR models exported to ONNX, run on onnxruntime).

Why RapidOCR: it is CPU-friendly, needs no torch, and its wheel bundles the
default detection / orientation / recognition ONNX models (~32 MB in total), so
it works offline once installed. Florence-2 would add ~0.5 GB of weights, torch
and trust_remote_code for a model whose OCR is no better on plain text.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters._common import norm_bbox
from openeye_ai.adapters.base import ModelAdapter

MANIFEST = "rapidocr.json"


def _engine():
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.log_level": "error"})


class Adapter(ModelAdapter):
    def __init__(self) -> None:
        self._engine = None

    def pull(self, model_dir: Path) -> None:
        """The ONNX models ship inside the rapidocr wheel; check it loads and record it."""
        import importlib.metadata

        _engine()  # raises ImportError if the ocr extra isn't installed
        model_dir.mkdir(parents=True, exist_ok=True)
        (model_dir / MANIFEST).write_text(
            json.dumps(
                {
                    "engine": "rapidocr",
                    "version": importlib.metadata.version("rapidocr"),
                    "models": "bundled with the rapidocr package",
                }
            ),
            encoding="utf-8",
        )

    def _do_load(self, model_dir: Path) -> None:
        self._engine = _engine()

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        import numpy as np

        start = time.perf_counter()
        out = self._engine(np.array(image.convert("RGB"))[:, :, ::-1])  # RGB -> BGR
        elapsed = (time.perf_counter() - start) * 1000

        w_img, h_img = image.size
        boxes = getattr(out, "boxes", None)
        txts = getattr(out, "txts", None) or ()
        scores = getattr(out, "scores", None) or ()
        if boxes is None:
            boxes = []

        blocks: list[dict[str, Any]] = []
        for poly, text, score in zip(list(boxes), txts, scores):
            pts = [[float(p[0]), float(p[1])] for p in poly]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            blocks.append(
                {
                    "text": str(text),
                    "confidence": round(float(score), 4),
                    "bbox": norm_bbox(min(xs), min(ys), max(xs), max(ys), w_img, h_img),
                    "polygon": [
                        [round(x / w_img, 4), round(y / h_img, 4)] for x, y in pts
                    ],
                }
            )

        # Reading order: top-to-bottom, then left-to-right.
        blocks.sort(key=lambda b: (round(b["bbox"]["y"], 2), b["bbox"]["x"]))
        return {
            # One object per text line so --confidence and --visualize work as usual.
            "objects": [
                {"label": b["text"], "confidence": b["confidence"], "bbox": b["bbox"]}
                for b in blocks
            ],
            "text": "\n".join(b["text"] for b in blocks),
            "text_blocks": blocks,
            "inference_ms": round(elapsed, 2),
        }
