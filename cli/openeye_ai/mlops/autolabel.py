"""Auto-labeling: Grounding DINO (+ optional SAM 2) -> YOLO dataset.

``openeye mlops autolabel <dir> --prompt "mug, laptop" --out dataset/``

* Each image is run through an open-vocabulary detector with the prompt
  classes; detected phrases are mapped back to the prompt classes.
* With ``--sam``, every box is refined with SAM 2 (box prompt) and tightened
  to the mask; ``--seg`` also writes YOLO-seg polygons (needs opencv).
* Output: ``images/{train,val}``, ``labels/{train,val}``, ``data.yaml`` and
  ``autolabel.json`` (per-image detections). ``--review`` writes
  ``review.html``, a contact sheet with the boxes drawn, to check before
  fine-tuning.

The labeler and refiner are small protocols, so tests (and other models)
can plug in without weights.
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import yaml
from PIL import Image, ImageDraw

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


class Labeler(Protocol):
    def detect(self, image: Image.Image, classes: list[str]) -> list[dict]: ...


class Refiner(Protocol):
    def refine(self, image: Image.Image, objects: list[dict]) -> list[dict]: ...


def parse_prompt(prompt: str) -> list[str]:
    """``"mug, laptop . cell phone"`` -> ``["mug", "laptop", "cell phone"]``."""
    parts = [p.strip().lower() for chunk in prompt.split(",") for p in chunk.split(".")]
    seen: list[str] = []
    for p in parts:
        if p and p not in seen:
            seen.append(p)
    return seen


def match_class(text: str, classes: list[str]) -> str | None:
    """Map a detector phrase back to one of the prompt classes."""
    t = text.strip().lower()
    if t in classes:
        return t
    # Longest class contained in the phrase ("red mug" -> "mug").
    contained = [c for c in classes if c in t]
    if contained:
        return max(contained, key=len)
    # Phrase contained in a class ("phone" -> "cell phone").
    within = [c for c in classes if t and t in c]
    if len(within) == 1:
        return within[0]
    return None


def _iou(a: dict, b: dict) -> float:
    ax2, ay2 = a["x"] + a["w"], a["y"] + a["h"]
    bx2, by2 = b["x"] + b["w"], b["y"] + b["h"]
    iw = max(0.0, min(ax2, bx2) - max(a["x"], b["x"]))
    ih = max(0.0, min(ay2, by2) - max(a["y"], b["y"]))
    inter = iw * ih
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else 0.0


def nms(objects: list[dict], iou_threshold: float = 0.7) -> list[dict]:
    """Per-class non-maximum suppression."""
    kept: list[dict] = []
    for o in sorted(objects, key=lambda o: -o["confidence"]):
        if all(
            k["label"] != o["label"] or _iou(k["bbox"], o["bbox"]) < iou_threshold
            for k in kept
        ):
            kept.append(o)
    return kept


# ── default models ────────────────────────────────────────────────────


class GroundingDinoLabeler:
    """Grounding DINO via OpenEye's ``grounding-dino`` adapter."""

    def __init__(self, model_dir: Path | None = None) -> None:
        from openeye_ai import config
        from openeye_ai.registry import get_adapter

        if model_dir is None:
            model_dir = Path(config.MODELS_DIR) / "grounding-dino"
            if not (model_dir / ".pulled").exists():
                raise RuntimeError(
                    "Grounding DINO is not downloaded. Run: openeye pull grounding-dino"
                )
        self._adapter = get_adapter("grounding-dino")
        self._adapter.load(model_dir)

    def detect(self, image: Image.Image, classes: list[str]) -> list[dict]:
        prompt = " . ".join(classes)
        return self._adapter.predict_with_prompt(image, prompt).get("objects", [])


