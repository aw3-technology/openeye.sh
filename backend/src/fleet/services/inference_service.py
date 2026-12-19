"""Stateless inference service with lazy-loaded model singletons.

Backs the self-hosted /v1 endpoints (routers/v1_api.py) and the internal
GPU-host endpoint the hosted API forwards heavy tasks to
(routers/internal_infer.py). Result shapes match the hosted API contract.

Models load on first use and are cached per process. Tasks whose packages
aren't installed raise ``ModelUnavailable`` (answered as 503, never charged);
the heavy optional packages live in the ``gpu`` extra:
``uv sync --extra gpu`` (rfdetr for detection, transformers for OWLv2 /
Depth Anything V2 / CLIP / SAM 2, rapidocr-onnxruntime for OCR). SAM 2 runs
through transformers' Sam2Model, not ultralytics (AGPL-3.0).

Every model served here is under a permissive license, because the hosted API
is paid: RF-DETR, OWLv2, Depth Anything V2 Small and SAM 2.1 are Apache 2.0,
CLIP is MIT, RapidOCR / PP-OCR are Apache 2.0. Ultralytics YOLO weights
(AGPL-3.0 or a paid license) are deliberately not used for detection.
"""

from __future__ import annotations

import base64
import importlib.util
import io
import logging
import threading
import time
from typing import Any, Callable, Optional

import numpy as np
from PIL import Image

from ..inference_options import DEFAULT_DETECTION_MODEL, DETECTION_MODELS

logger = logging.getLogger(__name__)

GROUNDED_MODEL = "owlv2"
OWLV2_WEIGHTS = "google/owlv2-base-patch16-ensemble"
DEPTH_MODEL = "depth-anything-v2"
DEPTH_WEIGHTS = "depth-anything/Depth-Anything-V2-Small-hf"
SAM_MODEL = "sam2"
SAM_WEIGHTS = "facebook/sam2.1-hiera-tiny"  # Apache 2.0, transformers format
SAM_GRID = 8  # "segment everything": an 8x8 grid of point prompts
OCR_MODEL = "rapidocr"
EMBED_MODEL = "clip-vit-b-32"
CLIP_WEIGHTS = "openai/clip-vit-base-patch32"
EMBED_DIMENSIONS = 512
MAX_AUTO_MASKS = 64
# Depth maps and masks keep the image's aspect ratio but cap the longest side,
# so responses stay under the hosted API's 4.5 MB limit.
MAX_PNG_SIDE = 1024
DEPTH_ENCODING = (
    "8-bit grayscale, brighter = closer (relative inverse depth, min-max normalized)"
)

# Python packages each task needs; checked before charging.
_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "detect": ("rfdetr",),
    "grounded_detect": ("transformers", "torch"),
    "depth": ("transformers", "torch"),
    "segment": ("transformers", "torch"),
    "ocr": ("rapidocr_onnxruntime",),
    "embed": ("transformers", "torch"),
    "describe": ("openai",),
}


class ModelUnavailable(RuntimeError):
    """The model for a task can't run here (package or weights missing). -> 503"""


def missing_packages(task: str) -> list[str]:
    return [
        p for p in _REQUIREMENTS.get(task, ()) if importlib.util.find_spec(p) is None
    ]


def ensure_available(task: str) -> None:
    """Raise ModelUnavailable when ``task``'s packages aren't installed."""
    missing = missing_packages(task)
    if missing:
        raise ModelUnavailable(
            f"{task} isn't available on this server: install {', '.join(missing)} "
            "(uv sync --extra gpu in backend/)"
        )


# ── Lazy model cache ──────────────────────────────────────────

_models: dict[str, Any] = {}
_models_lock = threading.Lock()


def _cached(key: str, load: Callable[[], Any]) -> Any:
    """Load ``key`` once per process; load errors become ModelUnavailable."""
    model = _models.get(key)
    if model is not None:
        return model
    with _models_lock:
        model = _models.get(key)
        if model is None:
            logger.info("Loading %s ...", key)
            try:
                model = load()
            except ModelUnavailable:
                raise
            except Exception as exc:
                logger.exception("Loading %s failed", key)
                raise ModelUnavailable(f"Model {key} couldn't be loaded: {exc}")
            _models[key] = model
            logger.info("%s loaded", key)
    return model


