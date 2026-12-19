"""Offline mode and `openeye pack` / `openeye unpack`."""

from __future__ import annotations

import io
import json
import tarfile

import pytest
import yaml
from openeye_ai.cli import app
from typer.testing import CliRunner

from tests.model_ops.helpers import fake_onnx_file

runner = CliRunner()


# ── Offline ──────────────────────────────────────────────────────────


class _MustNotPull:
    def pull(self, model_dir):
        raise AssertionError("adapter.pull must not run in offline mode")


def test_pull_offline_env_errors_clearly(oe_home, clean_env, monkeypatch):
    clean_env["OPENEYE_OFFLINE"] = "1"
    monkeypatch.setattr(
        "openeye_ai.commands.models_pull.get_adapter",
        lambda m, variant=None: _MustNotPull(),
    )
    r = runner.invoke(app, ["pull", "yolov8"])
    assert r.exit_code == 1
    assert "Offline mode" in r.output
    assert "openeye unpack" in " ".join(r.output.split())


@pytest.mark.parametrize(
    "argv", [["--offline", "pull", "yolov8"], ["pull", "yolov8", "--offline"]]
)
def test_offline_flags(oe_home, clean_env, monkeypatch, argv):
    monkeypatch.setattr(
        "openeye_ai.commands.models_pull.get_adapter",
        lambda m, variant=None: _MustNotPull(),
    )
    r = runner.invoke(app, argv)
    assert r.exit_code == 1
    assert "Offline mode" in r.output
    assert clean_env["HF_HUB_OFFLINE"] == "1"
    assert clean_env["YOLO_OFFLINE"] == "true"


def test_offline_already_downloaded_is_fine(oe_home, clean_env):
    clean_env["OPENEYE_OFFLINE"] = "1"
    mdir = oe_home / "models" / "yolov8"
    mdir.mkdir(parents=True)
    (mdir / ".pulled").touch()
    r = runner.invoke(app, ["pull", "yolov8"])
    assert r.exit_code == 0
    assert "already downloaded" in r.output


def test_offline_blocks_hf_and_registry_update(tmp_path, clean_env):
    from openeye_ai.utils.download import download_from_hf
    from openeye_ai.utils.offline import OfflineError
    from openeye_ai.utils.registry_update import fetch_remote_registry

    clean_env["OPENEYE_OFFLINE"] = "true"
    with pytest.raises(OfflineError, match="Hugging Face"):
        download_from_hf("org/repo", tmp_path)
    with pytest.raises(OfflineError, match="registry"):
        fetch_remote_registry("https://example.invalid/models.yaml")


def test_offline_blocks_hf_import(oe_home, clean_env):
    clean_env["OPENEYE_OFFLINE"] = "1"
    r = runner.invoke(
        app, ["pull", "hf:org/repo:w.onnx", "--as", "x", "--task", "detection"]
    )
    assert r.exit_code == 1
    assert "Offline mode" in r.output


def test_offline_local_import_still_works(oe_home, clean_env, tmp_path, monkeypatch):
    clean_env["OPENEYE_OFFLINE"] = "1"
    monkeypatch.setattr(
        "openeye_ai.utils.byo.inspect_onnx", lambda p: {"task": "detection"}
    )
    src = fake_onnx_file(tmp_path / "m.onnx")
    r = runner.invoke(app, ["pull", str(src), "--as", "x"])
    assert r.exit_code == 0, r.output


# ── Bundles ──────────────────────────────────────────────────────────


def _install_fake_models(home, monkeypatch):
    """A built-in model (with an int8 variant) and an imported model."""
    ydir = home / "models" / "yolov8"
    (ydir / ".variant-quantized").mkdir(parents=True)
    (ydir / "yolov8n.pt").write_bytes(b"weights" * 100)
    (ydir / ".pulled").touch()
    (ydir / ".variant-quantized" / "yolov8n_int8.onnx").write_bytes(b"int8")
    (ydir / ".variant-quantized" / ".pulled").touch()

    monkeypatch.setattr(
        "openeye_ai.utils.byo.inspect_onnx", lambda p: {"task": "detection"}
    )
    src = fake_onnx_file(home.parent / "src" / "mine.onnx", b"my-onnx")
    r = runner.invoke(app, ["pull", str(src), "--as", "mine"])
    assert r.exit_code == 0, r.output


def _move_home(old, new, monkeypatch):
    """Point every MODELS_DIR / user catalog at a fresh 'target machine' home."""
    import importlib

    from tests.model_ops.helpers import MODELS_DIR_MODULES

    models = new / "models"
    models.mkdir(parents=True)
    for name in MODELS_DIR_MODULES:
        monkeypatch.setattr(importlib.import_module(name), "MODELS_DIR", models)
    monkeypatch.setattr("openeye_ai.config.OPENEYE_HOME", new)
    monkeypatch.setattr("openeye_ai.config.MODELS_DIR", models)
    monkeypatch.setattr(
        "openeye_ai.registry.USER_REGISTRY_PATH", new / "custom_models.yaml"
    )


