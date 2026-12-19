"""Governance visual_redaction wired into outgoing paths (VLM, webhooks)."""

from __future__ import annotations

import asyncio
import base64
import io
import json

import numpy as np
from openeye_ai.utils import redaction as R
from PIL import Image


def _png_b64() -> str:
    rng = np.random.default_rng(1)
    img = Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _write_cfg(tmp_path, **extra):
    cfg = {"targets": ["faces"], "face_detector": "heuristic", **extra}
    p = tmp_path / "gov.yaml"
    p.write_text(
        json.dumps(
            {
                "version": "1.0",
                "name": "t",
                "policies": [
                    {"name": "blur", "type": "visual_redaction", "config": cfg}
                ],
            }
        )
    )
    return p


def test_noop_without_policy():
    b64 = _png_b64()
    assert R.active_config() is None
    assert R.redact_outgoing(b64) == b64


def test_env_config_redacts_and_local_skips(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENEYE_GOVERNANCE_CONFIG", str(_write_cfg(tmp_path)))
    b64 = _png_b64()
    assert R.redact_outgoing(b64) != b64  # no people -> fail-closed full blur
    assert R.redact_outgoing(b64, local=True) == b64


def test_is_local_url():
    assert R.is_local_url("http://localhost:11434/v1")
    assert R.is_local_url("mlx://some/model")
    assert not R.is_local_url("https://api.openai.com/v1")


def test_vlm_client_redacts_before_sending(tmp_path, monkeypatch):
    from openeye_ai.vlm import providers

    monkeypatch.setenv("OPENEYE_GOVERNANCE_CONFIG", str(_write_cfg(tmp_path)))
    sent = {}

    class Inner:
        class chat:
            class completions:
                @staticmethod
                async def create(*, messages, **kw):
                    sent["messages"] = messages
                    return "ok"

    url = "data:image/png;base64," + _png_b64()
    client = providers.RedactingChatClient(Inner, "https://api.example.com/v1")
    msgs = [
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}
    ]
    assert asyncio.run(client.chat.completions.create(model="m", messages=msgs)) == "ok"
    out_url = sent["messages"][0]["content"][0]["image_url"]["url"]
    assert out_url.startswith("data:image/png;base64,") and out_url != url
    assert msgs[0]["content"][0]["image_url"]["url"] == url  # caller's copy intact


def test_webhook_payload_redacted(tmp_path, monkeypatch):
    from openeye_ai.rules import actions
    from openeye_ai.rules.engine import Firing

    monkeypatch.setenv("OPENEYE_GOVERNANCE_CONFIG", str(_write_cfg(tmp_path)))
    posted = {}

    def fake_request(method, url, json=None, **kw):
        posted["json"] = json

        class Resp:
            status_code = 200

            def raise_for_status(self):
                return None

        return Resp()

    monkeypatch.setattr("httpx.request", fake_request)
    b64 = _png_b64()
    firing = Firing(
        rule="r",
        ts=0.0,
        count=1,
        labels=["cup"],
        zone=None,
        objects=[{"label": "cup", "snapshot": b64}],
        message="m",
    )
    res = actions.run_action({"type": "webhook", "url": "https://h.example/x"}, firing)
    assert res["ok"], res
    assert posted["json"]["objects"][0]["snapshot"] != b64


def test_server_engine_registration(tmp_path):
    from openeye_ai._backend_path import ensure_importable

    ensure_importable("governance")
    from governance.engine import GovernanceEngine

    engine = GovernanceEngine(config_path=str(_write_cfg(tmp_path, method="box")))
    R.set_active_engine(engine)
    cfg = R.active_config()
    assert cfg is not None and cfg.method == "box"


def test_govern_redact_cli(tmp_path):
    from openeye_ai.cli import app
    from typer.testing import CliRunner

    img_path = tmp_path / "in.png"
    img_path.write_bytes(base64.b64decode(_png_b64()))
    out = tmp_path / "out.png"
    res = CliRunner().invoke(
        app,
        [
            "govern",
            "redact",
            str(img_path),
            "-c",
            str(_write_cfg(tmp_path)),
            "-o",
            str(out),
        ],
    )
    assert res.exit_code == 0, res.output
    assert out.exists()
    assert out.read_bytes() != img_path.read_bytes()
