"""Visual redaction — blur faces and license plates before frames leave the device.

Configured as a ``visual_redaction`` policy in governance YAML::

    policies:
      - name: privacy_blur
        type: visual_redaction
        config:
          targets: [faces, license_plates]   # what to redact
          labels: []              # extra detection labels to redact (e.g. person, screen)
          method: blur            # blur | pixelate | box
          strength: 0.35          # blur radius / pixel size as a share of region size
          padding: 0.15           # grow regions by this share
          face_detector: auto     # auto | yunet | haar | heuristic | none
          yunet_model: ~/.openeye/models/yunet/face_detection_yunet_2023mar.onnx
          min_face_confidence: 0.6
          plate_detector: ""      # "package.module:function" hook (image -> boxes)
          plate_fallback: vehicle_band   # vehicle_band | none
          fail_closed: true       # no face detector -> blur the whole frame
          redact_local_vlm: false # also redact frames sent to a local VLM

The one entry point is :func:`apply_redaction`: give it a PIL image, numpy
array, encoded image bytes, a base64 / data-URL string, or a result dict (its
image-bearing fields are redacted in place of the originals) and it returns
the same kind of object with the configured regions obscured.

Face detection, best first: OpenCV YuNet (``cv2.FaceDetectorYN``; needs the
ONNX model, see ``openeye govern fetch-face-model``), an OpenCV Haar cascade
(only shipped with OpenCV 4.x wheels), then a heuristic — the top of each
``person`` detection. With none of these available, ``fail_closed`` blurs the
whole frame rather than letting a face through.

License plates: an optional detector hook, detections labelled as plates, an
OpenCV plate cascade when present, then the ``vehicle_band`` fallback (the
lower-middle band of each car/truck/bus/motorcycle box).
"""

from __future__ import annotations

import base64
import importlib
import io
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import Image, ImageDraw, ImageFilter

logger = logging.getLogger(__name__)

POLICY_TYPE = "visual_redaction"
YUNET_FILE = "face_detection_yunet_2023mar.onnx"


def default_yunet_path() -> Path:
    """``$OPENEYE_HOME/models/yunet/<file>`` (``~/.openeye`` by default)."""
    home = os.environ.get("OPENEYE_HOME", "").strip()
    base = Path(home) if home else Path.home() / ".openeye"
    return base / "models" / "yunet" / YUNET_FILE


YUNET_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "face_detection_yunet/face_detection_yunet_2023mar.onnx"
)
PLATE_LABELS = {
    "license plate",
    "license_plate",
    "licence plate",
    "plate",
    "number plate",
}
FACE_LABELS = {"face", "human face"}
VEHICLE_LABELS = {"car", "truck", "bus", "motorcycle", "motorbike", "van", "vehicle"}
PERSON_LABELS = {"person", "pedestrian", "man", "woman", "child", "human"}
# Result-dict keys that may carry an encoded frame.
IMAGE_KEYS = (
    "image_b64",
    "image_base64",
    "frame",
    "frame_b64",
    "annotated_image",
    "annotated",
    "jpeg",
    "png",
    "crop",
    "thumbnail",
    "snapshot",
)

Box = tuple[float, float, float, float]  # normalised x, y, w, h


@dataclass
class RedactionConfig:
    targets: list[str] = field(default_factory=lambda: ["faces", "license_plates"])
    labels: list[str] = field(default_factory=list)
    method: str = "blur"
    strength: float = 0.35
    padding: float = 0.15
    face_detector: str = "auto"
    yunet_model: str = ""
    min_face_confidence: float = 0.6
    plate_detector: str = ""
    plate_fallback: str = "vehicle_band"
    fail_closed: bool = True
    redact_local_vlm: bool = False

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "RedactionConfig":
        d = dict(d or {})
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        cfg = cls(**known)
        cfg.targets = [t.lower().replace("-", "_") for t in cfg.targets]
        cfg.labels = [lb.lower() for lb in cfg.labels]
        if cfg.method not in ("blur", "pixelate", "box"):
            raise ValueError(
                f"redaction method must be blur, pixelate or box, not {cfg.method!r}"
            )
        return cfg

    @property
    def faces(self) -> bool:
        return "faces" in self.targets or "face" in self.targets

    @property
    def plates(self) -> bool:
        return any(
            t in self.targets for t in ("license_plates", "plates", "license_plate")
        )


