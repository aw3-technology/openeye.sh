"""Tests for the pose / classification / OCR / face / embedding / grounded-sam2 adapters.

All heavy libraries (ultralytics, rapidocr, cv2, transformers) are replaced with
mocks in sys.modules: nothing is downloaded and no weights are loaded.
"""

from __future__ import annotations

import base64
import importlib
import io
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from openeye_ai.adapters.base import ModelNotLoadedError
from openeye_ai.schema import ImageInfo, PredictionResult
from PIL import Image
from typer.testing import CliRunner

W, H = 100, 80


def _img() -> Image.Image:
    return Image.new("RGB", (W, H), color="gray")


def _reload(module: str):
    mod = importlib.import_module(module)
    return importlib.reload(mod)


def _schema_ok(result: dict, task: str) -> PredictionResult:
    """Every adapter result must validate against PredictionResult."""
    return PredictionResult(
        model="m", task=task, image=ImageInfo(width=W, height=H, source="x"), **result
    )


class _Arr:
    """Tiny tensor stand-in: indexing, len(), tolist()."""

    def __init__(self, data):
        self._a = np.asarray(data, dtype=np.float32)

    def __len__(self):
        return len(self._a)

    def __getitem__(self, i):
        v = self._a[i]
        return _Arr(v) if isinstance(v, np.ndarray) else v

    def tolist(self):
        return self._a.tolist()


# ── Ultralytics mocks ────────────────────────────────────────────────


def _ultralytics_with(result) -> MagicMock:
    model = MagicMock(return_value=[result])
    mod = MagicMock()
    mod.YOLO = MagicMock(return_value=model)
    return mod


class _Boxes:
    def __init__(self, xyxy, conf, cls):
        self.xyxy, self.conf, self.cls = _Arr(xyxy), _Arr(conf), _Arr(cls)

    def __len__(self):
        return len(self.conf)


def _pose_result_obj():
    kp_xy = np.zeros((1, 17, 2), dtype=np.float32)
    kp_xy[0, 0] = [50, 20]  # nose
    return SimpleNamespace(
        boxes=_Boxes([[20, 10, 80, 70]], [0.93], [0]),
        keypoints=SimpleNamespace(
            xy=_Arr(kp_xy), conf=_Arr(np.full((1, 17), 0.9, dtype=np.float32))
        ),
        names={0: "person"},
    )


class TestYOLO26Weights:
    def test_loads_yolo26_weights(self, tmp_path):
        (tmp_path / "yolo26n.pt").write_bytes(b"\0")
        mod_ul = _ultralytics_with(SimpleNamespace(boxes=_Boxes([], [], []), names={}))
        with patch.dict(sys.modules, {"ultralytics": mod_ul}):
            mod = _reload("openeye_ai.adapters.yolo26")
            mod.Adapter()._do_load(tmp_path)
        assert mod_ul.YOLO.call_args[0][0].endswith("yolo26n.pt")

    def test_falls_back_to_legacy_yolo11_pull(self, tmp_path):
        (tmp_path / "yolo11n.pt").write_bytes(b"\0")
        mod_ul = _ultralytics_with(None)
        with patch.dict(sys.modules, {"ultralytics": mod_ul}):
            mod = _reload("openeye_ai.adapters.yolo26")
            mod.Adapter()._do_load(tmp_path)
        assert mod_ul.YOLO.call_args[0][0].endswith("yolo11n.pt")

    def test_pull_fetches_yolo26_from_hf(self, tmp_path):
        from openeye_ai.adapters.yolo26 import Adapter

        with patch("openeye_ai.utils.download.download_from_hf") as dl:
            Adapter().pull(tmp_path)
        dl.assert_called_once_with(
            "Ultralytics/YOLO26", tmp_path, filename="yolo26n.pt"
        )


