"""Bring-your-own weights, `models info`, and registry checksum coverage."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from openeye_ai.cli import app
from typer.testing import CliRunner

from tests.model_ops.helpers import fake_onnx_file

runner = CliRunner()


# ── Source parsing ───────────────────────────────────────────────────


def test_parse_hf_sources():
    from openeye_ai.utils.byo import parse_source

    s = parse_source("hf:org/repo")
    assert (s.kind, s.repo, s.filename, s.revision) == ("hf", "org/repo", None, None)
    s = parse_source("hf:org/repo:weights/best.onnx")
    assert (s.repo, s.filename) == ("org/repo", "weights/best.onnx")
    s = parse_source("hf:org/repo@v2:best.pt")
    assert (s.repo, s.revision, s.filename) == ("org/repo", "v2", "best.pt")
    assert s.describe() == "hf:org/repo@v2:best.pt"


@pytest.mark.parametrize("bad", ["hf:repo-only", "hf:/x", "hf:a/b/c"])
def test_parse_bad_hf_source(bad):
    from openeye_ai.utils.byo import ImportErrorBYO, parse_source

    with pytest.raises(ImportErrorBYO):
        parse_source(bad)


def test_parse_missing_local_file(tmp_path):
    from openeye_ai.utils.byo import ImportErrorBYO, parse_source

    with pytest.raises(ImportErrorBYO, match="File not found"):
        parse_source(str(tmp_path / "nope.pt"))


def test_looks_like_source():
    from openeye_ai.utils.byo import looks_like_source

    assert looks_like_source("./best.pt")
    assert looks_like_source("model.onnx")
    assert looks_like_source("hf:org/repo")
    assert not looks_like_source("yolov8")


# ── Import via `openeye pull` ────────────────────────────────────────


def _no_onnx_inspect(monkeypatch, meta=None):
    """Replace ONNX inspection (needs onnxruntime) with canned metadata."""
    if meta is None:

        def fake(path):
            raise ImportError("onnxruntime", name="onnxruntime")

    else:

        def fake(path):
            return meta

    monkeypatch.setattr("openeye_ai.utils.byo.inspect_onnx", fake)


def test_pull_local_onnx_registers_model(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(monkeypatch)
    src = fake_onnx_file(tmp_path / "src" / "model.onnx")

    result = runner.invoke(app, ["pull", str(src), "--as", "x", "--task", "detection"])
    assert result.exit_code == 0, result.output
    assert "Imported 'x'" in result.output

    catalog = yaml.safe_load((oe_home / "custom_models.yaml").read_text())
    entry = catalog["models"]["x"]
    assert entry["task"] == "detection"
    assert entry["adapter"] == "onnx_yolo"
    assert entry["filename"] == "model.onnx"
    assert entry["source"] == {"type": "local", "path": str(src.resolve())}
    assert entry["checksum"]["value"] == hashlib.sha256(src.read_bytes()).hexdigest()
    assert (oe_home / "models" / "x" / "model.onnx").read_bytes() == src.read_bytes()
    assert (oe_home / "models" / "x" / ".pulled").exists()

    # list / pull again / info see it as an ordinary model
    listed = json.loads(runner.invoke(app, ["list", "--json"]).output)
    row = next(m for m in listed if m["key"] == "x")
    assert row["downloaded"] is True
    again = runner.invoke(app, ["pull", "x"])
    assert "already downloaded" in again.output


def test_pull_onnx_task_from_metadata_and_classes(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(
        monkeypatch,
        {"task": "classification", "classes": ["cat", "dog"], "input_size": [224, 224]},
    )
    src = fake_onnx_file(tmp_path / "cls.onnx")
    result = runner.invoke(app, ["pull", str(src), "--as", "pets"])
    assert result.exit_code == 0, result.output
    entry = yaml.safe_load((oe_home / "custom_models.yaml").read_text())["models"][
        "pets"
    ]
    assert entry["task"] == "classification"
    assert entry["adapter"] == "onnx_classify"
    assert entry["classes"] == ["cat", "dog"]
    assert entry["input_size"] == [224, 224]


def test_pull_onnx_without_task_errors(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(monkeypatch)
    src = fake_onnx_file(tmp_path / "m.onnx")
    result = runner.invoke(app, ["pull", str(src), "--as", "x"])
    assert result.exit_code == 1
    assert "--task" in result.output
    assert not (oe_home / "models" / "x").exists()
    assert not (oe_home / "custom_models.yaml").exists()


def test_pull_pt_autodetects_task(oe_home, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "openeye_ai.utils.byo.inspect_ultralytics",
        lambda p: {
            "task": "segmentation",
            "classes": ["a", "b", "c"],
            "input_size": 640,
        },
    )
    src = tmp_path / "best.pt"
    src.write_bytes(b"pt")
    result = runner.invoke(app, ["pull", str(src), "--as", "my-detector"])
    assert result.exit_code == 0, result.output
    entry = yaml.safe_load((oe_home / "custom_models.yaml").read_text())["models"][
        "my-detector"
    ]
    assert entry["task"] == "segmentation"
    assert entry["adapter"] == "ultralytics"
    assert entry["extra"] == "yolo"


def test_pull_default_name_is_file_stem(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(monkeypatch)
    src = fake_onnx_file(tmp_path / "My Model.onnx")
    result = runner.invoke(app, ["pull", str(src), "--task", "detection"])
    assert result.exit_code == 0, result.output
    assert (oe_home / "models" / "my-model" / "My Model.onnx").exists()


def test_pull_refuses_builtin_name_and_duplicates(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(monkeypatch)
    src = fake_onnx_file(tmp_path / "m.onnx")
    r = runner.invoke(app, ["pull", str(src), "--as", "yolov8", "--task", "detection"])
    assert r.exit_code == 1 and "built-in" in r.output

    assert (
        runner.invoke(
            app, ["pull", str(src), "--as", "x", "--task", "detection"]
        ).exit_code
        == 0
    )
    dup = runner.invoke(app, ["pull", str(src), "--as", "x", "--task", "detection"])
    assert dup.exit_code == 1 and "--force" in dup.output
    forced = runner.invoke(
        app, ["pull", str(src), "--as", "x", "--task", "detection", "--force"]
    )
    assert forced.exit_code == 0, forced.output


def test_pull_rejects_bad_name_and_task(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(monkeypatch)
    src = fake_onnx_file(tmp_path / "m.onnx")
    r = runner.invoke(app, ["pull", str(src), "--as", "../evil", "--task", "detection"])
    assert r.exit_code == 1 and "Invalid model name" in r.output
    r = runner.invoke(app, ["pull", str(src), "--as", "ok", "--task", "juggling"])
    assert r.exit_code == 1 and "Invalid task" in r.output


def test_as_without_file_source_errors(oe_home):
    r = runner.invoke(app, ["pull", "yolov8", "--as", "foo"])
    assert r.exit_code == 1
    assert "only apply" in r.output


def test_pull_hf_source(oe_home, monkeypatch, clean_env):
    _no_onnx_inspect(monkeypatch)
    calls = {}

    def fake_download(repo_id, filename, revision, local_dir):
        calls.update(repo=repo_id, filename=filename, revision=revision)
        p = Path(local_dir) / filename
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"hf-onnx")
        return str(p)

    import huggingface_hub

    monkeypatch.setattr(huggingface_hub, "hf_hub_download", fake_download)
    monkeypatch.setattr(
        huggingface_hub,
        "list_repo_files",
        lambda repo, revision=None: ["README.md", "w.onnx"],
    )
    r = runner.invoke(
        app, ["pull", "hf:org/repo", "--as", "hfm", "--task", "detection"]
    )
    assert r.exit_code == 0, r.output
    assert calls == {"repo": "org/repo", "filename": "w.onnx", "revision": None}
    entry = yaml.safe_load((oe_home / "custom_models.yaml").read_text())["models"][
        "hfm"
    ]
    assert entry["source"] == {"type": "hf", "repo": "org/repo", "file": "w.onnx"}


def test_pull_hf_ambiguous_repo(oe_home, monkeypatch, clean_env):
    import huggingface_hub

    monkeypatch.setattr(
        huggingface_hub,
        "list_repo_files",
        lambda repo, revision=None: ["a.onnx", "b.pt"],
    )
    r = runner.invoke(app, ["pull", "hf:org/repo", "--as", "x", "--task", "detection"])
    assert r.exit_code == 1
    assert "hf:org/repo:<file>" in r.output


def test_remove_imported_model_unregisters(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(monkeypatch)
    src = fake_onnx_file(tmp_path / "m.onnx")
    runner.invoke(app, ["pull", str(src), "--as", "x", "--task", "detection"])
    r = runner.invoke(app, ["remove", "x"], input="y\n")
    assert r.exit_code == 0, r.output
    assert not (oe_home / "models" / "x").exists()
    catalog = yaml.safe_load((oe_home / "custom_models.yaml").read_text())
    assert "x" not in catalog["models"]


def test_repull_imported_model_from_source(oe_home, tmp_path, monkeypatch):
    _no_onnx_inspect(monkeypatch)
    src = fake_onnx_file(tmp_path / "m.onnx")
    runner.invoke(app, ["pull", str(src), "--as", "x", "--task", "detection"])
    r = runner.invoke(app, ["pull", "x", "--force"])
    assert r.exit_code == 0, r.output
    assert (oe_home / "models" / "x" / "m.onnx").exists()

    src.unlink()
    r = runner.invoke(app, ["pull", "x", "--force"])
    assert r.exit_code == 1
    assert "no longer exists" in " ".join(r.output.split())


@pytest.mark.slow
def test_real_ultralytics_checkpoint_import(tmp_path):
    """End to end in a subprocess: build a tiny YOLO from yaml (no download), import it."""
    pytest.importorskip("ultralytics")
    env = dict(
        os.environ,
        HOME=str(tmp_path),
        USERPROFILE=str(tmp_path),  # Path.home() on Windows
        YOLO_CONFIG_DIR=str(tmp_path / "yolo"),
        YOLO_OFFLINE="true",
        OPENEYE_OFFLINE="1",
        MPLCONFIGDIR=str(tmp_path / "mpl"),
    )
    ckpt = tmp_path / "tiny-cls.pt"
    build = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from ultralytics import YOLO; "
            "YOLO('yolov8n-cls.yaml').save(sys.argv[1])",
            str(ckpt),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if build.returncode != 0:
        pytest.skip(f"could not build a yaml YOLO offline: {build.stderr[-300:]}")
    imp = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from openeye_ai.cli import app; app(sys.argv[1:])",
            "pull",
            str(ckpt),
            "--as",
            "tiny",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert "Imported 'tiny' (classification" in imp.stdout, imp.stdout + imp.stderr
    catalog = yaml.safe_load((tmp_path / ".openeye" / "custom_models.yaml").read_text())
    assert catalog["models"]["tiny"]["adapter"] == "ultralytics"
    assert len(catalog["models"]["tiny"]["classes"]) == 1000


# ── models info ──────────────────────────────────────────────────────


def test_models_info_builtin_json(oe_home):
    r = runner.invoke(app, ["models", "info", "yolov8", "--json"])
    assert r.exit_code == 0, r.output
    d = json.loads(r.output)
    assert d["license"] == "AGPL-3.0"
    assert d["task"] == "detection"
    assert d["input_size"] == 640
    assert d["classes"]["count"] == 80
    assert d["classes"]["sample"][:2] == ["person", "bicycle"]
    assert d["required_extra"] == "yolo"
    assert d["installed"] == {"downloaded": False, "path": None, "disk_bytes": 0}
    assert re.fullmatch(r"[0-9a-f]{64}", d["weights"]["sha256"])
    assert "quantized" in d["variants"]
    assert d["variants"]["quantized"]["quantization"] == "int8"
    assert {"supported", "detected", "recommended_device", "hints"} <= set(
        d["hardware"]
    )


def test_models_info_installed_and_text(oe_home):
    mdir = oe_home / "models" / "depth-anything"
    mdir.mkdir(parents=True)
    (mdir / "model.safetensors").write_bytes(b"x" * 2048)
    (mdir / ".pulled").touch()
    d = json.loads(
        runner.invoke(app, ["models", "info", "depth-anything", "--json"]).output
    )
    assert d["installed"]["downloaded"] is True
    assert d["installed"]["path"] == str(mdir)
    assert d["installed"]["disk_bytes"] == 2048
    assert d["classes"]["count"] is None

    text = runner.invoke(app, ["models", "info", "depth-anything"])
    assert text.exit_code == 0
    assert "Apache-2.0" in text.output


def test_models_info_unknown(oe_home):
    r = runner.invoke(app, ["models", "info", "nope"])
    assert r.exit_code == 1
    assert "Unknown model" in r.output


def test_models_info_imported_onnx_lists_derivable_variants(
    oe_home, tmp_path, monkeypatch
):
    _no_onnx_inspect(monkeypatch, {"task": None, "classes": ["a"], "input_size": None})
    src = fake_onnx_file(tmp_path / "m.onnx")
    runner.invoke(app, ["pull", str(src), "--as", "x", "--task", "detection"])
    d = json.loads(runner.invoke(app, ["models", "info", "x", "--json"]).output)
    assert d["catalog"] == "user"
    assert d["license"] == "user-provided"
    assert d["source"]["type"] == "local"
    assert set(d["variants"]) == {"fp16", "int8"}
    assert all(
        v["built_locally"] and not v["downloaded"] for v in d["variants"].values()
    )


# ── Registry checksums ───────────────────────────────────────────────


def test_every_hf_weight_has_a_sha256():
    """Every built-in weight we download from Hugging Face carries a sha256.

    RF-DETR and RapidOCR are the documented exceptions: their packages fetch
    or bundle their own weights, so `pull` downloads nothing to verify.
    """
    import openeye_ai

    path = Path(openeye_ai.__file__).parent / "models.yaml"
    models = yaml.safe_load(path.read_text())["models"]
    unverifiable = {"rfdetr", "rapidocr"}
    for key, info in models.items():
        if key in unverifiable or not info.get("hf_repo") or not info.get("filename"):
            continue
        if info.get("adapter") in {"rfdetr"}:
            continue
        cs = info.get("checksum")
        assert cs, f"{key} has no checksum"
        assert cs["algorithm"] == "sha256"
        assert re.fullmatch(r"[0-9a-f]{64}", cs["value"]), key


def test_pull_checksum_mismatch_is_clear(oe_home, monkeypatch, patch_disk_space):
    from conftest import StubAdapter

    class Writes(StubAdapter):
        def pull(self, model_dir):
            model_dir.mkdir(parents=True, exist_ok=True)
            (model_dir / "model.safetensors").write_bytes(b"tampered")

    monkeypatch.setattr(
        "openeye_ai.commands.models_pull.get_adapter", lambda m, variant=None: Writes()
    )
    r = runner.invoke(app, ["pull", "depth-anything"])
    assert r.exit_code == 1
    assert "Checksum verification failed" in r.output
    assert "openeye pull depth-anything --force" in " ".join(r.output.split())
    assert not (oe_home / "models" / "depth-anything" / ".pulled").exists()
