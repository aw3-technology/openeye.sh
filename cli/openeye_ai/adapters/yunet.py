"""Face detection adapter — YuNet (OpenCV FaceDetectorYN), with optional blurring.

`openeye run yunet photo.jpg --prompt blur` adds `blurred_image` (base64 PNG with
every detected face blurred); `--visualize` then saves it as <name>_blurred.png.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters._common import image_to_b64png, norm_bbox
from openeye_ai.adapters.base import ModelAdapter

HF_REPO = "opencv/face_detection_yunet"
WEIGHTS = "face_detection_yunet_2023mar.onnx"
LANDMARKS = ["right_eye", "left_eye", "nose_tip", "right_mouth", "left_mouth"]


def blur_regions(
    image: Image.Image, faces: list[dict[str, Any]], *, pad: float = 0.15
) -> Image.Image:
    """Return a copy of image with each face bbox (normalized) heavily blurred."""
    from PIL import ImageFilter

    out = image.convert("RGB").copy()
    w_img, h_img = out.size
    for f in faces:
        b = f["bbox"]
        px, py = b["w"] * w_img * pad, b["h"] * h_img * pad
        x1 = max(0, int(b["x"] * w_img - px))
        y1 = max(0, int(b["y"] * h_img - py))
        x2 = min(w_img, int((b["x"] + b["w"]) * w_img + px))
        y2 = min(h_img, int((b["y"] + b["h"]) * h_img + py))
        if x2 <= x1 or y2 <= y1:
            continue
        region = out.crop((x1, y1, x2, y2))
        radius = max(4, max(x2 - x1, y2 - y1) // 4)
        out.paste(region.filter(ImageFilter.GaussianBlur(radius)), (x1, y1))
    return out


class Adapter(ModelAdapter):
    def __init__(
        self,
        score_threshold: float = 0.6,
        nms_threshold: float = 0.3,
        blur: bool = False,
    ) -> None:
        self._detector = None
        self.score_threshold = score_threshold
        self.nms_threshold = nms_threshold
        self.blur = blur

    def pull(self, model_dir: Path) -> None:
        from openeye_ai.utils.download import download_from_hf

        download_from_hf(HF_REPO, model_dir, filename=WEIGHTS)

    def _do_load(self, model_dir: Path) -> None:
        import cv2

        model_path = model_dir / WEIGHTS
        if not model_path.exists():
            raise FileNotFoundError(
                f"Weights not found at {model_path}. Re-run: openeye pull yunet"
            )
        self._detector = cv2.FaceDetectorYN.create(
            str(model_path), "", (320, 320), self.score_threshold, self.nms_threshold
        )

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        return self._detect(image, blur=self.blur)

    def predict_with_prompt(self, image: Image.Image, prompt: str) -> dict[str, Any]:
        """`blur` (or `anonymize`) in the prompt turns on blurred_image output."""
        if not self._loaded:
            from openeye_ai.adapters.base import ModelNotLoadedError

            raise ModelNotLoadedError("Model not loaded. Call load() first.")
        wants_blur = any(w in prompt.lower() for w in ("blur", "anonym", "redact"))
        return self._detect(image, blur=self.blur or wants_blur)

    def _detect(self, image: Image.Image, *, blur: bool) -> dict[str, Any]:
        import numpy as np

        w_img, h_img = image.size
        bgr = np.ascontiguousarray(np.array(image.convert("RGB"))[:, :, ::-1])

        start = time.perf_counter()
        self._detector.setInputSize((w_img, h_img))
        _, raw = self._detector.detect(bgr)
        elapsed = (time.perf_counter() - start) * 1000

        faces: list[dict[str, Any]] = []
        for row in [] if raw is None else raw:
            row = [float(v) for v in row]
            x, y, w, h = row[0:4]
            landmarks = [
                {
                    "name": LANDMARKS[k],
                    "x": round(row[4 + 2 * k] / w_img, 4),
                    "y": round(row[5 + 2 * k] / h_img, 4),
                    "confidence": round(row[14], 4),
                }
                for k in range(5)
            ]
            faces.append(
                {
                    "confidence": round(row[14], 4),
                    "bbox": norm_bbox(x, y, x + w, y + h, w_img, h_img),
                    "landmarks": landmarks,
                }
            )

        result: dict[str, Any] = {
            "objects": [
                {"label": "face", "confidence": f["confidence"], "bbox": f["bbox"]}
                for f in faces
            ],
            "faces": faces,
            "inference_ms": round(elapsed, 2),
        }
        if blur:
            result["blurred_image"] = image_to_b64png(blur_regions(image, faces))
        return result
