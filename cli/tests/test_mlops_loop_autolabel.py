"""`openeye mlops loop` and `openeye mlops autolabel` (fake models, no weights)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from openeye_ai.mlops.autolabel import autolabel_dir, match_class, nms, parse_prompt
from openeye_ai.mlops.feedback import annotate_failure, list_annotations
from openeye_ai.mlops.feedback_loop import (
    LoopConfig,
    build_yolo_dataset,
    run_feedback_loop,
    stage_candidate_dir,
)
from openeye_ai.mlops.schemas import AnnotationLabel
from PIL import Image


def _images(d: Path, n: int) -> list[Path]:
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        p = d / f"img{i}.jpg"
        Image.new("RGB", (64, 48), color=(i * 20 % 255, 0, 0)).save(p)
        out.append(p)
    return out


def _feedback(tmp_path, n=6, model="yolov8"):
    for i, img in enumerate(_images(tmp_path / "fb_imgs", n)):
        annotate_failure(
            model, "1.0", str(img), "mug" if i % 2 else "cup",
            AnnotationLabel.FALSE_NEGATIVE,
            correct_bbox={"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4},
        )  # fmt: skip


def _model_dir(model="yolov8"):
    from openeye_ai.config import MODELS_DIR

    d = MODELS_DIR / model
    d.mkdir(parents=True, exist_ok=True)
    (d / "yolov8n.pt").write_bytes(b"baseline")
    return d


def _fake_train(cfg, data_yaml, base_weights, out):
    assert data_yaml.exists() and base_weights.name == "yolov8n.pt"
    out.mkdir(parents=True, exist_ok=True)
    w = out / "best.pt"
    w.write_bytes(b"candidate")
    return w


def _eval_with(base, cand):
    def _eval(cfg, model_dir, eval_dataset):
        assert Path(eval_dataset).exists()
        weights = (model_dir / "yolov8n.pt").read_bytes()
        score = cand if weights == b"candidate" else base
        return {"mAP": score, "f1": score, "precision": score, "recall": score}

    return _eval


def test_build_yolo_dataset(tmp_path):
    imgs = _images(tmp_path / "i", 4)
    corr = [
        {
            "image_source": str(p),
            "label": "mug",
            "bbox": {"x": 0, "y": 0, "w": 0.5, "h": 0.5},
        }
        for p in imgs
    ]
    corr.append({"image_source": str(imgs[0]), "label": "cup"})  # no bbox
    ds = build_yolo_dataset(corr, tmp_path / "ds", val_fraction=0.5)
    assert ds["skipped_no_bbox"] == 1 and ds["train_images"] + ds["val_images"] == 4
    data = yaml.safe_load((tmp_path / "ds" / "data.yaml").read_text())
    assert data["names"] == {0: "mug"}
    lbl = next((tmp_path / "ds" / "labels").rglob("*.txt")).read_text().split()
    assert lbl == ["0", "0.250000", "0.250000", "0.500000", "0.500000"]


def test_stage_candidate_dir_replaces_weights(tmp_path):
    md = tmp_path / "m"
    md.mkdir()
    (md / "yolov8n.pt").write_bytes(b"old")
    (md / "config.json").write_text("{}")
    cand = tmp_path / "best.pt"
    cand.write_bytes(b"new")
    d = stage_candidate_dir(md, cand, tmp_path / "staged")
    assert (d / "yolov8n.pt").read_bytes() == b"new" and (d / "config.json").exists()


def test_loop_dry_run_writes_nothing(tmp_path):
    _feedback(tmp_path)
    _model_dir()
    cfg = LoopConfig(
        model="yolov8", work_dir=tmp_path / "work", dry_run=True, min_feedback=3
    )
    report = run_feedback_loop(cfg, train_fn=_fake_train, eval_fn=_eval_with(0.5, 0.6))
    assert report.decision == "planned"
    assert [s.status for s in report.steps] == ["planned"] * 5
    assert not (tmp_path / "work").exists()
    assert len(list_annotations("yolov8", unfed_only=True)) == 6


def test_loop_stops_without_enough_feedback(tmp_path):
    _feedback(tmp_path, n=2)
    cfg = LoopConfig(model="yolov8", work_dir=tmp_path / "w", min_feedback=5)
    assert run_feedback_loop(cfg).decision == "stopped"


def test_loop_promotes_when_better(tmp_path):
    _feedback(tmp_path)
    md = _model_dir()
    cfg = LoopConfig(
        model="yolov8", work_dir=tmp_path / "w", min_feedback=1, min_improvement=0.05,
        val_fraction=0.5, install=True, version="2.0.0",
    )  # fmt: skip
    report = run_feedback_loop(cfg, train_fn=_fake_train, eval_fn=_eval_with(0.5, 0.6))
    assert report.decision == "promoted", report.steps
    assert (md / "yolov8n.pt").read_bytes() == b"candidate"
    assert (md / "backups" / "2.0.0" / "yolov8n.pt").read_bytes() == b"baseline"
    assert (md / "candidates" / "2.0.0" / "best.pt").exists()
    saved = json.loads((tmp_path / "w" / "loop_report.json").read_text())
    assert saved["decision"] == "promoted" and saved["candidate"]["mAP"] == 0.6
    assert list_annotations("yolov8", unfed_only=True) == []


def test_loop_rejects_regression(tmp_path):
    _feedback(tmp_path)
    md = _model_dir()
    cfg = LoopConfig(
        model="yolov8",
        work_dir=tmp_path / "w",
        min_feedback=1,
        val_fraction=0.5,
        install=True,
    )
    report = run_feedback_loop(cfg, train_fn=_fake_train, eval_fn=_eval_with(0.6, 0.55))
    assert report.decision == "rejected"
    assert (md / "yolov8n.pt").read_bytes() == b"baseline"


def test_loop_registry_promotion(tmp_path):
    from openeye_ai.mlops.model_registry import list_versions, upload_and_register
    from openeye_ai.mlops.schemas import ModelFormat, ModelUploadRequest

    _feedback(tmp_path, model="mydet")
    src = tmp_path / "w0.pt"
    src.write_bytes(b"baseline")
    upload_and_register(
        ModelUploadRequest(
            name="mydet",
            key="mydet",
            task="detection",
            format=ModelFormat.PYTORCH,
            file_path=str(src),
            version="1.0.0",
        )
    )
    from openeye_ai.config import MODELS_DIR

    (MODELS_DIR / "mydet" / "yolov8n.pt").write_bytes(b"baseline weights")
    cfg = LoopConfig(
        model="mydet",
        work_dir=tmp_path / "w",
        min_feedback=1,
        val_fraction=0.5,
        version="1.1.0",
    )
    report = run_feedback_loop(cfg, train_fn=_fake_train, eval_fn=_eval_with(0.4, 0.7))
    assert report.decision == "promoted", report.steps
    assert "1.1.0" in [v.version for v in list_versions("mydet")]
    assert "promotion to staging" in report.steps[-1].detail


def test_loop_cli_dry_run(tmp_path):
    from openeye_ai.commands.mlops import mlops_app
    from typer.testing import CliRunner

    _feedback(tmp_path)
    r = CliRunner().invoke(
        mlops_app,
        [
            "loop",
            "yolov8",
            "--dry-run",
            "--min-feedback",
            "1",
            "-w",
            str(tmp_path / "w"),
        ],
    )
    assert r.exit_code == 0, r.output
    assert "planned" in r.output


# ── autolabel ────────────────────────────────────────────────────────


class FakeLabeler:
    def detect(self, image, classes):
        return [
            {
                "label": "red mug",
                "confidence": 0.8,
                "bbox": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.3},
            },
            {
                "label": "mug",
                "confidence": 0.5,
                "bbox": {"x": 0.11, "y": 0.1, "w": 0.3, "h": 0.3},
            },  # dup
            {
                "label": "laptop",
                "confidence": 0.2,
                "bbox": {"x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2},
            },  # low
            {
                "label": "giraffe",
                "confidence": 0.9,
                "bbox": {"x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2},
            },
            {
                "label": "laptop",
                "confidence": 0.7,
                "bbox": {"x": 0.9, "y": 0.9, "w": 0.3, "h": 0.3},
            },  # clipped
        ]


class ShrinkRefiner:
    def refine(self, image, objects):
        return [{**o, "bbox": {**o["bbox"], "w": o["bbox"]["w"] / 2}} for o in objects]


def test_prompt_and_matching():
    assert parse_prompt("Mug, laptop . cell phone, mug") == [
        "mug",
        "laptop",
        "cell phone",
    ]
    assert match_class("red mug", ["mug", "laptop"]) == "mug"
    assert match_class("phone", ["cell phone", "laptop"]) == "cell phone"
    assert match_class("giraffe", ["mug"]) is None
    objs = [
        {"label": "a", "confidence": 0.9, "bbox": {"x": 0, "y": 0, "w": 1, "h": 1}},
        {"label": "a", "confidence": 0.5, "bbox": {"x": 0, "y": 0, "w": 1, "h": 1}},
        {"label": "b", "confidence": 0.5, "bbox": {"x": 0, "y": 0, "w": 1, "h": 1}},
    ]
    assert len(nms(objs)) == 2


def test_autolabel_writes_yolo_dataset_and_review(tmp_path):
    _images(tmp_path / "src" / "sub", 5)
    (tmp_path / "src" / "notes.txt").write_text("x")
    out = tmp_path / "ds"
    s = autolabel_dir(
        tmp_path / "src",
        out,
        ["mug", "laptop"],
        FakeLabeler(),
        review=True,
        val_fraction=0.4,
    )
    assert s.images == 5 and s.boxes == 10 and s.per_class == {"mug": 5, "laptop": 5}
    assert s.train + s.val == 5
    data = yaml.safe_load((out / "data.yaml").read_text())
    assert data["names"] == {0: "mug", 1: "laptop"}
    lines = next((out / "labels").rglob("*.txt")).read_text().splitlines()
    assert lines[0].startswith("0 ") and lines[1].startswith("1 ")
    # clipped laptop box: x 0.9..1.0
    cx, w = float(lines[1].split()[1]), float(lines[1].split()[3])
    assert w == pytest.approx(0.1) and cx == pytest.approx(0.95)
    html = (out / "review.html").read_text()
    assert html.count("<figure") == 5 and "data:image/jpeg;base64," in html
    assert json.loads((out / "autolabel.json").read_text())["classes"] == [
        "mug",
        "laptop",
    ]


def test_autolabel_refiner_and_polygons(tmp_path):
    _images(tmp_path / "src", 1)
    s = autolabel_dir(
        tmp_path / "src",
        tmp_path / "o",
        ["mug"],
        FakeLabeler(),
        refiner=ShrinkRefiner(),
    )
    line = next((tmp_path / "o" / "labels").rglob("*.txt")).read_text().split()
    assert float(line[3]) == pytest.approx(0.15) and s.boxes == 1


def test_autolabel_cli_requires_grounding_dino(tmp_path):
    from openeye_ai.commands.mlops import mlops_app
    from typer.testing import CliRunner

    _images(tmp_path / "src", 1)
    r = CliRunner().invoke(
        mlops_app,
        [
            "autolabel",
            str(tmp_path / "src"),
            "--prompt",
            "mug",
            "--out",
            str(tmp_path / "o"),
        ],
    )
    assert r.exit_code == 1 and "openeye pull grounding-dino" in r.output


def test_balanced_splits_never_empty():
    from openeye_ai.mlops.feedback_loop import _balanced_splits

    for n in range(2, 12):
        for frac in (0.01, 0.2, 0.99):
            keys = [f"/tmp/run{n}-{frac}/img{i}.jpg" for i in range(n)]
            splits = _balanced_splits(keys, frac)
            assert "train" in splits and "val" in splits, (n, frac, splits)
            assert splits == _balanced_splits(keys, frac)  # stable
    assert _balanced_splits(["only.jpg"], 0.2) in (["train"], ["val"])


def test_find_weights_tie_is_deterministic(tmp_path):
    from openeye_ai.mlops.feedback_loop import find_weights

    for name in ("b.pt", "a.pt", "c.onnx"):
        (tmp_path / name).write_bytes(b"same")
    assert find_weights(tmp_path).name == "c.onnx"
    (tmp_path / "a.pt").write_bytes(b"bigger file")
    assert find_weights(tmp_path).name == "a.pt"
