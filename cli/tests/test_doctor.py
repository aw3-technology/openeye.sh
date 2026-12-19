"""``openeye doctor``: individual checks and the command's output/exit code."""

from __future__ import annotations

import hashlib
import json
import socket
import sys

import httpx
import pytest
from openeye_ai.cli import app
from openeye_ai.commands import doctor as d
from typer.testing import CliRunner

runner = CliRunner()


def test_python_check_passes_on_supported_python():
    c = d.check_python()
    assert c.status == d.OK and sys.executable in c.detail


def test_python_check_fails_on_old_python(monkeypatch):
    monkeypatch.setattr(d, "MIN_PYTHON", (99, 0))
    c = d.check_python()
    assert c.status == d.FAIL and "pipx install --python" in c.fix


def test_install_cmd_matches_install_method(monkeypatch):
    monkeypatch.setattr(d.sys, "prefix", "/home/u/.local/pipx/venvs/openeye-sh")
    assert d.install_cmd(["yolo"]) == 'pipx install --force "openeye-sh[yolo]"'
    monkeypatch.setattr(d.sys, "prefix", "/home/u/.local/share/uv/tools/openeye-sh")
    assert d.install_cmd(["yolo", "mcp"]).startswith(
        'uv tool install --force "openeye-sh[yolo,mcp]"'
    )
    monkeypatch.setattr(d.sys, "prefix", "/opt/venv")
    assert "-m pip install" in d.install_cmd([])


def test_extras_warn_when_no_backend(monkeypatch):
    monkeypatch.setattr(d, "_has", lambda m: m == "mcp")
    checks = d.check_extras()
    assert checks[0].status == d.WARN and "[yolo]" in checks[0].fix


@pytest.fixture()
def models_dir(tmp_path, monkeypatch):
    from openeye_ai import config, registry

    mdir = tmp_path / "models"
    mdir.mkdir()
    monkeypatch.setattr(config, "MODELS_DIR", mdir)
    monkeypatch.setattr(registry, "MODELS_DIR", mdir, raising=False)
    weights = b"weights"
    reg = {
        "good": {
            "adapter": "yolov8",
            "filename": "w.pt",
            "checksum": {
                "algorithm": "sha256",
                "value": hashlib.sha256(weights).hexdigest(),
            },
        },
        "bad": {
            "adapter": "yolov8",
            "filename": "w.pt",
            "checksum": {"algorithm": "sha256", "value": "0" * 64},
        },
        "half": {"adapter": "yolov8", "filename": "w.pt"},
    }
    monkeypatch.setattr(registry, "load_registry", lambda: reg)
    for name in ("good", "bad"):
        (mdir / name).mkdir()
        (mdir / name / "w.pt").write_bytes(weights)
        (mdir / name / ".pulled").touch()
    (mdir / "half").mkdir()
    (mdir / "half" / "w.pt.incomplete").write_bytes(b"x")
    return mdir


def test_models_checksums_and_partial_downloads(models_dir):
    by_name = {c.name: c for c in d.check_models(verify=True)}
    assert by_name["Models"].status == d.OK
    assert by_name["Model good"].status == d.OK
    assert by_name["Model bad"].status == d.FAIL
    assert by_name["Model bad"].fix == "openeye pull bad --force"
    assert by_name["Model half"].status == d.WARN
    assert "Model good" not in {c.name for c in d.check_models(verify=False)}


def test_port_free_and_in_use(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]

        def no_server(*a, **k):
            raise httpx.ConnectError("nope")

        monkeypatch.setattr(httpx, "get", no_server)
        c = d.check_port(port)
        assert c.status == d.WARN and f"lsof -nP -iTCP:{port}" in c.fix

        monkeypatch.setattr(
            httpx,
            "get",
            lambda *a, **k: httpx.Response(
                200, json={"status": "ok", "model": "yolov8"}
            ),
        )
        c = d.check_port(port)
        assert c.status == d.OK and "yolov8" in c.detail
    assert d.check_port(port).status == d.OK


def test_api_key_offline_and_online(monkeypatch):
    monkeypatch.delenv("OPENEYE_API_KEY", raising=False)
    assert d.check_api_key(online=True).status == d.SKIP

    monkeypatch.setenv("OPENEYE_API_KEY", "oe_abcdefghijklmnop")
    calls = []
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: calls.append(a) or httpx.Response(200, json={"balance": 42}),
    )
    c = d.check_api_key(online=False)
    assert c.status == d.OK and "--online" in c.detail and calls == []
    assert "abcdef" not in c.detail  # masked

    c = d.check_api_key(online=True)
    assert c.status == d.OK and "42 credits" in c.detail
    assert calls[0][0].endswith("/v1/usage")

    monkeypatch.setattr(
        httpx, "get", lambda *a, **k: httpx.Response(401, json={"error": "bad key"})
    )
    assert d.check_api_key(online=True).status == d.FAIL