class SAM2BoxRefiner:
    """Tighten boxes with SAM 2 box prompts (``pip install 'openeye-sh[sam]'``)."""

    def __init__(self, model_dir: Path | None = None, polygons: bool = False) -> None:
        from openeye_ai.config import MODELS_DIR

        try:
            from sam2.build_sam import build_sam2
            from sam2.sam2_image_predictor import SAM2ImagePredictor
        except ImportError as e:
            raise RuntimeError(
                "SAM 2 refinement needs sam2: pip install 'openeye-sh[sam]'"
            ) from e
        model_dir = model_dir or MODELS_DIR / "sam2"
        ckpts = sorted(model_dir.glob("*.pt"))
        if not ckpts:
            raise RuntimeError("SAM 2 weights not found. Run: openeye pull sam2")
        self._predictor = SAM2ImagePredictor(
            build_sam2("sam2_hiera_s.yaml", str(ckpts[0]))
        )
        self.polygons = polygons

    def refine(self, image: Image.Image, objects: list[dict]) -> list[dict]:
        import numpy as np

        if not objects:
            return objects
        W, H = image.size
        self._predictor.set_image(np.array(image.convert("RGB")))
        out = []
        for o in objects:
            b = o["bbox"]
            box = np.array(
                [b["x"] * W, b["y"] * H, (b["x"] + b["w"]) * W, (b["y"] + b["h"]) * H]
            )
            masks, _scores, _ = self._predictor.predict(box=box, multimask_output=False)
            mask = np.asarray(masks[0]) > 0
            o = dict(o)
            ys, xs = np.nonzero(mask)
            if len(xs):
                x1, x2, y1, y2 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
                o["bbox"] = {
                    "x": x1 / W,
                    "y": y1 / H,
                    "w": (x2 - x1) / W,
                    "h": (y2 - y1) / H,
                }
                if self.polygons:
                    o["polygon"] = mask_to_polygon(mask)
            out.append(o)
        return out


def mask_to_polygon(mask: Any) -> list[tuple[float, float]]:
    """Largest external contour of a boolean mask, normalised (needs opencv)."""
    import cv2
    import numpy as np

    m = np.asarray(mask, dtype=np.uint8)
    contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    c = max(contours, key=cv2.contourArea).reshape(-1, 2)
    h, w = m.shape
    return [(float(x) / w, float(y) / h) for x, y in c]


# ── pipeline ──────────────────────────────────────────────────────────


@dataclass
class AutolabelSummary:
    images: int = 0
    labeled: int = 0
    empty: int = 0
    boxes: int = 0
    per_class: dict[str, int] = field(default_factory=dict)
    train: int = 0
    val: int = 0
    data_yaml: str = ""
    review_html: str = ""
    errors: list[str] = field(default_factory=list)


