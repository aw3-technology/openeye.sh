"""Validation of the /v1 inference options, shared by the public /v1 router and
the internal GPU-host router (``/internal/infer``).

Every check answers 400 with a message the caller can act on, and runs before
any credit is charged. Option names and limits match the hosted API
(api/v1.ts): normalized 0-1 coordinates, at most 32 prompt classes, 16 boxes,
16 points and 32 texts of 1000 characters.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Optional

from fastapi import HTTPException

MAX_PROMPT_LENGTH = 2000
MAX_CLASSES = 32
MAX_BOXES = 16
MAX_POINTS = 16
MAX_TEXTS = 32
MAX_TEXT_LENGTH = 1000

DEFAULT_CONFIDENCE = 0.25
DEFAULT_GROUNDED_CONFIDENCE = 0.1

# Detection model ids from the hosted catalog (api/_lib/catalog.ts): RF-DETR,
# Apache 2.0. Ultralytics YOLO (AGPL-3.0 or a paid license) isn't offered by the
# API; run it locally with the openeye CLI instead.
DETECTION_MODELS = ("rfdetr-nano", "rfdetr-small", "rfdetr-medium", "rfdetr-base")
DEFAULT_DETECTION_MODEL = "rfdetr-nano"
SEGMENTATION_MODELS = ("sam2",)
OCR_MODELS = ("rapidocr",)


def _bad(message: str) -> HTTPException:
    return HTTPException(status_code=400, detail=message)


def _json_value(raw: Any, name: str) -> Any:
    """Multipart and query options arrive as strings; JSON-valued ones are decoded."""
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            raise _bad(f"{name} must be JSON")
    return raw


def _number(raw: Any, name: str) -> float:
    if isinstance(raw, bool):
        raise _bad(f"{name} must be a number")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise _bad(f"{name} must be a number")
    if not math.isfinite(value):
        raise _bad(f"{name} must be a number")
    return value


def parse_confidence(raw: Any, default: float = DEFAULT_CONFIDENCE) -> float:
    if raw is None or raw == "":
        return default
    value = _number(raw, "confidence")
    if not 0.0 <= value <= 1.0:
        raise _bad("confidence must be between 0 and 1")
    return value


def parse_detection_model(raw: Any) -> str:
    """The requested detection model id; 400 if unknown."""
    if raw is None or raw == "":
        return DEFAULT_DETECTION_MODEL
    if not isinstance(raw, str):
        raise _bad("model must be a string")
    model = raw.strip().lower()
    if model not in DETECTION_MODELS:
        valid = ", ".join(DETECTION_MODELS)
        raise _bad(f"Unknown detection model {raw!r}. Valid models: {valid}")
    return model


def parse_choice(raw: Any, choices: tuple[str, ...], kind: str) -> str:
    if raw is None or raw == "":
        return choices[0]
    if not isinstance(raw, str) or raw.strip().lower() not in choices:
        raise _bad(f"Unknown {kind} model {raw!r}. Valid models: {', '.join(choices)}")
    return raw.strip().lower()


def parse_prompt_classes(raw: Any) -> Optional[list[str]]:
    """Open-vocabulary classes from ``prompt`` ("red car, dog" or "red car. dog")."""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        raise _bad("prompt must be a string")
    if len(raw) > MAX_PROMPT_LENGTH:
        raise _bad(f"prompt too long (max {MAX_PROMPT_LENGTH} characters)")
    return parse_classes([p for p in re.split(r"[,.]", raw)])


def parse_classes(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = re.split(r"[,.]", raw)
    if not isinstance(raw, list) or not all(isinstance(c, str) for c in raw):
        raise _bad("classes must be a list of strings")
    classes: list[str] = []
    for c in raw:
        c = c.strip()
        if c and c not in classes:
            classes.append(c)
    if not classes:
        raise _bad("prompt must name at least one class, e.g. 'red car, dog'")
    if len(classes) > MAX_CLASSES:
        raise _bad(f"Too many classes in prompt (max {MAX_CLASSES})")
    return classes


def _unit(value: Any, name: str) -> float:
    v = _number(value, name)
    if not 0.0 <= v <= 1.0:
        raise _bad(f"{name} must be between 0 and 1 (normalized coordinates)")
    return v


def parse_boxes(raw: Any) -> Optional[list[dict[str, float]]]:
    """``[{x, y, w, h}, ...]`` normalized 0-1, as /v1/detect returns them."""
    if raw is None or raw == "":
        return None
    raw = _json_value(raw, "boxes")
    if not isinstance(raw, list):
        raise _bad("boxes must be a list of {x, y, w, h}")
    if len(raw) > MAX_BOXES:
        raise _bad(f"Too many boxes (max {MAX_BOXES})")
    boxes = []
    for i, b in enumerate(raw):
        if not isinstance(b, dict) or not all(k in b for k in ("x", "y", "w", "h")):
            raise _bad(f"boxes[{i}] must be an object with x, y, w, h")
        box = {k: _unit(b[k], f"boxes[{i}].{k}") for k in ("x", "y", "w", "h")}
        if box["w"] <= 0 or box["h"] <= 0:
            raise _bad(f"boxes[{i}] must have a positive width and height")
        if box["x"] + box["w"] > 1.0001 or box["y"] + box["h"] > 1.0001:
            raise _bad(f"boxes[{i}] extends past the image")
        boxes.append(box)
    return boxes or None


def parse_points(raw: Any) -> Optional[list[dict[str, float]]]:
    """``[{x, y, label}, ...]``: normalized 0-1, label 1 = foreground, 0 = background."""
    if raw is None or raw == "":
        return None
    raw = _json_value(raw, "points")
    if not isinstance(raw, list):
        raise _bad("points must be a list of {x, y, label}")
    if len(raw) > MAX_POINTS:
        raise _bad(f"Too many points (max {MAX_POINTS})")
    points = []
    for i, p in enumerate(raw):
        if not isinstance(p, dict) or "x" not in p or "y" not in p:
            raise _bad(f"points[{i}] must be an object with x, y and label")
        label = p.get("label", 1)
        if label not in (0, 1) or isinstance(label, bool):
            raise _bad(f"points[{i}].label must be 1 (foreground) or 0 (background)")
        points.append(
            {
                "x": _unit(p["x"], f"points[{i}].x"),
                "y": _unit(p["y"], f"points[{i}].y"),
                "label": int(label),
            }
        )
    return points or None


def parse_texts(texts: Any, text: Any = None) -> list[str]:
    """``texts`` (list, or a JSON string in a form field) plus an optional ``text``."""
    out: list[str] = []
    if texts is not None and texts != "":
        if isinstance(texts, str):
            try:
                texts = json.loads(texts)
            except ValueError:
                pass  # a plain string is one text
        if isinstance(texts, str):
            texts = [texts]
        if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
            raise _bad("texts must be a list of strings")
        out.extend(texts)
    if text is not None and text != "":
        if not isinstance(text, str):
            raise _bad("text must be a string")
        out.append(text)
    if len(out) > MAX_TEXTS:
        raise _bad(f"Too many texts (max {MAX_TEXTS})")
    for i, t in enumerate(out):
        if not t.strip():
            raise _bad(f"texts[{i}] is empty")
        if len(t) > MAX_TEXT_LENGTH:
            raise _bad(f"texts[{i}] is too long (max {MAX_TEXT_LENGTH} characters)")
    return out