class TestYOLOPose:
    def test_predict_returns_poses_and_objects(self, tmp_path):
        (tmp_path / "yolo26n-pose.pt").write_bytes(b"\0")
        with patch.dict(
            sys.modules, {"ultralytics": _ultralytics_with(_pose_result_obj())}
        ):
            mod = _reload("openeye_ai.adapters.yolo_pose")
            adapter = mod.Adapter()
            adapter.load(tmp_path)
            result = adapter.predict(_img())
        assert result["objects"][0]["label"] == "person"
        pose = result["poses"][0]
        assert len(pose["keypoints"]) == 17
        nose = pose["keypoints"][0]
        assert nose["name"] == "nose"
        assert nose["x"] == 0.5 and nose["y"] == 0.25
        assert pose["bbox"] == {"x": 0.2, "y": 0.125, "w": 0.6, "h": 0.75}
        _schema_ok(result, "pose")

    def test_missing_weights(self, tmp_path):
        with patch.dict(sys.modules, {"ultralytics": MagicMock()}):
            mod = _reload("openeye_ai.adapters.yolo_pose")
            with pytest.raises(FileNotFoundError, match="openeye pull yolo26-pose"):
                mod.Adapter()._do_load(tmp_path)

    def test_predict_before_load(self):
        from openeye_ai.adapters.yolo_pose import Adapter

        with pytest.raises(ModelNotLoadedError):
            Adapter().predict(_img())


class TestYOLOCls:
    def _adapter(self, tmp_path, probs, top_k=5):
        (tmp_path / "yolo26n-cls.pt").write_bytes(b"\0")
        names = {i: f"class{i}" for i in range(len(probs))}
        res = SimpleNamespace(probs=SimpleNamespace(data=_Arr(probs)), names=names)
        with patch.dict(sys.modules, {"ultralytics": _ultralytics_with(res)}):
            mod = _reload("openeye_ai.adapters.yolo_cls")
            adapter = mod.Adapter(top_k=top_k)
            adapter.load(tmp_path)
            return adapter

    def test_top_k_sorted(self, tmp_path):
        probs = [0.01, 0.6, 0.05, 0.3, 0.04]
        result = self._adapter(tmp_path, probs, top_k=3).predict(_img())
        labels = [c["label"] for c in result["classifications"]]
        assert labels == ["class1", "class3", "class2"]
        assert result["classifications"][0]["class_id"] == 1
        assert result["classifications"][0]["confidence"] == 0.6
        _schema_ok(result, "classification")


# ── RapidOCR ─────────────────────────────────────────────────────────


def _rapidocr_module(output):
    engine = MagicMock(return_value=output)
    mod = MagicMock()
    mod.RapidOCR = MagicMock(return_value=engine)
    return mod, engine


class TestRapidOCR:
    def _run(self, tmp_path, output):
        mod_ocr, engine = _rapidocr_module(output)
        with patch.dict(sys.modules, {"rapidocr": mod_ocr}):
            mod = _reload("openeye_ai.adapters.rapid_ocr")
            adapter = mod.Adapter()
            adapter.load(tmp_path)
            return adapter.predict(_img()), engine

    def test_text_and_boxes(self, tmp_path):
        out = SimpleNamespace(
            boxes=np.array(
                [
                    [[10, 50], [90, 50], [90, 70], [10, 70]],  # second line
                    [[10, 5], [60, 5], [60, 20], [10, 20]],  # first line
                ],
                dtype=np.float32,
            ),
            txts=("WORLD", "HELLO"),
            scores=(0.88, 0.97),
        )
        result, engine = self._run(tmp_path, out)
        assert result["text"] == "HELLO\nWORLD"
        first = result["text_blocks"][0]
        assert first["text"] == "HELLO"
        assert first["bbox"] == {"x": 0.1, "y": 0.0625, "w": 0.5, "h": 0.1875}
        assert len(first["polygon"]) == 4
        assert result["objects"][0]["label"] == "HELLO"
        # adapter feeds BGR uint8 arrays to RapidOCR
        arr = engine.call_args[0][0]
        assert arr.shape == (H, W, 3)
        _schema_ok(result, "ocr")

    def test_no_text(self, tmp_path):
        result, _ = self._run(
            tmp_path, SimpleNamespace(boxes=None, txts=None, scores=None)
        )
        assert result["text"] == ""
        assert result["text_blocks"] == []
        _schema_ok(result, "ocr")

    def test_pull_writes_manifest(self, tmp_path):
        mod_ocr, _ = _rapidocr_module(None)
        with (
            patch.dict(sys.modules, {"rapidocr": mod_ocr}),
            patch("importlib.metadata.version", return_value="3.10.1"),
        ):
            mod = _reload("openeye_ai.adapters.rapid_ocr")
            mod.Adapter().pull(tmp_path)
        data = json.loads((tmp_path / "rapidocr.json").read_text())
        assert data["version"] == "3.10.1"


# ── YuNet ────────────────────────────────────────────────────────────


def _cv2_with(faces):
    detector = MagicMock()
    detector.detect.return_value = (1, faces)
    cv2 = MagicMock()
    cv2.FaceDetectorYN.create.return_value = detector
    return cv2, detector