# rfdetr class for each hosted detection id.
_RFDETR_CLASSES = {
    "rfdetr-nano": "RFDETRNano",
    "rfdetr-small": "RFDETRSmall",
    "rfdetr-medium": "RFDETRMedium",
    "rfdetr-base": "RFDETRBase",
}

# COCO category ids, which is what RF-DETR predicts. The gaps are ids COCO never used.
_COCO_NAMES = [
    None, "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", None, "stop sign", "parking meter", "bench", "bird", "cat",
    "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", None, "backpack",
    "umbrella", None, None, "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
    "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", None, "wine glass", "cup", "fork", "knife", "spoon", "bowl",
    "banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut",
    "cake", "chair", "couch", "potted plant", "bed", None, "dining table", None, None, "toilet",
    None, "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave", "oven",
    "toaster", "sink", "refrigerator", None, "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
]  # fmt: skip


def coco_label(class_id: int) -> str:
    if 0 <= class_id < len(_COCO_NAMES) and _COCO_NAMES[class_id]:
        return _COCO_NAMES[class_id]
    return str(class_id)


def _get_detector(model_id: str):
    if model_id not in DETECTION_MODELS:
        raise ValueError(f"Unknown detection model {model_id}")

    def load():
        import rfdetr

        return getattr(rfdetr, _RFDETR_CLASSES[model_id])()

    return _cached(f"rfdetr:{model_id}", load)


def _get_owlv2():
    def load():
        from transformers import Owlv2ForObjectDetection, Owlv2Processor

        return {
            "processor": Owlv2Processor.from_pretrained(OWLV2_WEIGHTS),
            "model": Owlv2ForObjectDetection.from_pretrained(OWLV2_WEIGHTS).eval(),
        }

    return _cached("owlv2", load)


def _get_depth():
    def load():
        from transformers import pipeline

        return pipeline("depth-estimation", model=DEPTH_WEIGHTS)

    return _cached("depth-anything-v2", load)


def _get_sam():
    """A callable ``sam(image, boxes=None, points=None, labels=None)`` that
    returns ``[(mask HxW bool array, score), ...]``, one per prompted object.

    ``boxes`` are pixel xyxy (one object each); ``points`` is a list of
    objects, each a list of pixel ``[x, y]`` with matching ``labels``.
    """

    def load():
        import torch
        from transformers import Sam2Model, Sam2Processor

        processor = Sam2Processor.from_pretrained(SAM_WEIGHTS)
        model = Sam2Model.from_pretrained(SAM_WEIGHTS).eval()

        def sam(image, boxes=None, points=None, labels=None):
            kwargs: dict[str, Any] = {
                "images": image.convert("RGB"),
                "return_tensors": "pt",
            }
            if boxes:
                kwargs["input_boxes"] = [boxes]
            if points:
                kwargs["input_points"] = [points]
                kwargs["input_labels"] = [labels]
            inputs = processor(**kwargs)
            with torch.no_grad():
                out = model(**inputs, multimask_output=False)
            masks = processor.post_process_masks(
                out.pred_masks.cpu(), inputs["original_sizes"]
            )[0]
            n = masks.shape[0]
            scores = out.iou_scores[0].reshape(n, -1)[:, 0].tolist()
            arr = _to_numpy(masks).reshape(n, -1, image.height, image.width)[:, 0]
            return [(arr[i] > 0, float(scores[i])) for i in range(n)]

        return sam

    return _cached("sam2", load)


def _mask_iou(a: np.ndarray, b: np.ndarray) -> float:
    inter = np.logical_and(a, b).sum()
    union = np.logical_or(a, b).sum()
    return float(inter / union) if union else 0.0


def _get_ocr():
    def load():
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()

    return _cached("rapidocr", load)


def _get_clip():
    def load():
        from transformers import CLIPModel, CLIPProcessor

        return {
            "processor": CLIPProcessor.from_pretrained(CLIP_WEIGHTS),
            "model": CLIPModel.from_pretrained(CLIP_WEIGHTS).eval(),
        }

    return _cached("clip", load)


# ── Helpers ───────────────────────────────────────────────────


def _r4(v: float) -> float:
    return round(float(v), 4)


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def _image_info(image: Image.Image) -> dict[str, int]:
    return {"width": image.width, "height": image.height}