@dataclass
class RedactionReport:
    regions: list[dict] = field(default_factory=list)
    full_frame: bool = False
    face_detector: str = ""

    def to_dict(self) -> dict:
        return {
            "regions": len(self.regions),
            "kinds": sorted({r["kind"] for r in self.regions}),
            "full_frame": self.full_frame,
            "face_detector": self.face_detector,
        }


# ── config discovery ──────────────────────────────────────────────────


def redaction_config_from_engine(engine: Any) -> Optional[RedactionConfig]:
    """The merged config of enabled ``visual_redaction`` policies, if any."""
    if engine is None:
        return None
    configs = [
        pc
        for name, pc in getattr(engine, "_configs", {}).items()
        if pc.type == POLICY_TYPE and name in getattr(engine, "_policies", {})
    ]
    if not configs:
        return None
    merged: dict = {}
    targets: list[str] = []
    labels: list[str] = []
    for pc in configs:
        merged.update(pc.config)
        targets += pc.config.get("targets", ["faces", "license_plates"])
        labels += pc.config.get("labels", [])
    merged["targets"] = sorted(set(targets))
    merged["labels"] = sorted(set(labels))
    return RedactionConfig.from_dict(merged)


def redaction_config_from_yaml(path: str | Path) -> Optional[RedactionConfig]:
    from governance.engine import GovernanceEngine

    return redaction_config_from_engine(GovernanceEngine(config_path=str(path)))


# ── detectors ─────────────────────────────────────────────────────────


def _cv2():
    try:
        import cv2

        return cv2
    except ImportError:
        return None


class FaceDetector:
    """YuNet -> Haar -> (heuristic handled by the caller)."""

    def __init__(self, cfg: RedactionConfig) -> None:
        self.cfg = cfg
        self.kind = "none"
        self._yunet = None
        self._haar = None
        want = cfg.face_detector
        cv2 = _cv2()
        if want in ("none", "heuristic") or cv2 is None:
            self.kind = want if want in ("none", "heuristic") else "none"
            return
        if want in ("auto", "yunet"):
            model = Path(
                os.path.expanduser(cfg.yunet_model or str(default_yunet_path()))
            )
            if model.exists() and hasattr(cv2, "FaceDetectorYN"):
                try:
                    self._yunet = cv2.FaceDetectorYN.create(
                        str(model), "", (320, 320), cfg.min_face_confidence, 0.3, 5000
                    )
                    self.kind = "yunet"
                    return
                except Exception as e:  # corrupt model, wrong opencv build
                    logger.warning("YuNet unavailable: %s", e)
        if want in ("auto", "haar"):
            data = getattr(getattr(cv2, "data", None), "haarcascades", "")
            path = Path(data) / "haarcascade_frontalface_default.xml" if data else None
            if path is not None and path.exists():
                cascade = cv2.CascadeClassifier(str(path))
                if not cascade.empty():
                    self._haar = cascade
                    self.kind = "haar"
                    return
        self.kind = "heuristic" if want == "auto" else "none"

    def detect(self, img: Image.Image) -> list[Box]:
        if self.kind not in ("yunet", "haar"):
            return []
        import numpy as np

        cv2 = _cv2()
        rgb = np.asarray(img.convert("RGB"))
        bgr = rgb[:, :, ::-1].copy()
        h, w = bgr.shape[:2]
        boxes: list[Box] = []
        if self._yunet is not None:
            self._yunet.setInputSize((w, h))
            _, faces = self._yunet.detect(bgr)
            for f in faces if faces is not None else []:
                x, y, fw, fh = (float(v) for v in f[:4])
                boxes.append((x / w, y / h, fw / w, fh / h))
        elif self._haar is not None:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            for x, y, fw, fh in self._haar.detectMultiScale(
                gray, 1.1, 5, minSize=(16, 16)
            ):
                boxes.append((x / w, y / h, fw / w, fh / h))
        return boxes