_FACE_ROW = [30, 20, 40, 40, 40, 30, 60, 30, 50, 40, 42, 50, 58, 50, 0.95]


class TestYuNet:
    def _adapter(self, tmp_path, faces):
        (tmp_path / "face_detection_yunet_2023mar.onnx").write_bytes(b"\0")
        cv2, detector = _cv2_with(faces)
        with patch.dict(sys.modules, {"cv2": cv2}):
            mod = _reload("openeye_ai.adapters.yunet")
            adapter = mod.Adapter()
            adapter.load(tmp_path)
        return adapter, detector

    def test_faces_and_landmarks(self, tmp_path):
        adapter, detector = self._adapter(
            tmp_path, np.array([_FACE_ROW], dtype=np.float32)
        )
        result = adapter.predict(_img())
        detector.setInputSize.assert_called_with((W, H))
        face = result["faces"][0]
        assert face["confidence"] == 0.95
        assert face["bbox"] == {"x": 0.3, "y": 0.25, "w": 0.4, "h": 0.5}
        assert [lm["name"] for lm in face["landmarks"]][:2] == ["right_eye", "left_eye"]
        assert result["objects"][0]["label"] == "face"
        assert "blurred_image" not in result
        _schema_ok(result, "face")

    def test_no_faces(self, tmp_path):
        adapter, _ = self._adapter(tmp_path, None)
        result = adapter.predict(_img())
        assert result["faces"] == [] and result["objects"] == []

    def test_blur_via_prompt(self, tmp_path):
        adapter, _ = self._adapter(tmp_path, np.array([_FACE_ROW], dtype=np.float32))
        img = Image.new("RGB", (W, H), color="white")
        # checkerboard inside the face so blurring visibly changes it
        for x in range(30, 70):
            for y in range(20, 60):
                if (x + y) % 2:
                    img.putpixel((x, y), (0, 0, 0))
        result = adapter.predict_with_prompt(img, "blur faces")
        blurred = Image.open(io.BytesIO(base64.b64decode(result["blurred_image"])))
        assert blurred.size == (W, H)
        a, b = np.asarray(img, dtype=int), np.asarray(blurred.convert("RGB"), dtype=int)
        assert np.abs(a[20:60, 30:70] - b[20:60, 30:70]).mean() > 20  # face changed
        assert np.array_equal(a[:5, :5], b[:5, :5])  # background untouched
        _schema_ok(result, "face")

    def test_missing_weights(self, tmp_path):
        with patch.dict(sys.modules, {"cv2": MagicMock()}):
            mod = _reload("openeye_ai.adapters.yunet")
            with pytest.raises(FileNotFoundError, match="openeye pull yunet"):
                mod.Adapter()._do_load(tmp_path)


# ── CLIP ─────────────────────────────────────────────────────────────


class TestCLIP:
    @pytest.fixture(autouse=True)
    def _torch(self):
        pytest.importorskip("torch")

    def _adapter(self, tmp_path):
        import torch

        # image embedding points along axis 0; "cat" text along axis 0, others elsewhere
        def processor(images=None, text=None, **kw):
            return {"n": len(text)} if text is not None else {"pixel_values": None}

        def text_feats(n=1, **kw):
            feats = torch.zeros(n, 4)
            for i in range(n):
                feats[i, i % 4] = 1.0
            return SimpleNamespace(pooler_output=feats)

        model = MagicMock()
        model.get_image_features.side_effect = lambda **kw: SimpleNamespace(
            pooler_output=torch.tensor([[3.0, 0.0, 0.0, 0.0]])
        )
        model.get_text_features.side_effect = text_feats
        model.logit_scale = torch.tensor(math.log(100.0))
        tr = MagicMock()
        tr.CLIPProcessor.from_pretrained.return_value = MagicMock(side_effect=processor)
        tr.CLIPModel.from_pretrained.return_value = model
        with patch.dict(sys.modules, {"transformers": tr}):
            mod = _reload("openeye_ai.adapters.clip")
            adapter = mod.Adapter()
            adapter.load(tmp_path)
        return adapter

    def test_embedding_normalized(self, tmp_path):
        result = self._adapter(tmp_path).predict(_img())
        assert result["embedding"] == [1.0, 0.0, 0.0, 0.0]
        _schema_ok(result, "embedding")

    def test_zero_shot_prompt(self, tmp_path):
        result = self._adapter(tmp_path).predict_with_prompt(_img(), "cat, dog, car")
        top = result["classifications"][0]
        assert top["label"] == "cat"
        assert top["confidence"] > 0.9
        assert abs(sum(c["confidence"] for c in result["classifications"]) - 1) < 1e-3
        _schema_ok(result, "embedding")

    def test_embed_text(self, tmp_path):
        vecs = self._adapter(tmp_path).embed_text(["a", "b"])
        assert len(vecs) == 2 and vecs[1] == [0.0, 1.0, 0.0, 0.0]

    def test_embed_text_before_load(self):
        from openeye_ai.adapters.clip import Adapter

        with pytest.raises(ModelNotLoadedError):
            Adapter().embed_text(["x"])

    def test_pull_skips_duplicate_weights(self, tmp_path):
        from openeye_ai.adapters.clip import Adapter

        with patch("huggingface_hub.snapshot_download") as snap:
            Adapter().pull(tmp_path)
        allow = snap.call_args.kwargs["allow_patterns"]
        assert "model.safetensors" in allow and not any(".bin" in p for p in allow)


