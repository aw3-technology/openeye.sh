"""Tests for the extended ``openeye run``: video, batch/glob/resume, URL/data
inputs, export formats, model chains, tiling and filters.

All adapters are stubs - nothing downloads weights or touches the network.
"""

from __future__ import annotations

import base64
import io
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conftest import make_test_registry
from openeye_ai.cli import app
from PIL import Image
from typer.testing import CliRunner

runner = CliRunner()


# ── helpers ──────────────────────────────────────────────────────────


def _registry() -> dict[str, dict[str, Any]]:
    return make_test_registry(include_sam2=True)


def _jpeg(path: Path, size=(100, 100), color="red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color=color).save(path, format="JPEG")
    return path


def _png_bytes(size=(20, 10)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color="green").save(buf, format="PNG")
    return buf.getvalue()


def _video(path: Path, frames: int = 20, fps: float = 10.0, size=(64, 48)) -> Path:
    cv2 = pytest.importorskip("cv2")
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    assert writer.isOpened()
    for i in range(frames):
        frame = np.full((size[1], size[0], 3), (i * 10) % 255, dtype=np.uint8)
        writer.write(frame)
    writer.release()
    return path


def _stdout_json(output: str):
    """CliRunner merges stderr; pull out the last JSON document."""
    for line in reversed(output.strip().splitlines()):
        line = line.strip()
        if line.startswith(("{", "[{", "[]")):
            return json.loads(line)
    raise AssertionError(f"no JSON in output:\n{output}")


DETS = [
    {
        "label": "person",
        "confidence": 0.95,
        "bbox": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4},
    },
    {
        "label": "car",
        "confidence": 0.72,
        "bbox": {"x": 0.5, "y": 0.3, "w": 0.2, "h": 0.3},
    },
    {
        "label": "dog",
        "confidence": 0.45,
        "bbox": {"x": 0.7, "y": 0.6, "w": 0.05, "h": 0.05},
    },
    # overlaps the first person heavily
    {
        "label": "person",
        "confidence": 0.60,
        "bbox": {"x": 0.11, "y": 0.21, "w": 0.3, "h": 0.4},
    },
]


class DetAdapter:
    calls: list = []

    def load(self, model_dir):
        pass

    def predict(self, image):
        DetAdapter.calls.append(image.size)
        return {"objects": [dict(o) for o in DETS], "inference_ms": 1.0}


class PromptDetAdapter(DetAdapter):
    def predict_with_prompt(self, image, prompt):
        return {
            "objects": [
                {
                    "label": prompt,
                    "confidence": 0.9,
                    "bbox": {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5},
                }
            ],
            "inference_ms": 2.0,
        }


class KwargAdapter:
    seen: dict = {}

    def load(self, model_dir):
        pass

    def predict(self, image, classes=None, max_det=None):
        KwargAdapter.seen = {"classes": classes, "max_det": max_det}
        return {"objects": [dict(o) for o in DETS], "inference_ms": 1.0}


class BoxSamAdapter:
    """SAM stub exposing predict_with_boxes."""

    boxes: list = []

    def load(self, model_dir):
        pass

    def predict(self, image):
        raise AssertionError("automatic mode should not be used")

    def predict_with_boxes(self, image, boxes):
        BoxSamAdapter.boxes = boxes
        from openeye_ai.inference.chain import _mask_to_entry

        w, h = image.size
        out = []
        for x0, y0, x1, y1 in boxes:
            m = np.zeros((h, w), dtype=bool)
            m[int(y0) : int(y1), int(x0) : int(x1)] = True
            out.append(_mask_to_entry(m, w, h, 0.9))
        return {"segmentation_masks": out, "inference_ms": 3.0}


class _FakeImagePredictor:
    def __init__(self):
        self.image_shape = None

    def set_image(self, arr):
        self.image_shape = arr.shape

    def predict(self, box, multimask_output):
        h, w = self.image_shape[:2]
        m = np.zeros((1, h, w), dtype=bool)
        x0, y0, x1, y1 = (int(v) for v in box)
        m[0, y0:y1, x0:x1] = True
        return m, np.array([0.8]), None


class InternalSamAdapter:
    """Mimics the built-in adapter: _predictor (auto generator) .predictor (image predictor)."""

    def __init__(self):
        class _Gen:
            predictor = _FakeImagePredictor()

        self._predictor = _Gen()

    def load(self, model_dir):
        pass