def test_mcp_wiring(tmp_path, monkeypatch):
    monkeypatch.setattr(d.Path, "home", lambda: tmp_path)
    desktop = tmp_path / "desktop.json"
    monkeypatch.setattr(d, "_claude_desktop_config", lambda: desktop)
    monkeypatch.setattr(d, "_has", lambda m: True)
    monkeypatch.setattr(
        d.shutil,
        "which",
        lambda name, path=None: f"/bin/{name}" if name == "openeye-mcp" else None,
    )

    # Nothing configured, no claude CLI.
    by_name = {c.name: c for c in d.check_mcp()}
    assert by_name["MCP package"].status == d.OK
    assert by_name["Claude Code"].status == d.SKIP
    assert by_name["Claude Desktop"].status == d.SKIP

    # Claude Code configured in a project; Desktop points at a missing binary.
    (tmp_path / ".claude.json").write_text(
        json.dumps(
            {
                "projects": {
                    "/p": {"mcpServers": {"openeye": {"command": "openeye-mcp"}}}
                }
            }
        )
    )
    desktop.write_text(
        json.dumps({"mcpServers": {"openeye": {"command": "/nope/openeye-mcp"}}})
    )
    by_name = {c.name: c for c in d.check_mcp()}
    assert by_name["Claude Code"].status == d.OK
    assert by_name["Claude Desktop"].status == d.FAIL
    assert "/bin/openeye-mcp" in by_name["Claude Desktop"].fix

    desktop.write_text("{broken")
    assert {c.name: c for c in d.check_mcp()}["Claude Desktop"].status == d.FAIL


def test_claude_cli_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(d.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(d, "_claude_desktop_config", lambda: tmp_path / "none.json")
    monkeypatch.setattr(
        d.shutil,
        "which",
        lambda name, path=None: "/bin/claude" if name == "claude" else None,
    )

    class Out:
        returncode = 0
        stdout = "openeye: openeye-mcp  - ✓ Connected\n"

    monkeypatch.setattr(d, "_run", lambda cmd, timeout=20: Out())
    assert {c.name: c for c in d.check_mcp()}["Claude Code"].status == d.OK
    Out.stdout = "other: x - ✓ Connected\n"
    c = {c.name: c for c in d.check_mcp()}["Claude Code"]
    assert c.status == d.WARN and c.fix == "claude mcp add openeye -- openeye-mcp"


def test_binary_version_mismatch(monkeypatch):
    from openeye_ai import __version__

    monkeypatch.setattr(d, "_all_on_path", lambda name: ["/a/openeye", "/b/openeye"])
    versions = {"/a/openeye": "0.0.1", "/b/openeye": __version__}
    monkeypatch.setattr(d, "_binary_version", lambda p: versions[p])
    monkeypatch.setattr(d.sys, "prefix", "/home/u/.local/pipx/venvs/openeye-sh")
    checks = {c.name: c for c in d.check_binary(online=False)}
    assert checks["openeye on PATH"].status == d.WARN
    assert "0.0.1" in checks["openeye on PATH"].detail
    assert "pipx upgrade openeye-sh" in checks["openeye on PATH"].fix
    assert checks["Duplicate installs"].status == d.SKIP  # the other copy is current

    versions["/a/openeye"] = __version__
    versions["/b/openeye"] = "0.0.1"
    checks = {c.name: c for c in d.check_binary(online=False)}
    assert checks["openeye on PATH"].status == d.OK
    assert checks["Duplicate installs"].status == d.WARN


def test_crashing_check_is_reported_not_raised(monkeypatch):
    def boom():
        raise RuntimeError("kaboom")

    monkeypatch.setattr(d, "check_python", boom)
    for name in ("check_extras", "check_accelerator", "check_mcp"):
        monkeypatch.setattr(d, name, lambda: [])
    monkeypatch.setattr(d, "check_binary", lambda online: [])
    monkeypatch.setattr(d, "check_opencv", lambda cam: [])
    monkeypatch.setattr(d, "check_models", lambda verify: [])
    monkeypatch.setattr(d, "check_port", lambda port: d.Check("Port", d.OK, ""))
    monkeypatch.setattr(d, "check_api_key", lambda online: d.Check("Key", d.SKIP, ""))
    checks = d.run_checks()
    assert checks[0].status == d.WARN and "kaboom" in checks[0].detail


def _fake_checks(monkeypatch, checks):
    monkeypatch.setattr(d, "run_checks", lambda **kw: checks)


def test_cli_json_and_exit_codes(monkeypatch):
    _fake_checks(
        monkeypatch, [d.Check("A", d.OK, "fine"), d.Check("B", d.WARN, "meh", "do x")]
    )
    res = runner.invoke(app, ["doctor", "--json"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["ok"] is True and data["summary"]["warn"] == 1
    assert data["checks"][1] == {
        "name": "B",
        "status": "warn",
        "detail": "meh",
        "fix": "do x",
    }

    _fake_checks(monkeypatch, [d.Check("C", d.FAIL, "broken", "fix it")])
    res = runner.invoke(app, ["doctor"])
    assert res.exit_code == 1
    assert "✗" in res.output and "fix it" in res.output
    res = runner.invoke(app, ["doctor", "--json"])
    assert res.exit_code == 1 and json.loads(res.output)["ok"] is False