# ── Grounded SAM 2 ───────────────────────────────────────────────────


class TestGroundedSAM2:
    @pytest.fixture(autouse=True)
    def _torch(self):
        pytest.importorskip("torch")

    def _adapter(self, tmp_path, boxes, labels):
        import torch

        (tmp_path / "grounding-dino").mkdir()
        (tmp_path / "sam2").mkdir()
        n = len(boxes)

        dino_proc = MagicMock(return_value={"input_ids": torch.tensor([[1, 2]])})
        dino_proc.post_process_grounded_object_detection.return_value = [
            {
                "boxes": torch.tensor(boxes, dtype=torch.float32).reshape(n, 4),
                "scores": torch.tensor([0.8] * n),
                "text_labels": labels,
            }
        ]
        masks = torch.zeros(n, 1, H, W, dtype=torch.bool)
        for i, (x1, y1, x2, y2) in enumerate(boxes):
            masks[i, 0, int(y1) : int(y2), int(x1) : int(x2)] = True
        sam_proc = MagicMock(return_value={"original_sizes": torch.tensor([[H, W]])})
        sam_proc.post_process_masks.return_value = [masks]
        sam_model = MagicMock(
            return_value=SimpleNamespace(
                pred_masks=torch.zeros(1, n, 1, 8, 8),
                iou_scores=torch.full((1, n, 1), 0.7),
            )
        )

        tr = MagicMock()
        tr.AutoProcessor.from_pretrained.return_value = dino_proc
        tr.AutoModelForZeroShotObjectDetection.from_pretrained.return_value = (
            MagicMock()
        )
        tr.Sam2Processor.from_pretrained.return_value = sam_proc
        tr.Sam2Model.from_pretrained.return_value = sam_model
        with patch.dict(sys.modules, {"transformers": tr}):
            mod = _reload("openeye_ai.adapters.grounded_sam2")
            adapter = mod.Adapter()
            adapter.load(tmp_path)
        return adapter, dino_proc, sam_proc

    def test_prompt_to_masks(self, tmp_path):
        adapter, dino_proc, sam_proc = self._adapter(
            tmp_path, [[10, 10, 30, 40], [50, 20, 90, 60]], ["cup", "laptop"]
        )
        result = adapter.predict_with_prompt(_img(), "cup, laptop")
        assert dino_proc.call_args.kwargs["text"] == "cup. laptop."
        # SAM is prompted with DINO's pixel boxes
        assert sam_proc.call_args.kwargs["input_boxes"] == [
            [[10.0, 10.0, 30.0, 40.0], [50.0, 20.0, 90.0, 60.0]]
        ]
        assert [o["label"] for o in result["objects"]] == ["cup", "laptop"]
        m0 = result["segmentation_masks"][0]
        assert m0["label"] == "cup" and m0["area"] == 20 * 30
        assert m0["stability_score"] == 0.7
        mask_img = Image.open(io.BytesIO(base64.b64decode(m0["mask"])))
        assert mask_img.size == (W, H)
        _schema_ok(result, "segmentation")

    def test_no_detections_skips_sam(self, tmp_path):
        adapter, _, sam_proc = self._adapter(tmp_path, [], [])
        result = adapter.predict(_img())
        assert result["segmentation_masks"] == [] and result["objects"] == []
        sam_proc.assert_not_called()

    def test_missing_weights(self, tmp_path):
        with patch.dict(sys.modules, {"transformers": MagicMock()}):
            mod = _reload("openeye_ai.adapters.grounded_sam2")
            with pytest.raises(FileNotFoundError, match="openeye pull grounded-sam2"):
                mod.Adapter()._do_load(tmp_path)

    def test_pull_layout(self, tmp_path):
        from openeye_ai.adapters.grounded_sam2 import Adapter

        with patch("huggingface_hub.snapshot_download") as snap:
            Adapter().pull(tmp_path)
        dirs = [Path(c.kwargs["local_dir"]).name for c in snap.call_args_list]
        repos = [c.kwargs["repo_id"] for c in snap.call_args_list]
        assert dirs == ["grounding-dino", "sam2"]
        assert repos == [
            "IDEA-Research/grounding-dino-tiny",
            "facebook/sam2.1-hiera-tiny",
        ]