def test_pack_unpack_roundtrip(oe_home, monkeypatch, tmp_path, clean_env):
    _install_fake_models(oe_home, monkeypatch)
    bundle = tmp_path / "bundle.tar"
    r = runner.invoke(app, ["pack", "yolov8", "mine", "-o", str(bundle)])
    assert r.exit_code == 0, r.output

    with tarfile.open(bundle) as tar:
        names = tar.getnames()
        manifest = json.load(tar.extractfile("manifest.json"))
    assert names[0] == "manifest.json"
    assert "models/yolov8/.variant-quantized/yolov8n_int8.onnx" in names
    assert manifest["models"]["mine"]["catalog"] == "user"
    assert manifest["models"]["yolov8"]["catalog"] == "builtin"

    target = tmp_path / "target" / ".openeye"
    _move_home(oe_home, target, monkeypatch)
    clean_env["OPENEYE_OFFLINE"] = "1"  # unpack must not need the network
    r = runner.invoke(app, ["unpack", str(bundle)])
    assert r.exit_code == 0, r.output
    assert "all files verified" in r.output

    assert (
        target / "models" / "yolov8" / "yolov8n.pt"
    ).read_bytes() == b"weights" * 100
    assert (target / "models" / "yolov8" / ".pulled").exists()
    assert (target / "models" / "mine" / "mine.onnx").read_bytes() == b"my-onnx"
    catalog = yaml.safe_load((target / "custom_models.yaml").read_text())
    assert set(catalog["models"]) == {
        "mine"
    }  # built-ins aren't copied into the catalog

    listed = json.loads(runner.invoke(app, ["list", "--json"]).output)
    status = {m["key"]: m["downloaded"] for m in listed}
    assert status["yolov8"] and status["mine"]

    again = runner.invoke(app, ["unpack", str(bundle)])
    assert again.exit_code == 1 and "--force" in again.output
    assert runner.invoke(app, ["unpack", str(bundle), "--force"]).exit_code == 0


def test_pack_no_variants_and_gzip(oe_home, monkeypatch, tmp_path):
    _install_fake_models(oe_home, monkeypatch)
    bundle = tmp_path / "b.tar.gz"
    r = runner.invoke(app, ["pack", "yolov8", "-o", str(bundle), "--no-variants"])
    assert r.exit_code == 0, r.output
    with tarfile.open(bundle, "r:gz") as tar:
        assert not any(".variant-" in n for n in tar.getnames())


def test_pack_requires_downloaded(oe_home):
    r = runner.invoke(app, ["pack", "sam2", "-o", "x.tar"])
    assert r.exit_code == 1
    assert "not downloaded" in r.output


def _rewrite_bundle(src, dst, mutate):
    """Copy a bundle, letting mutate(name, data) -> data change file contents."""
    with tarfile.open(src) as tin, tarfile.open(dst, "w") as tout:
        for m in tin.getmembers():
            data = tin.extractfile(m).read()
            data = mutate(m.name, data)
            info = tarfile.TarInfo(m.name)
            info.size = len(data)
            tout.addfile(info, io.BytesIO(data))


def test_unpack_detects_tampering(oe_home, monkeypatch, tmp_path):
    _install_fake_models(oe_home, monkeypatch)
    good = tmp_path / "good.tar"
    runner.invoke(app, ["pack", "yolov8", "-o", str(good)])
    bad = tmp_path / "bad.tar"
    _rewrite_bundle(
        good, bad, lambda n, d: b"evil" * 175 if n.endswith("yolov8n.pt") else d
    )
    target = tmp_path / "t" / ".openeye"
    _move_home(oe_home, target, monkeypatch)
    r = runner.invoke(app, ["unpack", str(bad)])
    assert r.exit_code == 1
    assert "Integrity check failed" in r.output
    assert not (target / "models" / "yolov8").exists()


@pytest.mark.parametrize(
    "evil",
    [
        "models/x/../../escape.txt",
        "/models/x/abs.txt",
        "models/x/C:\\Windows\\evil.dll",
        "models/x/..\\..\\evil.txt",
    ],
)
def test_unpack_rejects_path_traversal(oe_home, tmp_path, evil):
    manifest = {
        "format": "openeye-bundle",
        "version": 1,
        "models": {
            "x": {
                "catalog": "user",
                "entry": {},
                "files": [{"path": evil, "sha256": "0" * 64, "size": 1}],
            }
        },
    }
    bundle = tmp_path / "evil.tar"
    with tarfile.open(bundle, "w") as tar:
        data = json.dumps(manifest).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    r = runner.invoke(app, ["unpack", str(bundle)])
    assert r.exit_code == 1
    assert "Unsafe path" in r.output


def test_unpack_rejects_unlisted_and_non_files(oe_home, monkeypatch, tmp_path):
    _install_fake_models(oe_home, monkeypatch)
    good = tmp_path / "good.tar"
    runner.invoke(app, ["pack", "yolov8", "-o", str(good)])
    bad = tmp_path / "extra.tar"
    with tarfile.open(good) as tin, tarfile.open(bad, "w") as tout:
        for m in tin.getmembers():
            tout.addfile(m, tin.extractfile(m))
        link = tarfile.TarInfo("models/yolov8/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tout.addfile(link)
    r = runner.invoke(app, ["unpack", str(bad), "--force"])
    assert r.exit_code == 1
    assert "Unexpected file" in r.output
    assert (oe_home / "models" / "yolov8" / "yolov8n.pt").exists()  # untouched


def test_unpack_not_a_bundle(oe_home, tmp_path):
    junk = tmp_path / "junk.tar"
    junk.write_bytes(b"not a tar")
    r = runner.invoke(app, ["unpack", str(junk)])
    assert r.exit_code == 1
