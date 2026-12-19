"""RF-DETR adapter — real-time detection transformer."""

from __future__ import annotations

import contextlib
import sys
import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters.base import ModelAdapter

# COCO category ids, which is what RF-DETR predicts. The gaps are ids COCO never used.
# Kept here because rfdetr has moved its own copy between releases.
COCO_CLASSES = {
    1: "person",
    2: "bicycle",
    3: "car",
    4: "motorcycle",
    5: "airplane",
    6: "bus",
    7: "train",
    8: "truck",
    9: "boat",
    10: "traffic light",
    11: "fire hydrant",
    13: "stop sign",
    14: "parking meter",
    15: "bench",
    16: "bird",
    17: "cat",
    18: "dog",
    19: "horse",
    20: "sheep",
    21: "cow",
    22: "elephant",
    23: "bear",
    24: "zebra",
    25: "giraffe",
    27: "backpack",
    28: "umbrella",
    31: "handbag",
    32: "tie",
    33: "suitcase",
    34: "frisbee",
    35: "skis",
    36: "snowboard",
    37: "sports ball",
    38: "kite",
    39: "baseball bat",
    40: "baseball glove",
    41: "skateboard",
    42: "surfboard",
    43: "tennis racket",
    44: "bottle",
    46: "wine glass",
    47: "cup",
    48: "fork",
    49: "knife",
    50: "spoon",
    51: "bowl",
    52: "banana",
    53: "apple",
    54: "sandwich",
    55: "orange",
    56: "broccoli",
    57: "carrot",
    58: "hot dog",
    59: "pizza",
    60: "donut",
    61: "cake",
    62: "chair",
    63: "couch",
    64: "potted plant",
    65: "bed",
    67: "dining table",
    70: "toilet",
    72: "tv",
    73: "laptop",
    74: "mouse",
    75: "remote",
    76: "keyboard",
    77: "cell phone",
    78: "microwave",
    79: "oven",
    80: "toaster",
    81: "sink",
    82: "refrigerator",
    84: "book",
    85: "clock",
    86: "vase",
    87: "scissors",
    88: "teddy bear",
    89: "hair drier",
    90: "toothbrush",
}


def _logs_to_stderr() -> contextlib.redirect_stdout:
    """rfdetr logs to stdout, which would corrupt `openeye run` JSON and the MCP stdio stream."""
    return contextlib.redirect_stdout(sys.stderr)


class Adapter(ModelAdapter):
    def __init__(self) -> None:
        self._model = None

    def pull(self, model_dir: Path) -> None:
        """RF-DETR auto-downloads weights on first use."""
        from rfdetr import RFDETRBase

        model_dir.mkdir(parents=True, exist_ok=True)
        # Trigger download
        with _logs_to_stderr():
            RFDETRBase()

    def _do_load(self, model_dir: Path) -> None:
        from rfdetr import RFDETRBase

        with _logs_to_stderr():
            self._model = RFDETRBase()

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        start = time.perf_counter()
        with _logs_to_stderr():
            detections = self._model.predict(image)
        elapsed = (time.perf_counter() - start) * 1000

        w_img, h_img = image.size
        objects = []

        # RF-DETR returns supervision.Detections
        if hasattr(detections, "xyxy"):
            for i in range(len(detections.xyxy)):
                x1, y1, x2, y2 = detections.xyxy[i].tolist()
                conf = float(detections.confidence[i])
                cls_id = int(detections.class_id[i])
                label = COCO_CLASSES.get(cls_id, str(cls_id))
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