class DepthAdapter:
    def load(self, model_dir):
        pass

    def predict(self, image):
        w, h = image.size
        arr = np.zeros((h, w), dtype=np.uint8)
        arr[:, : w // 2] = 255  # left half "near"
        buf = io.BytesIO()
        Image.fromarray(arr, mode="L").save(buf, format="PNG")
        return {
            "depth_map": base64.b64encode(buf.getvalue()).decode(),
            "inference_ms": 4.0,
        }


def _patch(monkeypatch, adapters: dict[str, type] | type):
    run_mod = sys.modules["openeye_ai.commands.inference.run"]
    registry = _registry()
    monkeypatch.setattr(run_mod, "get_model_info", lambda m: registry[m])
    monkeypatch.setattr(run_mod, "is_downloaded", lambda m: True)
    if isinstance(adapters, dict):
        monkeypatch.setattr(
            run_mod, "get_adapter", lambda m, variant=None: adapters[m]()
        )
    else:
        monkeypatch.setattr(run_mod, "get_adapter", lambda m, variant=None: adapters())
    monkeypatch.setattr(run_mod, "MODELS_DIR", Path("/tmp/fake_models"))
    DetAdapter.calls = []


# ── default behaviour unchanged ──────────────────────────────────────


def test_single_image_default_output_unchanged(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    img = _jpeg(tmp_path / "a.jpg")
    res = runner.invoke(app, ["run", "yolov8", str(img)])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert len(data["objects"]) == 4
    assert "frame" not in data and "tiles" not in data
    assert set(data["objects"][0]) == {"label", "confidence", "bbox"}


# ── inputs: glob, URL, data URI, base64 ──────────────────────────────


def test_glob_input(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    _jpeg(tmp_path / "p" / "a.jpg")
    _jpeg(tmp_path / "p" / "b.jpg")
    _jpeg(tmp_path / "p" / "c.png")
    res = runner.invoke(app, ["run", "yolov8", str(tmp_path / "p" / "*.jpg")])
    assert res.exit_code == 0, res.output
    data = _stdout_json(res.output)
    assert [Path(r["image"]["source"]).name for r in data] == ["a.jpg", "b.jpg"]


def test_glob_no_match(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(app, ["run", "yolov8", str(tmp_path / "*.jpg")])
    assert res.exit_code == 1
    assert "No image files match" in res.output


def test_data_uri_input(tmp_openeye_home, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    uri = "data:image/png;base64," + base64.b64encode(_png_bytes()).decode()
    res = runner.invoke(app, ["run", "yolov8", uri])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["image"]["width"] == 20 and data["image"]["height"] == 10
    assert data["image"]["source"].startswith("data:image/png;base64,")


def test_base64_prefix_input(tmp_openeye_home, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app, ["run", "yolov8", "base64:" + base64.b64encode(_png_bytes()).decode()]
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["image"]["width"] == 20


def test_bad_base64_input(tmp_openeye_home, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(app, ["run", "yolov8", "base64:bm90IGFuIGltYWdl"])
    assert res.exit_code == 1
    assert "not a recognized image" in res.output


class _FakeResponse:
    def __init__(self, body: bytes, ctype: str):
        self._body = body
        self.headers = {"content-type": ctype}

    def raise_for_status(self):
        pass

    def iter_bytes(self):
        yield self._body[:5]
        yield self._body[5:]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_url_input(tmp_openeye_home, monkeypatch):
    import httpx

    _patch(monkeypatch, DetAdapter)
    seen = {}

    def fake_stream(method, url, **kw):
        seen["url"] = url
        return _FakeResponse(_png_bytes(), "image/png")

    monkeypatch.setattr(httpx, "stream", fake_stream)
    url = "https://example.com/pics/cat.png"
    res = runner.invoke(app, ["run", "yolov8", url])
    assert res.exit_code == 0, res.output
    assert seen["url"] == url
    assert json.loads(res.output)["image"]["source"] == url


def test_url_download_error(tmp_openeye_home, monkeypatch):
    import httpx

    _patch(monkeypatch, DetAdapter)

    def boom(method, url, **kw):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(httpx, "stream", boom)
    res = runner.invoke(app, ["run", "yolov8", "https://example.com/x.jpg"])
    assert res.exit_code == 1
    assert "Failed to download" in res.output


def test_url_visualize_goes_to_cwd(tmp_openeye_home, tmp_path, monkeypatch):
    import httpx

    _patch(monkeypatch, DetAdapter)
    monkeypatch.setattr(
        httpx, "stream", lambda *a, **k: _FakeResponse(_png_bytes(), "image/png")
    )
    monkeypatch.chdir(tmp_path)
    res = runner.invoke(
        app, ["run", "yolov8", "https://example.com/cat.png", "--visualize"]
    )
    assert res.exit_code == 0, res.output
    assert (tmp_path / "cat_annotated.png").exists()


# ── batch: JSONL, progress, resume ───────────────────────────────────


def test_batch_jsonl_and_resume(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    d = tmp_path / "imgs"
    for n in ("a", "b", "c"):
        _jpeg(d / f"{n}.jpg")
    out = tmp_path / "out.jsonl"

    res = runner.invoke(app, ["run", "yolov8", str(d), "-f", "jsonl", "-o", str(out)])
    assert res.exit_code == 0, res.output
    lines = out.read_text().splitlines()
    assert len(lines) == 3
    assert len(DetAdapter.calls) == 3

    # add one image and simulate a torn last write
    _jpeg(d / "d.jpg")
    out.write_text(out.read_text() + '{"model":"yolov8","ima')
    DetAdapter.calls = []
    res = runner.invoke(app, ["run", "yolov8", str(d), "-o", str(out), "--resume"])
    assert res.exit_code == 0, res.output
    assert len(DetAdapter.calls) == 1
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert [Path(r["image"]["source"]).name for r in records] == [
        "a.jpg",
        "b.jpg",
        "c.jpg",
        "d.jpg",
    ]


def test_resume_requires_output(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app, ["run", "yolov8", str(_jpeg(tmp_path / "a.jpg")), "--resume"]
    )
    assert res.exit_code == 1
    assert "--resume needs --output" in res.output


def test_resume_rejects_other_formats(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app,
        [
            "run",
            "yolov8",
            str(_jpeg(tmp_path / "a.jpg")),
            "--resume",
            "-o",
            "x.csv",
            "-f",
            "csv",
        ],
    )
    assert res.exit_code == 1
    assert "jsonl" in res.output


def test_batch_skips_broken_image(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    d = tmp_path / "imgs"
    _jpeg(d / "a.jpg")
    (d / "b.jpg").write_bytes(b"not a jpeg")
    out = tmp_path / "o.jsonl"
    res = runner.invoke(app, ["run", "yolov8", str(d), "-f", "jsonl", "-o", str(out)])
    assert res.exit_code == 0, res.output
    assert len(out.read_text().splitlines()) == 1
    assert "failed and were skipped" in res.output


def test_jsonl_stdout_single(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app, ["run", "yolov8", str(_jpeg(tmp_path / "a.jpg")), "-f", "jsonl"]
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.output.strip())["model"] == "yolov8"


# ── video ────────────────────────────────────────────────────────────


def test_video_stride_start_end(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    vid = _video(tmp_path / "clip.mp4", frames=20, fps=10)
    res = runner.invoke(app, ["run", "yolov8", str(vid), "--stride", "5"])
    assert res.exit_code == 0, res.output
    data = _stdout_json(res.output)
    assert [r["frame"]["index"] for r in data] == [0, 5, 10, 15]
    assert data[1]["frame"]["timestamp_s"] == pytest.approx(0.5)
    assert data[0]["image"]["width"] == 64

    res = runner.invoke(
        app,
        ["run", "yolov8", str(vid), "--start", "0.5", "--end", "1.2", "-f", "jsonl"],
    )
    assert res.exit_code == 0, res.output
    idx = [
        json.loads(line)["frame"]["index"]
        for line in res.output.splitlines()
        if line.startswith("{")
    ]
    assert idx == list(range(5, 12))


def test_video_end_before_start(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    vid = _video(tmp_path / "clip.mp4")
    res = runner.invoke(app, ["run", "yolov8", str(vid), "--start", "2", "--end", "1"])
    assert res.exit_code == 1


def test_video_visualize_writes_mp4(tmp_openeye_home, tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    _patch(monkeypatch, {"grounding-dino": PromptDetAdapter, "sam2": BoxSamAdapter})
    vid = _video(tmp_path / "clip.mp4", frames=12, fps=6)
    res = runner.invoke(
        app,
        [
            "run",
            "grounding-dino+sam2",
            str(vid),
            "-p",
            "mug",
            "--stride",
            "4",
            "--visualize",
        ],
    )
    assert res.exit_code == 0, res.output
    out = tmp_path / "clip_annotated.mp4"
    assert out.exists()
    cap = cv2.VideoCapture(str(out))
    assert (
        int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 12
    )  # all frames written, not just strided
    ok, frame = cap.read()
    cap.release()
    assert ok and frame.shape[:2] == (48, 64)
    data = _stdout_json(res.output)
    assert len(data) == 3 and data[0]["segmentation_masks"]


def test_video_resume(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    vid = _video(tmp_path / "clip.mp4", frames=10, fps=10)
    out = tmp_path / "v.jsonl"
    res = runner.invoke(
        app, ["run", "yolov8", str(vid), "--end", "0.5", "-o", str(out), "--resume"]
    )
    assert res.exit_code == 0, res.output
    assert len(out.read_text().splitlines()) == 5
    DetAdapter.calls = []
    res = runner.invoke(app, ["run", "yolov8", str(vid), "-o", str(out), "--resume"])
    assert res.exit_code == 0, res.output
    assert len(DetAdapter.calls) == 5
    assert [
        json.loads(line)["frame"]["index"] for line in out.read_text().splitlines()
    ] == list(range(10))


def test_annotate_overlays_masks_and_boxes():
    from openeye_ai.inference.chain import _mask_to_entry
    from openeye_ai.io.video import annotate

    img = Image.new("RGB", (40, 40), "black")
    m = np.zeros((40, 40), dtype=bool)
    m[10:20, 10:20] = True
    out = annotate(
        img,
        {
            "segmentation_masks": [_mask_to_entry(m, 40, 40, 1.0)],
            "objects": [
                {
                    "label": "x",
                    "confidence": 0.5,
                    "bbox": {"x": 0.5, "y": 0.5, "w": 0.4, "h": 0.4},
                }
            ],
        },
    )
    assert out.getpixel((15, 15)) != (0, 0, 0)
    assert out.getpixel((2, 2)) == (0, 0, 0)


# ── export formats ───────────────────────────────────────────────────


def _two_images(tmp_path) -> Path:
    d = tmp_path / "imgs"
    _jpeg(d / "a.jpg", size=(200, 100))
    _jpeg(d / "b.jpg", size=(200, 100))
    return d


def test_format_coco(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    out = tmp_path / "coco.json"
    res = runner.invoke(
        app, ["run", "yolov8", str(_two_images(tmp_path)), "-f", "coco", "-o", str(out)]
    )
    assert res.exit_code == 0, res.output
    coco = json.loads(out.read_text())
    assert [i["file_name"] for i in coco["images"]] == ["a.jpg", "b.jpg"]
    assert len(coco["annotations"]) == 8
    assert {c["name"] for c in coco["categories"]} == {"person", "car", "dog"}
    ann = coco["annotations"][0]
    assert ann["bbox"] == [20.0, 20.0, 60.0, 40.0]
    assert ann["image_id"] == 1


def test_format_yolo(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    out = tmp_path / "labels"
    res = runner.invoke(
        app,
        [
            "run",
            "yolov8",
            str(_two_images(tmp_path)),
            "-f",
            "yolo",
            "-o",
            str(out),
            "--classes",
            "car,person",
        ],
    )
    assert res.exit_code == 0, res.output
    assert (out / "classes.txt").read_text().split() == ["car", "person"]
    lines = (out / "a.txt").read_text().splitlines()
    assert len(lines) == 3  # dog filtered by --classes
    cls, cx, cy, w, h = lines[0].split()
    assert (
        cls == "1"
        and float(cx) == pytest.approx(0.25)
        and float(h) == pytest.approx(0.4)
    )


def test_format_yolo_requires_output(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app, ["run", "yolov8", str(_jpeg(tmp_path / "a.jpg")), "-f", "yolo"]
    )
    assert res.exit_code == 1
    assert "--output DIR" in res.output


def test_format_voc(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    out = tmp_path / "voc"
    res = runner.invoke(
        app,
        [
            "run",
            "yolov8",
            str(_jpeg(tmp_path / "a.jpg", size=(200, 100))),
            "-f",
            "voc",
            "-o",
            str(out),
        ],
    )
    assert res.exit_code == 0, res.output
    root = ET.parse(out / "a.xml").getroot()
    assert root.findtext("size/width") == "200"
    objs = root.findall("object")
    assert len(objs) == 4
    assert objs[0].findtext("name") == "person"
    assert (
        objs[0].findtext("bndbox/xmin") == "20"
        and objs[0].findtext("bndbox/xmax") == "80"
    )


def test_format_csv_stdout(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app, ["run", "yolov8", str(_jpeg(tmp_path / "a.jpg")), "-f", "csv"]
    )
    assert res.exit_code == 0, res.output
    lines = [line for line in res.output.splitlines() if line]
    assert lines[0].startswith("source,frame_index,timestamp_s,model,label")
    assert len(lines) == 5
    assert ",person,0.95," in lines[1]


def test_format_geojson(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    out = tmp_path / "g.geojson"
    res = runner.invoke(
        app,
        [
            "run",
            "yolov8",
            str(_jpeg(tmp_path / "a.jpg")),
            "-f",
            "geojson",
            "-o",
            str(out),
        ],
    )
    assert res.exit_code == 0, res.output
    gj = json.loads(out.read_text())
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == 4
    ring = gj["features"][0]["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1] == [10.0, 20.0]


def test_unknown_format(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app, ["run", "yolov8", str(_jpeg(tmp_path / "a.jpg")), "-f", "parquet"]
    )
    assert res.exit_code == 1
    assert "Unknown format" in res.output


def test_video_yolo_per_frame_files(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    vid = _video(tmp_path / "clip.mp4", frames=6, fps=6)
    out = tmp_path / "y"
    res = runner.invoke(
        app, ["run", "yolov8", str(vid), "--stride", "3", "-f", "yolo", "-o", str(out)]
    )
    assert res.exit_code == 0, res.output
    assert sorted(p.name for p in out.glob("clip_f*.txt")) == [
        "clip_f000000.txt",
        "clip_f000003.txt",
    ]


# ── model chains ─────────────────────────────────────────────────────


def test_chain_grounding_dino_sam2_box_prompts(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, {"grounding-dino": PromptDetAdapter, "sam2": BoxSamAdapter})
    img = _jpeg(tmp_path / "a.jpg", size=(200, 100))
    res = runner.invoke(
        app, ["run", "grounding-dino+sam2", str(img), "--prompt", "red mug"]
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["model"] == "grounding-dino+sam2"
    assert data["task"] == "detection+segmentation"
    assert BoxSamAdapter.boxes == [[50.0, 25.0, 150.0, 75.0]]
    assert data["objects"][0]["label"] == "red mug"
    assert data["objects"][0]["mask_index"] == 0
    assert data["segmentation_masks"][0]["area"] == 100 * 50


def test_chain_sam2_uses_internal_image_predictor(
    tmp_openeye_home, tmp_path, monkeypatch
):
    _patch(
        monkeypatch, {"grounding-dino": PromptDetAdapter, "sam2": InternalSamAdapter}
    )
    img = _jpeg(tmp_path / "a.jpg", size=(100, 100))
    res = runner.invoke(app, ["run", "grounding-dino+sam2", str(img), "-p", "mug"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    mask = data["segmentation_masks"][0]
    assert mask["area"] == 50 * 50
    assert mask["bbox"] == {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}
    assert mask["stability_score"] == 0.8


def test_chain_sam2_automatic_fallback():
    from openeye_ai.inference.chain import _mask_to_entry, _segment_boxes

    m = np.zeros((10, 10), dtype=bool)
    m[0:5, 0:5] = True
    auto_mask = _mask_to_entry(m, 10, 10, 0.7)

    class AutoSam:
        def predict(self, image):
            return {"segmentation_masks": [auto_mask]}

    result = {
        "objects": [
            {
                "label": "a",
                "confidence": 0.9,
                "bbox": {"x": 0.0, "y": 0.0, "w": 0.5, "h": 0.5},
            },
            {
                "label": "b",
                "confidence": 0.9,
                "bbox": {"x": 0.8, "y": 0.8, "w": 0.1, "h": 0.1},
            },
        ],
        "inference_ms": 1.0,
    }
    out = _segment_boxes(AutoSam(), Image.new("RGB", (10, 10)), result)
    assert out["objects"][0]["mask_index"] == 0
    assert "mask_index" not in out["objects"][1]
    assert len(out["segmentation_masks"]) == 1


def test_chain_yolo_depth(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, {"yolov8": DetAdapter, "depth-anything": DepthAdapter})
    img = _jpeg(tmp_path / "a.jpg", size=(100, 100))
    res = runner.invoke(app, ["run", "yolov8+depth-anything", str(img)])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["depth_map"]
    by_label = {o["label"]: o for o in data["objects"]}
    assert by_label["person"]["depth_median"] == 1.0  # x in [0.1, 0.4] -> near half
    assert by_label["dog"]["depth_median"] == 0.0  # x in [0.7, 0.75] -> far half
    assert data["inference_ms"] == pytest.approx(5.0)


def test_chain_filters_apply_before_stage(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, {"yolov8": DetAdapter, "sam2": BoxSamAdapter})
    img = _jpeg(tmp_path / "a.jpg")
    res = runner.invoke(app, ["run", "yolov8+sam2", str(img), "--classes", "car"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert len(data["objects"]) == 1 and len(BoxSamAdapter.boxes) == 1


@pytest.mark.parametrize(
    "chain,msg",
    [
        ("sam2+depth-anything", "cannot start a chain"),
        ("yolov8+grounding-dino", "Unsupported chain stage 'grounding-dino'"),
        ("yolov8+", "Malformed model chain"),
        ("yolov8+sam2+sam2", "only once"),
    ],
)
def test_unsupported_chains(tmp_openeye_home, tmp_path, monkeypatch, chain, msg):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(app, ["run", chain, str(_jpeg(tmp_path / "a.jpg"))])
    assert res.exit_code == 1
    assert msg in res.output


def test_chain_reports_missing_stage_model(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    run_mod = sys.modules["openeye_ai.commands.inference.run"]
    monkeypatch.setattr(run_mod, "is_downloaded", lambda m: m != "sam2")
    res = runner.invoke(app, ["run", "yolov8+sam2", str(_jpeg(tmp_path / "a.jpg"))])
    assert res.exit_code == 1
    assert "openeye pull sam2" in res.output


# ── tiling ───────────────────────────────────────────────────────────


def test_tile_windows_cover_image():
    from openeye_ai.inference.tiling import tile_windows

    wins = tile_windows(1000, 500, 400, 0.2)
    assert wins[0] == (0, 0, 400, 400)
    assert max(w[2] for w in wins) == 1000 and max(w[3] for w in wins) == 500
    assert all(w[2] - w[0] == 400 for w in wins)
    assert tile_windows(300, 200, 640, 0.2) == [(0, 0, 300, 200)]
    with pytest.raises(ValueError):
        tile_windows(100, 100, 50, 1.0)


def test_predict_tiled_maps_and_merges():
    from openeye_ai.inference.tiling import predict_tiled

    img = Image.new("RGB", (200, 100))
    img.paste((255, 255, 255), (90, 40, 110, 60))  # small white square near centre

    def predict(tile):
        # report a box around any white pixels found in this tile
        arr = np.asarray(tile)[..., 0] > 128
        ys, xs = np.nonzero(arr)
        if not len(xs):
            return {"objects": [], "inference_ms": 1.0}
        w, h = tile.size
        return {
            "objects": [
                {
                    "label": "sq",
                    "confidence": 0.9,
                    "bbox": {
                        "x": xs.min() / w,
                        "y": ys.min() / h,
                        "w": (xs.max() + 1 - xs.min()) / w,
                        "h": (ys.max() + 1 - ys.min()) / h,
                    },
                }
            ],
            "inference_ms": 1.0,
        }

    out = predict_tiled(predict, img, tile=100, overlap=0.5)
    assert len(out["objects"]) >= 1
    best = max(out["objects"], key=lambda o: o["bbox"]["w"])
    assert best["bbox"] == pytest.approx(
        {"x": 0.45, "y": 0.4, "w": 0.1, "h": 0.2}, abs=1e-3
    )
    assert out["_tiles"] == 1 + 3  # full image + 3 windows along x
    assert out["inference_ms"] == 4.0


def test_cli_tile(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    img = _jpeg(tmp_path / "big.jpg", size=(1000, 600))
    res = runner.invoke(
        app, ["run", "yolov8", str(img), "--tile", "640", "--overlap", "0.2"]
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    sizes = DetAdapter.calls
    assert sizes[0] == (1000, 600) and all(s == (640, 600) for s in sizes[1:])
    assert data["tiles"] == len(sizes) == 3
    # every box in global coords, within the image
    for o in data["objects"]:
        assert 0 <= o["bbox"]["x"] <= 1 and o["bbox"]["x"] + o["bbox"]["w"] <= 1.0001


def test_cli_tile_rejects_non_detection(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DepthAdapter)
    res = runner.invoke(
        app, ["run", "depth-anything", str(_jpeg(tmp_path / "a.jpg")), "--tile", "64"]
    )
    assert res.exit_code == 1
    assert "detection models" in res.output


# ── filters ──────────────────────────────────────────────────────────


def test_filters_classes_iou_maxdet_minarea(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    img = str(_jpeg(tmp_path / "a.jpg", size=(100, 100)))

    def labels(*args):
        res = runner.invoke(app, ["run", "yolov8", img, *args])
        assert res.exit_code == 0, res.output
        return [o["label"] for o in json.loads(res.output)["objects"]]

    assert labels("--classes", "Person") == ["person", "person"]
    assert labels("--iou", "0.5") == ["person", "car", "dog"]
    assert labels("--max-det", "2") == ["person", "car"]
    assert labels("--min-area", "100") == ["person", "car", "person"]  # dog is 5x5 px
    assert labels("--min-area", "0.05") == [
        "person",
        "car",
        "person",
    ]  # fraction of area
    assert labels("--classes", "person", "--iou", "0.5") == ["person"]


def test_filters_passed_to_adapter_when_supported(
    tmp_openeye_home, tmp_path, monkeypatch
):
    _patch(monkeypatch, KwargAdapter)
    res = runner.invoke(
        app,
        [
            "run",
            "yolov8",
            str(_jpeg(tmp_path / "a.jpg")),
            "--classes",
            "car",
            "--max-det",
            "1",
        ],
    )
    assert res.exit_code == 0, res.output
    assert KwargAdapter.seen == {"classes": ["car"], "max_det": 1}
    assert [o["label"] for o in json.loads(res.output)["objects"]] == ["car"]


def test_nms_unit():
    from openeye_ai.inference.postprocess import box_iou, nms

    a = {"x": 0, "y": 0, "w": 0.5, "h": 0.5}
    assert box_iou(a, a) == pytest.approx(1.0)
    assert box_iou(a, {"x": 0.6, "y": 0.6, "w": 0.1, "h": 0.1}) == 0.0
    objs = [
        {"label": "a", "confidence": 0.5, "bbox": a},
        {"label": "a", "confidence": 0.9, "bbox": a},
        {"label": "b", "confidence": 0.8, "bbox": a},
    ]
    kept = nms(objs, 0.5)
    assert [(o["label"], o["confidence"]) for o in kept] == [("a", 0.9), ("b", 0.8)]
    assert len(nms(objs, 0.5, class_aware=False)) == 1


def test_data_uri_parsing():
    from openeye_ai.io.sources import InputError, decode_data_uri

    assert decode_data_uri("data:text/plain,hi%20there") == (b"hi there", "text/plain")
    data, mime = decode_data_uri(
        "data:image/png;base64," + base64.b64encode(b"abc").decode().rstrip("=")
    )
    assert data == b"abc" and mime == "image/png"
    with pytest.raises(InputError):
        decode_data_uri("data:image/png;base64")


# ── video tracking (integration of tracking package) ─────────────────


def test_video_track_assigns_ids_and_events(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    vid = _video(tmp_path / "clip.mp4", frames=6, fps=10)
    events = tmp_path / "ev.jsonl"
    res = runner.invoke(
        app,
        [
            "run",
            "yolov8",
            str(vid),
            "--track",
            "--zone",
            "all:0,0,1,0,1,1,0,1",
            "--events",
            str(events),
        ],
    )
    assert res.exit_code == 0, res.output
    data = _stdout_json(res.output)
    tracked = [o for r in data for o in r["objects"] if "track_id" in o]
    assert tracked, data
    assert len({o["track_id"] for o in tracked}) >= 1
    assert any(r.get("counts") for r in data)
    assert events.exists()


def test_track_requires_video(tmp_openeye_home, tmp_path, monkeypatch):
    _patch(monkeypatch, DetAdapter)
    res = runner.invoke(
        app, ["run", "yolov8", str(_jpeg(tmp_path / "a.jpg")), "--track"]
    )
    assert res.exit_code == 1
    assert "need a video" in res.output
