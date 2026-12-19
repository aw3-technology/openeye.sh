"""Result exporters for ``openeye run --format``.

Records are ``PredictionResult`` dicts, optionally with a ``frame`` key
(``{"index", "timestamp_s"}``) for video input.

* ``json``    - one object (single input) or a list
* ``jsonl``   - one record per line (streamable, used by ``--resume``)
* ``csv``     - one row per detection
* ``coco``    - a COCO detection dataset (``images``/``annotations``/``categories``)
* ``geojson`` - a FeatureCollection of box polygons in *image pixel* coordinates
* ``yolo``    - per-image ``<stem>.txt`` label files + ``classes.txt`` in a directory
* ``voc``     - per-image Pascal VOC ``<stem>.xml`` files in a directory
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse
from xml.sax.saxutils import escape

FORMATS = ("json", "jsonl", "coco", "yolo", "voc", "csv", "geojson")
DIR_FORMATS = {"yolo", "voc"}
STREAM_FORMATS = {"jsonl"}


def dumps_compact(record: dict[str, Any]) -> str:
    return json.dumps(record, separators=(",", ":"), ensure_ascii=False)


# ── helpers ──────────────────────────────────────────────────────────


def record_key(record: dict[str, Any]) -> tuple[str, int | None]:
    """Identity of a record for ``--resume``: (source, frame index)."""
    frame = record.get("frame") or {}
    return str(record.get("image", {}).get("source", "")), frame.get("index")


def record_stem(record: dict[str, Any]) -> str:
    source = str(record.get("image", {}).get("source", "image"))
    parsed = urlparse(source)
    name = (
        Path(parsed.path if parsed.scheme in ("http", "https") else source).stem
        or "image"
    )
    frame = record.get("frame")
    if frame and frame.get("index") is not None:
        name = f"{name}_f{int(frame['index']):06d}"
    return name


def _unique_stems(records: list[dict[str, Any]]) -> list[str]:
    seen: dict[str, int] = {}
    stems = []
    for r in records:
        stem = record_stem(r)
        n = seen.get(stem, 0)
        seen[stem] = n + 1
        stems.append(stem if n == 0 else f"{stem}_{n}")
    return stems


def _px_box(obj: dict, width: int, height: int) -> tuple[float, float, float, float]:
    b = obj["bbox"]
    return b["x"] * width, b["y"] * height, b["w"] * width, b["h"] * height


def category_list(
    records: Iterable[dict[str, Any]], preferred: list[str] | None = None
) -> list[str]:
    """Stable label order: ``preferred`` (e.g. ``--classes``) first, then first-seen."""
    labels: list[str] = list(preferred or [])
    lower = {label.lower() for label in labels}
    for r in records:
        for o in r.get("objects") or []:
            label = str(o.get("label", ""))
            if label.lower() not in lower:
                labels.append(label)
                lower.add(label.lower())
    return labels


def _class_index(labels: list[str]) -> dict[str, int]:
    return {label.lower(): i for i, label in enumerate(labels)}


# ── text formats ─────────────────────────────────────────────────────


def to_json(
    records: list[dict[str, Any]], *, single: bool, indent: int | None = None
) -> str:
    payload: Any = records[0] if single and len(records) == 1 else records
    if indent is None:
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return json.dumps(payload, indent=indent, ensure_ascii=False)


def to_jsonl(records: list[dict[str, Any]]) -> str:
    return "".join(dumps_compact(r) + "\n" for r in records)


CSV_FIELDS = [
    "source",
    "frame_index",
    "timestamp_s",
    "model",
    "label",
    "confidence",
    "x",
    "y",
    "w",
    "h",
    "x_px",
    "y_px",
    "w_px",
    "h_px",
    "depth_median",
]


def to_csv(records: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for r in records:
        img = r.get("image", {})
        width, height = int(img.get("width", 0)), int(img.get("height", 0))
        frame = r.get("frame") or {}
        for o in r.get("objects") or []:
            b = o["bbox"]
            x_px, y_px, w_px, h_px = _px_box(o, width, height)
            writer.writerow(
                {
                    "source": img.get("source", ""),
                    "frame_index": frame.get("index", ""),
                    "timestamp_s": frame.get("timestamp_s", ""),
                    "model": r.get("model", ""),
                    "label": o.get("label", ""),
                    "confidence": o.get("confidence", ""),
                    "x": b["x"],
                    "y": b["y"],
                    "w": b["w"],
                    "h": b["h"],
                    "x_px": round(x_px, 1),
                    "y_px": round(y_px, 1),
                    "w_px": round(w_px, 1),
                    "h_px": round(h_px, 1),
                    "depth_median": o.get("depth_median", ""),
                }
            )
    return buf.getvalue()


def to_coco(
    records: list[dict[str, Any]], preferred: list[str] | None = None
) -> dict[str, Any]:
    labels = category_list(records, preferred)
    cat_ids = {label.lower(): i + 1 for i, label in enumerate(labels)}
    stems = _unique_stems(records)
    images, annotations = [], []
    ann_id = 1
    for img_id, (r, stem) in enumerate(zip(records, stems), start=1):
        img = r.get("image", {})
        width, height = int(img.get("width", 0)), int(img.get("height", 0))
        src = str(img.get("source", ""))
        suffix = Path(urlparse(src).path).suffix if not r.get("frame") else ".jpg"
        entry: dict[str, Any] = {
            "id": img_id,
            "file_name": f"{stem}{suffix or '.jpg'}",
            "width": width,
            "height": height,
            "source": src,
        }
        if r.get("frame"):
            entry["frame_index"] = r["frame"].get("index")
            entry["timestamp_s"] = r["frame"].get("timestamp_s")
        images.append(entry)
        for o in r.get("objects") or []:
            x, y, w, h = _px_box(o, width, height)
            annotations.append(
                {
                    "id": ann_id,
                    "image_id": img_id,
                    "category_id": cat_ids[str(o.get("label", "")).lower()],
                    "bbox": [round(x, 2), round(y, 2), round(w, 2), round(h, 2)],
                    "area": round(w * h, 2),
                    "iscrowd": 0,
                    "score": o.get("confidence"),
                }
            )
            ann_id += 1
    return {
        "info": {"description": "Exported by openeye run", "version": "1.0"},
        "images": images,
        "annotations": annotations,
        "categories": [
            {"id": cat_ids[label.lower()], "name": label, "supercategory": "object"}
            for label in labels
        ],
    }


def to_geojson(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Boxes as polygons in image pixel space (x right, y down; no CRS)."""
    features = []
    for r in records:
        img = r.get("image", {})
        width, height = int(img.get("width", 0)), int(img.get("height", 0))
        frame = r.get("frame") or {}
        for o in r.get("objects") or []:
            x, y, w, h = _px_box(o, width, height)
            x0, y0, x1, y1 = round(x, 2), round(y, 2), round(x + w, 2), round(y + h, 2)
            props = {
                "label": o.get("label"),
                "confidence": o.get("confidence"),
                "source": img.get("source"),
                "model": r.get("model"),
                "image_width": width,
                "image_height": height,
            }
            if frame:
                props["frame_index"] = frame.get("index")
                props["timestamp_s"] = frame.get("timestamp_s")
            if "depth_median" in o:
                props["depth_median"] = o["depth_median"]
            features.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
                        ],
                    },
                    "properties": props,
                }
            )
    return {"type": "FeatureCollection", "features": features}


