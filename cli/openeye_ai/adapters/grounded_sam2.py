"""Grounded SAM 2 — open-vocabulary segmentation.

Grounding DINO (tiny) turns a text prompt into boxes; SAM 2.1 (hiera-tiny, the
transformers port) turns each box into a pixel mask. Both run through
transformers, so this needs no `sam2` package or CUDA build.

Layout under the model dir:
    grounding-dino/   IDEA-Research/grounding-dino-tiny (safetensors only)
    sam2/             facebook/sam2.1-hiera-tiny (transformers format)
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters._common import (
    hf_snapshot,
    image_to_b64png,
    norm_bbox,
    parse_labels,
)
from openeye_ai.adapters.base import ModelAdapter, ModelNotLoadedError

DINO_REPO = "IDEA-Research/grounding-dino-tiny"
SAM2_REPO = "facebook/sam2.1-hiera-tiny"
DINO_SUBDIR = "grounding-dino"
SAM2_SUBDIR = "sam2"
DEFAULT_PROMPT = "object"


class Adapter(ModelAdapter):
    def __init__(
        self, box_threshold: float = 0.3, text_threshold: float = 0.25
    ) -> None:
        self._dino_processor = None
        self._dino = None
        self._sam_processor = None
        self._sam = None
        self.box_threshold = box_threshold
        self.text_threshold = text_threshold

    def pull(self, model_dir: Path) -> None:
        hf_snapshot(
            DINO_REPO,
            model_dir / DINO_SUBDIR,
            allow_patterns=["*.json", "*.txt", "model.safetensors"],
        )
        hf_snapshot(
            SAM2_REPO,
            model_dir / SAM2_SUBDIR,
            allow_patterns=["*.json", "model.safetensors"],
        )

    def _do_load(self, model_dir: Path) -> None:
        from transformers import (
            AutoModelForZeroShotObjectDetection,
            AutoProcessor,
            Sam2Model,
            Sam2Processor,
        )

        dino_dir, sam_dir = model_dir / DINO_SUBDIR, model_dir / SAM2_SUBDIR
        for d in (dino_dir, sam_dir):
            if not d.is_dir():
                raise FileNotFoundError(
                    f"Weights not found at {d}. Re-run: openeye pull grounded-sam2"
                )
        self._dino_processor = AutoProcessor.from_pretrained(str(dino_dir))
        self._dino = AutoModelForZeroShotObjectDetection.from_pretrained(str(dino_dir))
        self._sam_processor = Sam2Processor.from_pretrained(str(sam_dir))
        self._sam = Sam2Model.from_pretrained(str(sam_dir))

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        return self._segment(image, DEFAULT_PROMPT)

    def predict_with_prompt(self, image: Image.Image, prompt: str) -> dict[str, Any]:
        if not self._loaded:
            raise ModelNotLoadedError("Model not loaded. Call load() first.")
        return self._segment(image, prompt or DEFAULT_PROMPT)

    def _detect(self, image: Image.Image, prompt: str):
        import torch

        labels = parse_labels(prompt) or [DEFAULT_PROMPT]
        text = ". ".join(labels) + "."
        inputs = self._dino_processor(images=image, text=text, return_tensors="pt")
        with torch.no_grad():
            outputs = self._dino(**inputs)
        return self._dino_processor.post_process_grounded_object_detection(
            outputs,
            inputs["input_ids"],
            threshold=self.box_threshold,
            text_threshold=self.text_threshold,
            target_sizes=[image.size[::-1]],
        )[0]

    def _segment(self, image: Image.Image, prompt: str) -> dict[str, Any]:
        import numpy as np
        import torch

        image = image.convert("RGB")
        w_img, h_img = image.size
        start = time.perf_counter()

        det = self._detect(image, prompt)
        boxes = [list(map(float, b)) for b in det["boxes"].tolist()]
        scores = [float(s) for s in det["scores"].tolist()]
        labels = list(det.get("text_labels") or det.get("labels") or [])

        masks_out: list[dict[str, Any]] = []
        objects: list[dict[str, Any]] = []
        if boxes:
            sam_inputs = self._sam_processor(
                images=image, input_boxes=[boxes], return_tensors="pt"
            )
            with torch.no_grad():
                sam_out = self._sam(**sam_inputs, multimask_output=False)
            masks = self._sam_processor.post_process_masks(
                sam_out.pred_masks.cpu(), sam_inputs["original_sizes"]
            )[0]  # (num_boxes, 1, H, W)
            ious = sam_out.iou_scores[0].reshape(len(boxes), -1)[:, 0].tolist()

            for i, (x1, y1, x2, y2) in enumerate(boxes):
                label = str(labels[i]) if i < len(labels) else DEFAULT_PROMPT
                bbox = norm_bbox(x1, y1, x2, y2, w_img, h_img)
                objects.append(
                    {"label": label, "confidence": round(scores[i], 4), "bbox": bbox}
                )
                mask = np.asarray(masks[i]).reshape(-1, h_img, w_img)[0] > 0
                masks_out.append(
                    {
                        "mask": image_to_b64png(
                            Image.fromarray(mask.astype(np.uint8) * 255)
                        ),
                        "area": int(mask.sum()),
                        "bbox": bbox,
                        "stability_score": round(float(ious[i]), 4),
                        "label": label,
                    }
                )

        elapsed = (time.perf_counter() - start) * 1000
        return {
            "objects": objects,
            "segmentation_masks": masks_out,
            "inference_ms": round(elapsed, 2),
        }
