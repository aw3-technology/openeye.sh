"""Smoke-test the openeye-sh release installed from PyPI (not this checkout).

Run from a directory outside the repo, in a fresh venv:
    pip install "openeye-sh[mcp]" httpx
    python -I scripts/smoke_published_cli.py

`openeye serve` users get whatever versions of FastAPI, Starlette and
OpenTelemetry PyPI resolves today, so a new upstream release can break every
request without any commit here (opentelemetry-api 1.46.0 did on 2026-12-04).
This builds the real server app with a stand-in model and checks that requests
succeed. Exits non-zero on failure.
"""

from __future__ import annotations

import importlib
import io
import sys
from pathlib import Path
from typing import Any

import openeye_ai
from openeye_ai.adapters.base import ModelAdapter
from openeye_ai.server.app import create_app
from PIL import Image
from starlette.testclient import TestClient

if "site-packages" not in (openeye_ai.__file__ or ""):
    sys.exit(f"openeye_ai was imported from {openeye_ai.__file__}, not an installed release")


class _StandInAdapter(ModelAdapter):
    def _do_load(self, model_dir: Path) -> None:
        pass

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        return {
            "objects": [{"label": "person", "confidence": 0.9, "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}}],
            "inference_ms": 1.0,
        }

    def pull(self, model_dir: Path) -> None:
        pass


def main() -> None:
    print(f"openeye-sh {openeye_ai.__version__} from {Path(openeye_ai.__file__).parent}")
    adapter = _StandInAdapter()
    adapter.load(Path("."))
    client = TestClient(create_app(adapter, "smoke", {"name": "Smoke", "task": "detection"}))

    health = client.get("/health")
    assert health.status_code == 200, f"/health {health.status_code}: {health.text[:300]}"

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, format="JPEG")
    pred = client.post("/predict", files={"file": ("x.jpg", buf.getvalue(), "image/jpeg")})
    assert pred.status_code == 200, f"/predict {pred.status_code}: {pred.text[:300]}"
    assert pred.json()["objects"][0]["label"] == "person", pred.text[:300]

    importlib.import_module("openeye_ai.mcp.server")  # the MCP extra must import too

    print("ok: /health, /predict, MCP server import")


if __name__ == "__main__":
    main()
