"""Fake adapters / app builders for the serving feature tests (no weights)."""

from __future__ import annotations

import io
import threading
import time
from pathlib import Path
from typing import Any

from openeye_ai.adapters.base import ModelAdapter
from PIL import Image


class NamedAdapter(ModelAdapter):
    """Returns its own name as the detection label so tests can tell models apart."""

    def __init__(self, name: str, delay: float = 0.0):
        self.name = name
        self.delay = delay
        self.calls = 0
        self.batch_calls: list[int] = []
        self.unloaded = False
        self._lock = threading.Lock()

    def _do_load(self, model_dir: Path) -> None:
        pass

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        with self._lock:
            self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        return {
            "objects": [
                {
                    "label": self.name,
                    "confidence": 0.9,
                    "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                }
            ],
            "inference_ms": 1.0,
        }

    def predict_batch(self, images):
        self.batch_calls.append(len(images))
        return super().predict_batch(images)

    def unload(self):
        self.unloaded = True

    def pull(self, model_dir: Path) -> None:
        pass


TASKS = {"yolov8": "detection", "sam2": "segmentation", "depth-anything": "depth"}


class Loader:
    """loader(name) -> (adapter, info); records every load."""

    def __init__(self, delay: float = 0.0, fail: set[str] | None = None):
        self.loaded: list[str] = []
        self.instances: dict[str, list[NamedAdapter]] = {}
        self.delay = delay
        self.fail = fail or set()

    def __call__(self, name: str):
        if name in self.fail:
            raise RuntimeError(f"boom loading {name}")
        if self.delay:
            time.sleep(self.delay)
        a = NamedAdapter(name)
        a.load(Path("/tmp/x"))
        self.loaded.append(name)
        self.instances.setdefault(name, []).append(a)
        return a, {"name": name.upper(), "task": TASKS.get(name, "detection")}


def make_app(models=("yolov8", "sam2", "depth-anything"), loader=None, **kw):
    from openeye_ai.server.app import create_app
    from openeye_ai.server.rate_limit import limiter

    limiter.reset()
    loader = loader or Loader()
    primary = NamedAdapter(models[0])
    primary.load(Path("/tmp/x"))
    app = create_app(
        primary,
        models[0],
        {"name": models[0].upper(), "task": TASKS.get(models[0], "detection")},
        models=list(models),
        loader=loader,
        **kw,
    )
    return app, loader, primary


def jpeg(size=(8, 8), color="red") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="JPEG")
    return buf.getvalue()