# ── Registry + `openeye run` end to end (mocked libraries) ───────────


NEW_MODELS = {
    "yolo26-pose": ("pose", "yolo_pose"),
    "yolo26-cls": ("classification", "yolo_cls"),
    "rapidocr": ("ocr", "rapidocr"),
    "yunet": ("face", "yunet"),
    "clip": ("embedding", "clip"),
    "grounded-sam2": ("segmentation", "grounded_sam2"),
}


@pytest.mark.parametrize("key", sorted(NEW_MODELS))
def test_registry_entries(key):
    from openeye_ai.registry import get_adapter, get_model_info
    from openeye_ai.utils.validation import validate_model_entry

    info = get_model_info(key)
    task, adapter_key = NEW_MODELS[key]
    assert info["task"] == task and info["adapter"] == adapter_key
    validate_model_entry(info)
    assert hasattr(get_adapter(key), "predict")


def test_yolo26_entry_points_at_real_weights():
    from openeye_ai.registry import get_model_info

    info = get_model_info("yolo26")
    assert info["filename"] == "yolo26n.pt"
    assert info["hf_repo"] == "Ultralytics/YOLO26"


def _cli_mocks(key: str, tmp_path: Path) -> dict:
    """sys.modules patches + weight files so `openeye run <key>` works offline."""
    if key == "yolo26-pose":
        return {"ultralytics": _ultralytics_with(_pose_result_obj())}
    if key == "yolo26-cls":
        res = SimpleNamespace(
            probs=SimpleNamespace(data=_Arr([0.1, 0.9])), names={0: "a", 1: "b"}
        )
        return {"ultralytics": _ultralytics_with(res)}
    if key == "rapidocr":
        out = SimpleNamespace(
            boxes=np.array([[[1, 1], [9, 1], [9, 5], [1, 5]]], dtype=np.float32),
            txts=("EXIT",),
            scores=(0.9,),
        )
        return {"rapidocr": _rapidocr_module(out)[0]}
    if key == "yunet":
        return {"cv2": _cv2_with(np.array([_FACE_ROW], dtype=np.float32))[0]}
    raise AssertionError(key)


_EXPECTED_FIELD = {
    "yolo26-pose": "poses",
    "yolo26-cls": "classifications",
    "rapidocr": "text_blocks",
    "yunet": "faces",
}


@pytest.mark.parametrize("key", sorted(_EXPECTED_FIELD))
def test_openeye_run_through_registry(key, tmp_path, monkeypatch):
    from openeye_ai.cli import app
    from openeye_ai.registry import get_model_info

    models_dir = tmp_path / "models"
    model_dir = models_dir / key
    model_dir.mkdir(parents=True)
    (model_dir / ".pulled").touch()
    (model_dir / get_model_info(key)["filename"]).write_bytes(b"\0")
    monkeypatch.setattr("openeye_ai.registry.MODELS_DIR", models_dir)
    run_mod = importlib.import_module("openeye_ai.commands.inference.run")
    monkeypatch.setattr(run_mod, "MODELS_DIR", models_dir)

    img = tmp_path / "img.jpg"
    _img().save(img)
    with patch.dict(sys.modules, _cli_mocks(key, tmp_path)):
        for m in ("yolo_pose", "yolo_cls", "rapid_ocr", "yunet"):
            sys.modules.pop(f"openeye_ai.adapters.{m}", None)
        args = ["run", key, str(img)]
        if key == "yunet":
            args += ["--prompt", "blur"]
        result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    line = [ln for ln in result.stdout.splitlines() if ln.startswith("{")][-1]
    data = json.loads(line)
    assert data["task"] == NEW_MODELS[key][0]
    assert data[_EXPECTED_FIELD[key]]
    if key == "yunet":
        assert data["blurred_image"]
