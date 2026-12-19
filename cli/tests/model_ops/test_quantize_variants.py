"""fp16 / int8 variants of ONNX models."""

from __future__ import annotations

import json

import pytest
import yaml
from openeye_ai.cli import app
from typer.testing import CliRunner

from tests.model_ops.helpers import fake_onnx_file

runner = CliRunner()


def _import_onnx(oe_home, tmp_path, monkeypatch, src=None):
    monkeypatch.setattr(
        "openeye_ai.utils.byo.inspect_onnx", lambda p: {"task": "detection"}
    )
    src = src or fake_onnx_file(tmp_path / "m.onnx")
    r = runner.invoke(app, ["pull", str(src), "--as", "x"])
    assert r.exit_code == 0, r.output


def test_derived_variant_info_is_synthesized(oe_home, tmp_path, monkeypatch):
    from openeye_ai.registry import get_variant_info

    _import_onnx(oe_home, tmp_path, monkeypatch)
    info = get_variant_info("x", "int8")
    assert info["derive"] == "int8"
    assert info["_variant"] == "int8"
    assert "checksum" not in info and "source" not in info


def test_derived_variants_only_for_onnx(oe_home):
    from openeye_ai.registry import get_variant_info

    with pytest.raises(KeyError, match="quantized"):
        get_variant_info("yolov8", "int8")


def test_pull_variant_without_quantize_deps(oe_home, tmp_path, monkeypatch):
    _import_onnx(oe_home, tmp_path, monkeypatch)

    def missing(*a, **k):
        raise ImportError("onnx", name="onnx")

    monkeypatch.setattr("openeye_ai.utils.quantize.convert_onnx", missing)
    r = runner.invoke(app, ["pull", "x", "--variant", "fp16"])
    assert r.exit_code == 1
    assert "openeye-sh" in r.output and "quantize" in r.output


def test_pull_variant_records_metadata(oe_home, tmp_path, monkeypatch):
    """Conversion stubbed: checks caching layout and catalog/variant.json records."""
    _import_onnx(oe_home, tmp_path, monkeypatch)
    monkeypatch.setattr(
        "openeye_ai.utils.quantize.convert_onnx",
        lambda src, dest, variant: dest.write_bytes(b"q-" + variant.encode()),
    )
    r = runner.invoke(app, ["pull", "x", "--variant", "int8"])
    assert r.exit_code == 0, r.output

    vdir = oe_home / "models" / "x" / ".variant-int8"
    assert (vdir / "m_int8.onnx").read_bytes() == b"q-int8"
    assert (vdir / ".pulled").exists()
    meta = json.loads((vdir / "variant.json").read_text())
    assert meta["derived_from"] == "m.onnx" and meta["quantization"] == "int8"

    entry = yaml.safe_load((oe_home / "custom_models.yaml").read_text())["models"]["x"]
    v = entry["variants"]["int8"]
    assert v["filename"] == "m_int8.onnx" and v["derive"] == "int8"
    assert v["checksum"]["value"] == meta["sha256"]

    listed = json.loads(runner.invoke(app, ["list", "--json"]).output)
    row = next(m for m in listed if m["key"] == "x")
    assert row["variants"]["int8"]["downloaded"] is True

    # Already built -> no-op
    assert (
        "already downloaded"
        in runner.invoke(app, ["pull", "x", "--variant", "int8"]).output
    )


def test_run_builds_variant_on_demand(oe_home, tmp_path, monkeypatch):
    import sys

    from conftest import StubAdapter
    from PIL import Image

    _import_onnx(oe_home, tmp_path, monkeypatch)
    monkeypatch.setattr(
        "openeye_ai.utils.quantize.convert_onnx",
        lambda src, dest, variant: dest.write_bytes(b"q"),
    )
    run_mod = sys.modules["openeye_ai.commands.inference.run"]
    monkeypatch.setattr(run_mod, "get_adapter", lambda m, variant=None: StubAdapter())
    img = tmp_path / "i.jpg"
    Image.new("RGB", (8, 8)).save(img)
    r = runner.invoke(app, ["run", "x", str(img), "--variant", "fp16"])
    assert r.exit_code == 0, r.output
    assert (oe_home / "models" / "x" / ".variant-fp16" / "m_fp16.onnx").exists()
    # stdout's last line is still the JSON result
    assert json.loads(r.stdout.strip().splitlines()[-1])["model"] == "x"


# ── Real conversion (needs the quantize extra) ───────────────────────


def _tiny_onnx(path):
    onnx = pytest.importorskip("onnx")
    import numpy as np
    from onnx import TensorProto, helper, numpy_helper

    w = numpy_helper.from_array(
        np.random.default_rng(0).standard_normal((64, 64)).astype(np.float32), "W"
    )
    b = numpy_helper.from_array(np.zeros(64, dtype=np.float32), "B")
    graph = helper.make_graph(
        [
            helper.make_node("MatMul", ["X", "W"], ["H"]),
            helper.make_node("Add", ["H", "B"], ["Y"]),
        ],
        "tiny",
        [helper.make_tensor_value_info("X", TensorProto.FLOAT, [1, 64])],
        [helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 64])],
        initializer=[w, b],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    onnx.save(model, str(path))
    return path


@pytest.mark.parametrize("variant", ["int8", "fp16"])
def test_real_quantization(tmp_path, variant):
    pytest.importorskip("onnxruntime.quantization")
    import numpy as np
    import onnxruntime as ort
    from openeye_ai.utils.quantize import derive_variant

    base = tmp_path / "base"
    base.mkdir()
    src = _tiny_onnx(base / "tiny.onnx")
    meta = derive_variant(base, base / f".variant-{variant}", variant)
    out = base / f".variant-{variant}" / meta["filename"]
    assert out.stat().st_size < src.stat().st_size

    x = np.ones((1, 64), dtype=np.float32)  # fp16 keeps float32 I/O
    ref = ort.InferenceSession(str(src)).run(None, {"X": x})[0]
    got = ort.InferenceSession(str(out)).run(None, {"X": x})[0]
    assert np.allclose(ref, got, atol=0.5)