def _load_hook(spec: str) -> Callable[[Image.Image], list]:
    mod_name, _, fn_name = spec.partition(":")
    if not fn_name:
        raise ValueError(f"plate_detector must be 'module:function', got {spec!r}")
    return getattr(importlib.import_module(mod_name), fn_name)


def _norm_box(b: Any, w: int, h: int) -> Box:
    """Accept {x,y,w,h} (normalised or pixels), {x1,y1,x2,y2} or a 4-tuple."""
    if isinstance(b, dict):
        if "x1" in b:
            x, y, bw, bh = b["x1"], b["y1"], b["x2"] - b["x1"], b["y2"] - b["y1"]
        else:
            x, y, bw, bh = b["x"], b["y"], b["w"], b["h"]
    else:
        x, y, bw, bh = b
    if max(x, y, bw, bh) > 1.0:  # pixels
        return x / w, y / h, bw / w, bh / h
    return float(x), float(y), float(bw), float(bh)


# ── drawing ───────────────────────────────────────────────────────────


def _obscure(img: Image.Image, box: Box, cfg: RedactionConfig) -> None:
    W, H = img.size
    x, y, bw, bh = box
    px, py = bw * cfg.padding, bh * cfg.padding
    x1, y1 = max(0, int((x - px) * W)), max(0, int((y - py) * H))
    x2, y2 = (
        min(W, int((x + bw + px) * W + 0.999)),
        min(H, int((y + bh + py) * H + 0.999)),
    )
    if x2 <= x1 or y2 <= y1:
        return
    region = img.crop((x1, y1, x2, y2))
    rw, rh = region.size
    if cfg.method == "box":
        ImageDraw.Draw(img).rectangle((x1, y1, x2 - 1, y2 - 1), fill=(0, 0, 0))
        return
    if cfg.method == "pixelate":
        cell = max(2, int(max(rw, rh) * cfg.strength / 3))
        small = region.resize((max(1, rw // cell), max(1, rh // cell)), Image.BILINEAR)
        img.paste(small.resize((rw, rh), Image.NEAREST), (x1, y1))
        return
    radius = max(4.0, max(rw, rh) * cfg.strength)
    img.paste(region.filter(ImageFilter.GaussianBlur(radius)), (x1, y1))


# ── redactor ──────────────────────────────────────────────────────────


class Redactor:
    def __init__(self, cfg: RedactionConfig) -> None:
        self.cfg = cfg
        self.faces = FaceDetector(cfg) if cfg.faces else None
        self._plate_hook = (
            _load_hook(cfg.plate_detector) if cfg.plate_detector else None
        )
        self._plate_cascade = None
        cv2 = _cv2()
        if cfg.plates and cv2 is not None:
            data = getattr(getattr(cv2, "data", None), "haarcascades", "")
            p = Path(data) / "haarcascade_russian_plate_number.xml" if data else None
            if p is not None and p.exists():
                c = cv2.CascadeClassifier(str(p))
                self._plate_cascade = None if c.empty() else c

    def regions(
        self, img: Image.Image, detections: Optional[list[dict]] = None
    ) -> tuple[list[dict], bool]:
        """Regions to obscure and whether the whole frame must go."""
        W, H = img.size
        dets = detections or []
        out: list[dict] = []
        full = False

        def add(kind: str, box: Box) -> None:
            out.append(
                {
                    "kind": kind,
                    "bbox": {"x": box[0], "y": box[1], "w": box[2], "h": box[3]},
                }
            )

        # Explicit labels (and face/plate labels from the main detector).
        for d in dets:
            label = str(d.get("label", "")).lower()
            if "bbox" not in d:
                continue
            if label in self.cfg.labels:
                add(f"label:{label}", _norm_box(d["bbox"], W, H))
            elif self.cfg.faces and label in FACE_LABELS:
                add("face", _norm_box(d["bbox"], W, H))
            elif self.cfg.plates and label in PLATE_LABELS:
                add("license_plate", _norm_box(d["bbox"], W, H))

        if self.faces is not None:
            if self.faces.kind in ("yunet", "haar"):
                for b in self.faces.detect(img):
                    add("face", b)
            elif self.faces.kind == "heuristic":
                persons = [
                    d for d in dets if str(d.get("label", "")).lower() in PERSON_LABELS
                ]
                for d in persons:
                    x, y, bw, bh = _norm_box(d["bbox"], W, H)
                    # Head: top ~22% of the person box, middle 70% of its width.
                    add("face", (x + bw * 0.15, y, bw * 0.7, bh * 0.22))
                if not persons and self.cfg.fail_closed:
                    full = True
            elif self.cfg.fail_closed and self.cfg.face_detector != "none":
                full = True

        if self.cfg.plates:
            if self._plate_hook is not None:
                for b in self._plate_hook(img) or []:
                    add("license_plate", _norm_box(b, W, H))
            if self._plate_cascade is not None:
                import numpy as np

                cv2 = _cv2()
                gray = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
                for x, y, bw, bh in self._plate_cascade.detectMultiScale(gray, 1.1, 4):
                    add("license_plate", (x / W, y / H, bw / W, bh / H))
            if self.cfg.plate_fallback == "vehicle_band":
                for d in dets:
                    if (
                        str(d.get("label", "")).lower() in VEHICLE_LABELS
                        and "bbox" in d
                    ):
                        x, y, bw, bh = _norm_box(d["bbox"], W, H)
                        add(
                            "license_plate",
                            (x + bw * 0.2, y + bh * 0.6, bw * 0.6, bh * 0.4),
                        )
        return out, full

    def redact_image(
        self, img: Image.Image, detections: Optional[list[dict]] = None
    ) -> tuple[Image.Image, RedactionReport]:
        out = img.convert("RGB") if img.mode not in ("RGB", "RGBA") else img.copy()
        regions, full = self.regions(out, detections)
        report = RedactionReport(
            regions=regions,
            full_frame=full,
            face_detector=self.faces.kind if self.faces else "",
        )
        if full:
            _obscure(
                out,
                (0.0, 0.0, 1.0, 1.0),
                RedactionConfig.from_dict({**self.cfg.__dict__, "padding": 0}),
            )
            return out, report
        for r in regions:
            b = r["bbox"]
            _obscure(out, (b["x"], b["y"], b["w"], b["h"]), self.cfg)
        return out, report


# ── encode / decode helpers ───────────────────────────────────────────


def _decode_bytes(data: bytes) -> tuple[Image.Image, str]:
    img = Image.open(io.BytesIO(data))
    img.load()
    return img, (img.format or "JPEG")


def _encode(img: Image.Image, fmt: str) -> bytes:
    buf = io.BytesIO()
    fmt = fmt.upper()
    if fmt in ("JPEG", "JPG") and img.mode != "RGB":
        img = img.convert("RGB")
    img.save(
        buf,
        format="JPEG" if fmt == "JPG" else fmt,
        **({"quality": 90} if fmt in ("JPEG", "JPG") else {}),
    )
    return buf.getvalue()


def _redact_b64(
    s: str, redactor: Redactor, detections
) -> tuple[str, Optional[RedactionReport]]:
    prefix = ""
    payload = s
    if s.startswith("data:"):
        prefix, _, payload = s.partition(",")
        prefix += ","
    try:
        raw = base64.b64decode(payload, validate=True)
        img, fmt = _decode_bytes(raw)
    except Exception:
        return s, None  # not an image
    red, report = redactor.redact_image(img, detections)
    return prefix + base64.b64encode(_encode(red, fmt)).decode(), report


_REDACTOR_CACHE: dict[str, Redactor] = {}


def get_redactor(cfg: RedactionConfig) -> Redactor:
    """A cached :class:`Redactor` per distinct config (detectors load once)."""
    key = repr(sorted(cfg.__dict__.items()))
    red = _REDACTOR_CACHE.get(key)
    if red is None:
        if len(_REDACTOR_CACHE) > 8:
            _REDACTOR_CACHE.clear()
        red = _REDACTOR_CACHE[key] = Redactor(cfg)
    return red


def apply_redaction(
    payload: Any,
    config: RedactionConfig | dict | None = None,
    *,
    engine: Any = None,
    detections: Optional[list[dict]] = None,
    report: Optional[list] = None,
) -> Any:
    """Redact faces/plates in ``payload`` per the governance config.

    ``payload``: PIL image, numpy array (RGB), encoded image bytes, base64 or
    data-URL string, or a dict (result / message) whose image fields are
    redacted recursively. ``detections`` (OpenEye objects) feed the label,
    person-head and vehicle-band rules; for dicts, ``payload["objects"]`` is
    used when not given. Returns the same type; with no active config the
    payload is returned unchanged. Pass a list as ``report`` to collect
    :class:`RedactionReport` objects.
    """
    if config is None and engine is not None:
        config = redaction_config_from_engine(engine)
    if config is None:
        return payload
    if isinstance(config, dict):
        config = RedactionConfig.from_dict(config)
    redactor = get_redactor(config)

    def note(r: Optional[RedactionReport]) -> None:
        if r is not None and report is not None:
            report.append(r)

    if isinstance(payload, Image.Image):
        out, r = redactor.redact_image(payload, detections)
        note(r)
        return out
    if type(payload).__module__ == "numpy":
        import numpy as np

        out, r = redactor.redact_image(Image.fromarray(payload), detections)
        note(r)
        return np.asarray(
            out.convert("RGB") if payload.ndim == 3 and payload.shape[2] == 3 else out
        )
    if isinstance(payload, (bytes, bytearray)):
        img, fmt = _decode_bytes(bytes(payload))
        out, r = redactor.redact_image(img, detections)
        note(r)
        return _encode(out, fmt)
    if isinstance(payload, str):
        out, r = _redact_b64(payload, redactor, detections)
        note(r)
        return out
    if isinstance(payload, dict):
        dets = detections if detections is not None else payload.get("objects")
        new = {}
        for k, v in payload.items():
            if k in IMAGE_KEYS and isinstance(v, (str, bytes)):
                new[k] = apply_redaction(v, config, detections=dets, report=report)
            elif (
                k == "image_url"
                and isinstance(v, dict)
                and isinstance(v.get("url"), str)
            ):
                new[k] = {
                    **v,
                    "url": apply_redaction(
                        v["url"], config, detections=dets, report=report
                    ),
                }
            elif isinstance(v, (dict, list)):
                new[k] = apply_redaction(v, config, detections=dets, report=report)
            else:
                new[k] = v
        return new
    if isinstance(payload, list):
        return [
            apply_redaction(v, config, detections=detections, report=report)
            for v in payload
        ]
    return payload


def fetch_yunet_model(dest: Path | None = None, timeout: float = 60) -> Path:
    """Download the YuNet face model from the OpenCV model zoo."""
    import urllib.request

    dest = dest or default_yunet_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(YUNET_URL, timeout=timeout) as r, open(tmp, "wb") as f:
        f.write(r.read())
    tmp.replace(dest)
    return dest