def _norm_bbox(x1: float, y1: float, x2: float, y2: float, w: int, h: int) -> dict:
    x1, x2 = max(0.0, min(float(x1), w)), max(0.0, min(float(x2), w))
    y1, y2 = max(0.0, min(float(y1), h)), max(0.0, min(float(y2), h))
    return {
        "x": _r4(x1 / w),
        "y": _r4(y1 / h),
        "w": _r4((x2 - x1) / w),
        "h": _r4((y2 - y1) / h),
    }


def png_size(width: int, height: int) -> tuple[int, int]:
    """(width, height) scaled so the longest side is at most MAX_PNG_SIDE."""
    scale = min(1.0, MAX_PNG_SIDE / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def _png_b64(array: np.ndarray, resample=Image.BILINEAR) -> str:
    """Base64 PNG of an 8-bit array, downscaled to png_size when larger."""
    img = Image.fromarray(array)
    target = png_size(*img.size)
    if target != img.size:
        img = img.resize(target, resample)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def encode_mask(mask: np.ndarray, size: tuple[int, int]) -> Optional[dict]:
    """A boolean mask -> contract mask entry (without score); None when empty.

    ``size`` is the image's (width, height); masks of another size are resized.
    """
    m = np.asarray(mask).astype(bool)
    if m.shape[::-1] != size:
        m = (
            np.asarray(
                Image.fromarray(m.astype(np.uint8) * 255).resize(size, Image.NEAREST)
            )
            > 127
        )
    ys, xs = np.nonzero(m)
    if len(xs) == 0:
        return None
    w, h = size
    return {
        "bbox": _norm_bbox(xs.min(), ys.min(), xs.max() + 1, ys.max() + 1, w, h),
        "area": _r4(m.mean()),
        "mask": _png_b64(m.astype(np.uint8) * 255, Image.NEAREST),
    }


def depth_result(raw: np.ndarray, image: Image.Image, start: float) -> dict[str, Any]:
    """Contract depth result from the model's raw (relative inverse) depth.

    ``raw`` is resized to the image size; Depth Anything predicts larger
    values for closer points, so min-max normalization makes closer brighter.
    """
    raw = np.asarray(raw, dtype=np.float32).squeeze()
    if raw.shape != (image.height, image.width):
        raw = np.asarray(
            Image.fromarray(raw).resize(image.size, Image.BILINEAR),
            dtype=np.float32,
        )
    lo, hi = float(raw.min()), float(raw.max())
    norm = ((raw - lo) / (hi - lo + 1e-8) * 255).clip(0, 255).astype(np.uint8)
    p5, median, p95 = np.percentile(raw, [5, 50, 95])
    return {
        "model": DEPTH_MODEL,
        "depth_map": _png_b64(norm),
        "depth_map_format": "png",
        "depth_map_width": png_size(image.width, image.height)[0],
        "depth_map_height": png_size(image.width, image.height)[1],
        "encoding": DEPTH_ENCODING,
        "stats": {
            "min": _r4(lo),
            "max": _r4(hi),
            "mean": _r4(raw.mean()),
            "median": _r4(median),
            "p5": _r4(p5),
            "p95": _r4(p95),
        },
        "image": _image_info(image),
        "width": image.width,
        "height": image.height,
        "inference_ms": _ms(start),
    }


def _to_numpy(t: Any) -> np.ndarray:
    if hasattr(t, "detach"):
        t = t.detach().cpu().numpy()
    return np.asarray(t)


# ── Service ───────────────────────────────────────────────────


class InferenceService:
    """Run inference for hosted API endpoints."""

    @staticmethod
    def ensure_available(task: str) -> None:
        ensure_available(task)

    async def detect(
        self,
        image: Image.Image,
        confidence: float = 0.25,
        model: str = DEFAULT_DETECTION_MODEL,
    ) -> dict[str, Any]:
        """RF-DETR object detection (80 COCO classes). ``model`` is a catalog id."""
        ensure_available("detect")
        detector = _get_detector(model)
        rgb = image.convert("RGB")
        w, h = rgb.size
        start = time.perf_counter()
        dets = detector.predict(rgb, threshold=confidence)
        elapsed = _ms(start)

        objects = []
        for i in range(len(dets.xyxy)):
            x1, y1, x2, y2 = (float(v) for v in dets.xyxy[i])
            x1, x2 = max(0.0, x1) / w, min(float(w), x2) / w
            y1, y2 = max(0.0, y1) / h, min(float(h), y2) / h
            objects.append(
                {
                    "label": coco_label(int(dets.class_id[i])),
                    "confidence": _r4(dets.confidence[i]),
                    "bbox": {
                        "x": _r4(x1),
                        "y": _r4(y1),
                        "w": _r4(x2 - x1),
                        "h": _r4(y2 - y1),
                    },
                }
            )
        objects.sort(key=lambda o: o["confidence"], reverse=True)
        return {
            "model": model,
            "objects": objects,
            "image": _image_info(image),
            "inference_ms": elapsed,
        }

    async def detect_grounded(
        self,
        image: Image.Image,
        classes: list[str],
        confidence: float = 0.1,
    ) -> dict[str, Any]:
        """Open-vocabulary detection of ``classes`` with OWLv2."""
        ensure_available("grounded_detect")
        owl = _get_owlv2()
        import torch

        start = time.perf_counter()
        processor, model = owl["processor"], owl["model"]
        inputs = processor(text=[classes], images=image, return_tensors="pt")
        with torch.no_grad():
            outputs = model(**inputs)
        # OWLv2 pads the image to a square at the bottom/right, so boxes are
        # in a side x side frame whose top-left matches the original image.
        side = max(image.width, image.height)
        post = getattr(processor, "post_process_grounded_object_detection", None) or (
            processor.post_process_object_detection
        )
        found = post(
            outputs=outputs,
            threshold=confidence,
            target_sizes=torch.tensor([[side, side]]),
        )[0]
        elapsed = _ms(start)

        objects = []
        for box, score, label in zip(
            found["boxes"].tolist(), found["scores"].tolist(), found["labels"].tolist()
        ):
            bbox = _norm_bbox(*box, image.width, image.height)
            if bbox["w"] <= 0 or bbox["h"] <= 0:
                continue
            objects.append(
                {"label": classes[int(label)], "confidence": _r4(score), "bbox": bbox}
            )
        objects.sort(key=lambda o: o["confidence"], reverse=True)
        return {
            "model": GROUNDED_MODEL,
            "objects": objects,
            "prompt": ", ".join(classes),
            "classes": classes,
            "image": _image_info(image),
            "inference_ms": elapsed,
        }

    async def depth(self, image: Image.Image) -> dict[str, Any]:
        """Depth Anything V2 Small: base64 PNG depth map + stats."""
        ensure_available("depth")
        pipe = _get_depth()
        start = time.perf_counter()
        out = pipe(image.convert("RGB"))
        raw = (
            out["predicted_depth"]
            if isinstance(out, dict)
            else out[0]["predicted_depth"]
        )
        return depth_result(_to_numpy(raw), image, start)

    async def segment(
        self,
        image: Image.Image,
        boxes: Optional[list[dict]] = None,
        points: Optional[list[dict]] = None,
        model: str = SAM_MODEL,
    ) -> dict[str, Any]:
        """SAM 2.1 (tiny) prompted by normalized boxes and/or points.

        With boxes: one mask per box (points apply to every box). Points only:
        one mask. Neither: segment everything (at most 64 masks, largest first).
        """
        ensure_available("segment")
        sam = _get_sam()
        w, h = image.size
        start = time.perf_counter()
        px_points = [[p["x"] * w, p["y"] * h] for p in points or []]
        px_labels = [p["label"] for p in points or []]

        found: list[tuple[np.ndarray, float]] = []
        if boxes:
            xyxy = [
                [b["x"] * w, b["y"] * h, (b["x"] + b["w"]) * w, (b["y"] + b["h"]) * h]
                for b in boxes
            ]
            if px_points:
                for box in xyxy:
                    found += sam(
                        image, boxes=[box], points=[px_points], labels=[px_labels]
                    )
            else:
                found += sam(image, boxes=xyxy)
        elif px_points:
            found += sam(image, points=[px_points], labels=[px_labels])
        else:
            # Everything: one object per grid point; keep confident, distinct masks.
            step_x, step_y = w / SAM_GRID, h / SAM_GRID
            grid = [
                [[(i + 0.5) * step_x, (j + 0.5) * step_y]]
                for j in range(SAM_GRID)
                for i in range(SAM_GRID)
            ]
            kept: list[tuple[np.ndarray, float]] = []
            for m, score in sorted(
                sam(image, points=grid, labels=[[1]] * len(grid)), key=lambda t: -t[1]
            ):
                if score < 0.7 or not m.any():
                    continue
                if all(_mask_iou(m, k) < 0.8 for k, _ in kept):
                    kept.append((m, score))
            found = kept

        masks = []
        for m, score in found:
            entry = encode_mask(m, (w, h))
            if entry is None:
                continue
            entry["score"] = _r4(score) if score is not None else None
            masks.append(entry)
        if not boxes and not px_points:
            masks.sort(key=lambda m: m["area"], reverse=True)
            masks = masks[:MAX_AUTO_MASKS]
        return {
            "model": model,
            "masks": masks,
            "image": _image_info(image),
            "inference_ms": _ms(start),
        }

    async def ocr(self, image: Image.Image) -> dict[str, Any]:
        """RapidOCR (PP-OCRv4): text lines with normalized boxes."""
        ensure_available("ocr")
        engine = _get_ocr()
        start = time.perf_counter()
        found, _elapse = engine(np.asarray(image.convert("RGB")))
        lines = []
        for quad, text, score in found or []:
            xs = [float(p[0]) for p in quad]
            ys = [float(p[1]) for p in quad]
            lines.append(
                {
                    "text": text,
                    "confidence": _r4(score) if score is not None else None,
                    "bbox": _norm_bbox(
                        min(xs), min(ys), max(xs), max(ys), image.width, image.height
                    ),
                }
            )
        return {
            "model": OCR_MODEL,
            "text": "\n".join(line["text"] for line in lines),
            "lines": lines,
            "image": _image_info(image),
            "inference_ms": _ms(start),
        }

    async def embed(
        self,
        image: Optional[Image.Image] = None,
        texts: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """CLIP ViT-B/32 embeddings (L2-normalized): the image first, then texts."""
        texts = texts or []
        if image is None and not texts:
            raise ValueError("embed needs an image or texts")
        ensure_available("embed")
        clip = _get_clip()
        import torch

        processor, model = clip["processor"], clip["model"]
        start = time.perf_counter()
        embeddings = []
        with torch.no_grad():
            if image is not None:
                feats = model.get_image_features(
                    **processor(images=image.convert("RGB"), return_tensors="pt")
                )
                embeddings.append(("image", 0, feats[0]))
            if texts:
                feats = model.get_text_features(
                    **processor(
                        text=texts, return_tensors="pt", padding=True, truncation=True
                    )
                )
                embeddings += [("text", i, f) for i, f in enumerate(feats)]
        out = []
        for kind, index, vec in embeddings:
            v = _to_numpy(vec).astype(np.float64)
            v = v / (np.linalg.norm(v) or 1.0)
            out.append(
                {
                    "type": kind,
                    "index": index,
                    "embedding": [round(x, 6) for x in v.tolist()],
                }
            )
        result: dict[str, Any] = {
            "model": EMBED_MODEL,
            "dimensions": len(out[0]["embedding"]) if out else EMBED_DIMENSIONS,
            "embeddings": out,
            "inference_ms": _ms(start),
        }
        if image is not None:
            result["image"] = _image_info(image)
        return result

    _openai_client = None

    @classmethod
    def _get_openai_client(cls):
        if cls._openai_client is None:
            import openai

            cls._openai_client = openai.AsyncOpenAI()
        return cls._openai_client

    async def describe(
        self,
        image: Image.Image,
        prompt: str = "Describe what you see in this image.",
    ) -> dict[str, Any]:
        """Run scene description using OpenAI vision model. Returns text + timing."""
        start = time.perf_counter()

        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=85)
        img_b64 = base64.b64encode(buf.getvalue()).decode()

        client = self._get_openai_client()
        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{img_b64}",
                            },
                        },
                    ],
                }
            ],
            max_tokens=512,
        )

        description = response.choices[0].message.content or ""
        return {
            "model": "gpt-4o",
            "description": description,
            "image": _image_info(image),
            "inference_ms": _ms(start),
        }