# ── per-image directory formats ──────────────────────────────────────


def write_yolo(
    records: list[dict[str, Any]], out_dir: Path, preferred: list[str] | None = None
) -> list[Path]:
    """Write ``<stem>.txt`` (``class cx cy w h``, normalized) + ``classes.txt``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = category_list(records, preferred)
    idx = _class_index(labels)
    written = []
    for r, stem in zip(records, _unique_stems(records)):
        lines = []
        for o in r.get("objects") or []:
            b = o["bbox"]
            cx, cy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
            lines.append(
                f"{idx[str(o.get('label', '')).lower()]} {cx:.6f} {cy:.6f} {b['w']:.6f} {b['h']:.6f}"
            )
        path = out_dir / f"{stem}.txt"
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        written.append(path)
    (out_dir / "classes.txt").write_text("\n".join(labels) + "\n", encoding="utf-8")
    return written


def _voc_xml(record: dict[str, Any], stem: str) -> str:
    img = record.get("image", {})
    width, height = int(img.get("width", 0)), int(img.get("height", 0))
    src = str(img.get("source", ""))
    suffix = Path(urlparse(src).path).suffix if not record.get("frame") else ".jpg"
    parts = [
        "<annotation>",
        "  <folder>openeye</folder>",
        f"  <filename>{escape(stem + (suffix or '.jpg'))}</filename>",
        f"  <path>{escape(src)}</path>",
        "  <source><database>openeye</database></source>",
        f"  <size><width>{width}</width><height>{height}</height><depth>3</depth></size>",
        "  <segmented>0</segmented>",
    ]
    for o in record.get("objects") or []:
        x, y, w, h = _px_box(o, width, height)
        xmin, ymin = max(0, int(round(x))), max(0, int(round(y)))
        xmax, ymax = min(width, int(round(x + w))), min(height, int(round(y + h)))
        parts += [
            "  <object>",
            f"    <name>{escape(str(o.get('label', '')))}</name>",
            "    <pose>Unspecified</pose>",
            "    <truncated>0</truncated>",
            "    <difficult>0</difficult>",
            f"    <confidence>{o.get('confidence', 0)}</confidence>",
            f"    <bndbox><xmin>{xmin}</xmin><ymin>{ymin}</ymin><xmax>{xmax}</xmax><ymax>{ymax}</ymax></bndbox>",
            "  </object>",
        ]
    parts.append("</annotation>")
    return "\n".join(parts) + "\n"


def write_voc(records: list[dict[str, Any]], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for r, stem in zip(records, _unique_stems(records)):
        path = out_dir / f"{stem}.xml"
        path.write_text(_voc_xml(r, stem), encoding="utf-8")
        written.append(path)
    return written


# ── dispatcher ───────────────────────────────────────────────────────


def render(
    records: list[dict[str, Any]],
    fmt: str,
    *,
    single: bool = False,
    pretty: bool = False,
    classes: list[str] | None = None,
) -> str:
    """Render a text format (everything except yolo/voc)."""
    if fmt == "json":
        return to_json(records, single=single, indent=2 if pretty else None)
    if fmt == "jsonl":
        return to_jsonl(records)
    if fmt == "csv":
        return to_csv(records)
    if fmt == "coco":
        return json.dumps(to_coco(records, classes), indent=2 if pretty else None)
    if fmt == "geojson":
        return json.dumps(to_geojson(records), indent=2 if pretty else None)
    raise ValueError(f"Unknown text format '{fmt}'")


def write_dir_format(
    records: list[dict[str, Any]],
    fmt: str,
    out_dir: Path,
    classes: list[str] | None = None,
) -> list[Path]:
    if fmt == "yolo":
        return write_yolo(records, out_dir, classes)
    if fmt == "voc":
        return write_voc(records, out_dir)
    raise ValueError(f"'{fmt}' is not a directory format")


# ── JSONL streaming + resume ─────────────────────────────────────────


def load_done_keys(path: Path) -> set[tuple[str, int | None]]:
    """Keys of records already in a JSONL file. Drops a torn last line."""
    if not path.exists():
        return set()
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        cut = raw.rfind(b"\n") + 1  # 0 if no newline at all
        path.write_bytes(raw[:cut])
        raw = raw[:cut]
    done = set()
    for line in raw.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            done.add(record_key(json.loads(line)))
        except (json.JSONDecodeError, AttributeError):
            continue
    return done


class JsonlSink:
    """Append records to a JSONL file (or stdout), flushing each line."""

    def __init__(self, path: Path | None, *, append: bool = False):
        import sys

        self.path = path
        if path is None:
            self._fh = sys.stdout
            self._owned = False
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = open(path, "a" if append else "w", encoding="utf-8")
            self._owned = True
        self.count = 0

    def write(self, record: dict[str, Any]) -> None:
        self._fh.write(dumps_compact(record) + "\n")
        self._fh.flush()
        self.count += 1

    def close(self) -> None:
        if self._owned:
            self._fh.close()
