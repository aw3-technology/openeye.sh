"""Central device selection, ONNX providers, and the CoreML backend."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest
from openeye_ai.cli import app
from typer.testing import CliRunner

runner = CliRunner()


def _hw(monkeypatch, cuda=False, mps=False):
    monkeypatch.setattr(
        "openeye_ai.utils.hardware.detect_hardware",
        lambda: {"cpu": True, "cuda": cuda, "mps": mps},
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, None),
        ("auto", None),
        ("CPU", "cpu"),
        ("cuda", "cuda"),
        ("1", "cuda:1"),
        ("mps", "mps"),
    ],
)
def test_normalize_device(value, expected):
    from openeye_ai.utils.device import normalize_device

    assert normalize_device(value) == expected


@pytest.mark.parametrize("bad", ["gpu", "cuda:x", "tpu"])
def test_normalize_device_rejects(bad):
    from openeye_ai.utils.device import DeviceError, normalize_device

    with pytest.raises(DeviceError):
        normalize_device(bad)


def test_select_device_priority(monkeypatch, clean_env):
    from openeye_ai.utils.device import select_device

    _hw(monkeypatch, cuda=True, mps=True)
    assert select_device() == "cuda"
    _hw(monkeypatch, cuda=False, mps=True)
    assert select_device() == "mps"
    assert select_device(allow_mps=False) == "cpu"
    _hw(monkeypatch)
    assert select_device() == "cpu"


def test_select_device_env_override(monkeypatch, clean_env):
    from openeye_ai.utils.device import DeviceError, select_device, set_requested_device

    _hw(monkeypatch, cuda=True, mps=True)
    set_requested_device("cpu")
    assert select_device() == "cpu"
    # explicit mps is honoured even for models that skip it in auto mode
    set_requested_device("mps")
    assert select_device(allow_mps=False) == "mps"
    set_requested_device("auto")
    assert select_device() == "cuda"

    _hw(monkeypatch)
    clean_env["OPENEYE_DEVICE"] = "cuda"
    with pytest.raises(DeviceError, match="CUDA is not available"):
        select_device()
    clean_env["OPENEYE_DEVICE"] = "mps"
    with pytest.raises(DeviceError, match="MPS"):
        select_device()


def test_ultralytics_device_spelling(monkeypatch, clean_env):
    from openeye_ai.utils.device import ultralytics_device

    _hw(monkeypatch, cuda=True)
    assert ultralytics_device() == "0"
    clean_env["OPENEYE_DEVICE"] = "cuda:1"
    assert ultralytics_device() == "1"
    _hw(monkeypatch, mps=True)
    clean_env.pop("OPENEYE_DEVICE")
    assert ultralytics_device() == "mps"


def _fake_ort(monkeypatch, providers):
    mod = types.SimpleNamespace(get_available_providers=lambda: list(providers))
    monkeypatch.setitem(sys.modules, "onnxruntime", mod)


def test_onnx_providers(monkeypatch, clean_env):
    from openeye_ai.utils.device import DeviceError, onnx_providers

    _fake_ort(
        monkeypatch,
        ["CUDAExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider"],
    )
    # auto: CUDA when present, never CoreML
    assert onnx_providers() == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert onnx_providers("coreml") == [
        "CoreMLExecutionProvider",
        "CPUExecutionProvider",
    ]
    clean_env["OPENEYE_BACKEND"] = "coreml"
    assert onnx_providers()[0] == "CoreMLExecutionProvider"
    clean_env.pop("OPENEYE_BACKEND")
    clean_env["OPENEYE_DEVICE"] = "cpu"
    assert onnx_providers() == ["CPUExecutionProvider"]
    clean_env["OPENEYE_DEVICE"] = "mps"
    assert onnx_providers()[0] == "CoreMLExecutionProvider"

    clean_env.pop("OPENEYE_DEVICE")
    _fake_ort(monkeypatch, ["DmlExecutionProvider", "CPUExecutionProvider"])
    assert onnx_providers() == ["DmlExecutionProvider", "CPUExecutionProvider"]

    _fake_ort(monkeypatch, ["CPUExecutionProvider"])
    with pytest.raises(DeviceError, match="CoreML"):
        onnx_providers("coreml")
    clean_env["OPENEYE_DEVICE"] = "cuda"
    with pytest.raises(DeviceError, match="onnx-gpu"):
        onnx_providers()


def test_run_rejects_bad_device(oe_home, clean_env):
    r = runner.invoke(app, ["run", "yolov8", "x.jpg", "--device", "gpu"])
    assert r.exit_code == 1
    assert "Unknown device" in r.output


def test_run_device_flag_reaches_adapter(oe_home, clean_env, monkeypatch, tmp_path):
    from conftest import StubAdapter
    from PIL import Image

    seen = {}

    class DeviceStub(StubAdapter):
        def load(self, model_dir):
            import os

            seen["device"] = os.environ.get("OPENEYE_DEVICE")

    mdir = oe_home / "models" / "yolov8"
    mdir.mkdir(parents=True)
    (mdir / ".pulled").touch()
    img = tmp_path / "i.jpg"
    Image.new("RGB", (8, 8)).save(img)
    run_mod = sys.modules["openeye_ai.commands.inference.run"]
    monkeypatch.setattr(run_mod, "get_adapter", lambda m, variant=None: DeviceStub())
    r = runner.invoke(app, ["run", "yolov8", str(img), "--device", "cpu"])
    assert r.exit_code == 0, r.output
    assert seen["device"] == "cpu"


# ── CoreML backend ───────────────────────────────────────────────────


def test_wants_coreml(oe_home):
    from openeye_ai.utils.accel import wants_coreml

    assert wants_coreml("yolov8", "coreml", None)
    assert not wants_coreml("yolov8", "coreml", "quantized")
    assert not wants_coreml("yolov8", "onnx", None)
    assert not wants_coreml("yolov8", None, None)


def test_prepare_coreml_rejects_torch_models(oe_home, monkeypatch):
    from openeye_ai.registry import get_model_info
    from openeye_ai.utils.accel import BackendError, prepare_coreml

    monkeypatch.setattr("platform.system", lambda: "Darwin")
    mdir = oe_home / "models" / "depth-anything"
    mdir.mkdir(parents=True)
    (mdir / ".pulled").touch()
    with pytest.raises(BackendError, match="--device mps"):
        prepare_coreml(
            "depth-anything", get_model_info("depth-anything"), oe_home / "models"
        )


def test_prepare_coreml_needs_macos(oe_home, monkeypatch):
    from openeye_ai.registry import get_model_info
    from openeye_ai.utils.accel import BackendError, prepare_coreml

    monkeypatch.setattr("platform.system", lambda: "Linux")
    with pytest.raises(BackendError, match="macOS"):
        prepare_coreml("yolov8", get_model_info("yolov8"), oe_home / "models")


def test_prepare_coreml_onnx_sets_backend(oe_home, monkeypatch, clean_env):
    from openeye_ai.utils import accel

    monkeypatch.setattr("platform.system", lambda: "Darwin")
    monkeypatch.setattr(
        "openeye_ai.registry.get_adapter", lambda m, variant=None: "ADAPTER"
    )
    info = {
        "name": "x",
        "task": "detection",
        "adapter": "onnx_yolo",
        "filename": "m.onnx",
    }
    mdir = oe_home / "models" / "x"
    mdir.mkdir(parents=True)
    (mdir / ".pulled").touch()
    out_info, out_dir, adapter = accel.prepare_coreml("x", info, oe_home / "models")
    assert out_dir == mdir and adapter == "ADAPTER"
    assert clean_env["OPENEYE_BACKEND"] == "coreml"


def test_prepare_coreml_ultralytics_exports_once(oe_home, monkeypatch):
    from openeye_ai.registry import get_model_info
    from openeye_ai.utils import accel

    monkeypatch.setattr("platform.system", lambda: "Darwin")
    mdir = oe_home / "models" / "yolov8"
    mdir.mkdir(parents=True)
    (mdir / ".pulled").touch()
    (mdir / "yolov8n.pt").write_bytes(b"pt")
    calls = []

    def fake_export(weights, variant_dir, imgsz=None):
        calls.append((weights.name, imgsz))
        variant_dir.mkdir(parents=True)
        (variant_dir / "yolov8n.mlpackage").mkdir()
        (variant_dir / ".pulled").touch()
        return variant_dir

    monkeypatch.setattr(accel, "export_coreml", fake_export)
    info, vdir, adapter = accel.prepare_coreml(
        "yolov8", get_model_info("yolov8"), oe_home / "models"
    )
    assert vdir == mdir / ".variant-coreml"
    assert info["_variant"] == "coreml"
    assert type(adapter).__module__ == "openeye_ai.adapters.ultralytics_generic"
    accel.prepare_coreml("yolov8", get_model_info("yolov8"), oe_home / "models")
    assert calls == [("yolov8n.pt", 640)]


def test_export_coreml_requires_coremltools(tmp_path, monkeypatch):
    import importlib.util

    from openeye_ai.utils import accel

    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda n, *a: None if n == "coremltools" else real(n, *a),
    )
    with pytest.raises(ImportError):
        accel.export_coreml(tmp_path / "w.pt", tmp_path / "v")


def test_run_backend_coreml_unsupported_model(oe_home, monkeypatch, tmp_path):
    from PIL import Image

    monkeypatch.setattr("platform.system", lambda: "Darwin")
    mdir = oe_home / "models" / "depth-anything"
    mdir.mkdir(parents=True)
    (mdir / ".pulled").touch()
    img = tmp_path / "i.jpg"
    Image.new("RGB", (8, 8)).save(img)
    r = runner.invoke(app, ["run", "depth-anything", str(img), "--backend", "coreml"])
    assert r.exit_code == 1
    assert "--device mps" in r.output


# ── ONNX decoders used for imported models ───────────────────────────


def _det_adapter(names=None, imgsz=(100, 100)):
    from openeye_ai.adapters.onnx_custom import DetectionAdapter

    a = DetectionAdapter()
    a._names = names or {0: "cat", 1: "dog"}
    a._imgsz = imgsz
    return a


def test_onnx_detection_decoder_anchor_head_with_nms():
    import numpy as np
    from PIL import Image

    # (1, 4+nc, N) with N anchors > channels: two overlapping cats and one dog
    preds = np.zeros((1, 6, 20), dtype=np.float32)
    preds[0, :4, 0] = [50, 50, 20, 20]
    preds[0, 4, 0] = 0.9
    preds[0, :4, 1] = [51, 51, 20, 20]
    preds[0, 4, 1] = 0.8  # suppressed by NMS
    preds[0, :4, 2] = [20, 20, 10, 10]
    preds[0, 5, 2] = 0.7
    out = _det_adapter().postprocess([preds], Image.new("RGB", (10, 10)))
    labels = [o["label"] for o in out["objects"]]
    assert labels == ["cat", "dog"]
    assert out["objects"][0]["bbox"] == {"x": 0.4, "y": 0.4, "w": 0.2, "h": 0.2}


def test_onnx_detection_decoder_nms_free_head():
    import numpy as np
    from PIL import Image

    preds = np.array(
        [[[10, 10, 30, 50, 0.95, 1], [0, 0, 5, 5, 0.1, 0]]], dtype=np.float32
    )
    out = _det_adapter().postprocess([preds], Image.new("RGB", (10, 10)))
    assert len(out["objects"]) == 1
    assert out["objects"][0]["label"] == "dog"
    assert out["objects"][0]["bbox"]["h"] == 0.4


def test_onnx_classification_decoder():
    import numpy as np
    from openeye_ai.adapters.onnx_custom import ClassificationAdapter
    from PIL import Image

    a = ClassificationAdapter()
    a._names = {0: "cat", 1: "dog", 2: "bird"}
    out = a.postprocess([np.array([[0.1, 3.0, 0.2]])], Image.new("RGB", (4, 4)))
    assert out["objects"][0]["label"] == "dog"
    assert out["objects"][0]["confidence"] > 0.8


def test_read_onnx_metadata():
    from openeye_ai.adapters.onnx_custom import read_onnx_metadata

    class Sess:
        def get_modelmeta(self):
            return types.SimpleNamespace(
                custom_metadata_map={
                    "names": "{0: 'a', 1: 'b'}",
                    "imgsz": "[320, 320]",
                    "task": "detect",
                }
            )

        def get_inputs(self):
            return [types.SimpleNamespace(shape=[1, 3, 640, 640])]

    meta = read_onnx_metadata(Sess())
    assert meta == {"names": {0: "a", 1: "b"}, "imgsz": (320, 320), "task": "detect"}


def test_ultralytics_generic_finds_weights(tmp_path):
    from openeye_ai.adapters.ultralytics_generic import find_weights

    (tmp_path / "w.mlpackage").mkdir()
    assert find_weights(tmp_path).name == "w.mlpackage"
    (tmp_path / "w.pt").write_bytes(b"")
    assert find_weights(tmp_path).name == "w.pt"
    with pytest.raises(FileNotFoundError):
        find_weights(Path(tmp_path / "empty"))