def _split(name: str, val_fraction: float) -> str:
    h = int(hashlib.sha1(name.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "val" if h < val_fraction else "train"


def _yolo_line(cls_id: int, o: dict) -> str:
    if o.get("polygon"):
        pts = " ".join(f"{x:.6f} {y:.6f}" for x, y in o["polygon"])
        return f"{cls_id} {pts}"
    b = o["bbox"]
    return (
        f"{cls_id} {b['x'] + b['w'] / 2:.6f} {b['y'] + b['h'] / 2:.6f} "
        f"{b['w']:.6f} {b['h']:.6f}"
    )


def _clip_box(b: dict) -> dict:
    x1, y1 = max(0.0, b["x"]), max(0.0, b["y"])
    x2, y2 = min(1.0, b["x"] + b["w"]), min(1.0, b["y"] + b["h"])
    return {"x": x1, "y": y1, "w": max(0.0, x2 - x1), "h": max(0.0, y2 - y1)}


_PALETTE = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4",
            "#f032e6", "#bfef45", "#469990", "#9a6324"]  # fmt: skip


def _thumb(
    img: Image.Image, objects: list[dict], classes: list[str], size: int = 320
) -> str:
    im = img.convert("RGB").copy()
    im.thumbnail((size, size))
    d = ImageDraw.Draw(im)
    W, H = im.size
    for o in objects:
        b = o["bbox"]
        color = _PALETTE[classes.index(o["label"]) % len(_PALETTE)]
        box = [b["x"] * W, b["y"] * H, (b["x"] + b["w"]) * W, (b["y"] + b["h"]) * H]
        d.rectangle(box, outline=color, width=2)
        d.text(
            (box[0] + 2, box[1] + 1), f"{o['label']} {o['confidence']:.2f}", fill=color
        )
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def write_review_html(
    path: Path, cards: list[dict], classes: list[str], summary: AutolabelSummary
) -> None:
    legend = " ".join(
        f'<span style="color:{_PALETTE[i % len(_PALETTE)]}">&#9632; {html.escape(c)} '
        f"({summary.per_class.get(c, 0)})</span>"
        for i, c in enumerate(classes)
    )
    items = "\n".join(
        f'<figure class="{"empty" if not c["n"] else ""}">'
        f'<img src="data:image/jpeg;base64,{c["thumb"]}" alt="{html.escape(c["name"])}">'
        f"<figcaption>{html.escape(c['name'])} &middot; {c['split']} &middot; "
        f"{c['n']} box{'es' if c['n'] != 1 else ''}</figcaption></figure>"
        for c in cards
    )
    path.write_text(
        f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>OpenEye autolabel review</title>
<style>
body{{font:14px system-ui,sans-serif;margin:24px;background:#fafafa;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:6px;padding:6px}}
figure.empty{{opacity:.6}}
img{{width:100%;height:auto;display:block}}
figcaption{{font-size:12px;color:#555;margin-top:4px;word-break:break-all}}
</style></head><body>
<h1>Autolabel review</h1>
<p>{summary.images} images &middot; {summary.boxes} boxes &middot; {summary.empty} without
detections &middot; {summary.train} train / {summary.val} val</p>
<p>{legend}</p>
<div class="grid">
{items}
</div></body></html>
""",
        encoding="utf-8",
    )


def autolabel_dir(
    src: Path,
    out: Path,
    classes: list[str],
    labeler: Labeler,
    *,
    refiner: Refiner | None = None,
    min_confidence: float = 0.3,
    val_fraction: float = 0.2,
    keep_empty: bool = True,
    review: bool = False,
    review_limit: int = 300,
    progress: Any = None,
) -> AutolabelSummary:
    """Label every image under ``src`` and write a YOLO dataset to ``out``."""
    if not classes:
        raise ValueError("No classes in prompt")
    images = sorted(p for p in src.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
    if not images:
        raise ValueError(f"No images found in {src}")
    for split in ("train", "val"):
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)

    summary = AutolabelSummary(per_class={c: 0 for c in classes})
    records = []
    cards: list[dict] = []
    for i, path in enumerate(images):
        rel = path.relative_to(src)
        name = "_".join(rel.with_suffix("").parts)
        try:
            img = Image.open(path)
            img.load()
        except Exception as e:
            summary.errors.append(f"{rel}: {e}")
            continue
        summary.images += 1
        try:
            raw = labeler.detect(img.convert("RGB"), classes)
        except Exception as e:
            summary.errors.append(f"{rel}: {e}")
            continue
        objs = []
        for o in raw:
            cls = match_class(str(o.get("label", "")), classes)
            if cls is None or float(o.get("confidence", 0)) < min_confidence:
                continue
            box = _clip_box(o["bbox"])
            if box["w"] <= 0 or box["h"] <= 0:
                continue
            objs.append(
                {"label": cls, "confidence": float(o["confidence"]), "bbox": box}
            )
        objs = nms(objs)
        if refiner is not None and objs:
            objs = refiner.refine(img.convert("RGB"), objs)

        if not objs:
            summary.empty += 1
            if not keep_empty:
                continue
        else:
            summary.labeled += 1
        split = _split(str(rel), val_fraction)
        dest = out / "images" / split / f"{name}{path.suffix.lower()}"
        shutil.copy2(path, dest)
        (out / "labels" / split / f"{name}.txt").write_text(
            "".join(_yolo_line(classes.index(o["label"]), o) + "\n" for o in objs),
            encoding="utf-8",
        )
        summary.boxes += len(objs)
        for o in objs:
            summary.per_class[o["label"]] += 1
        setattr(summary, split, getattr(summary, split) + 1)
        records.append({"image": str(rel), "split": split, "objects": objs})
        if review and len(cards) < review_limit:
            cards.append(
                {
                    "name": str(rel),
                    "split": split,
                    "n": len(objs),
                    "thumb": _thumb(img, objs, classes),
                }
            )
        if progress:
            progress(i + 1, len(images))

    val_rel = "images/val" if summary.val else "images/train"
    data_yaml = out / "data.yaml"
    data_yaml.write_text(
        yaml.safe_dump(
            {
                "path": str(out.resolve()),
                "train": "images/train",
                "val": val_rel,
                "names": {i: c for i, c in enumerate(classes)},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    summary.data_yaml = str(data_yaml)
    (out / "autolabel.json").write_text(
        json.dumps({"classes": classes, "images": records}, indent=1), encoding="utf-8"
    )
    if review:
        rp = out / "review.html"
        write_review_html(rp, cards, classes, summary)
        summary.review_html = str(rp)
    return summary
