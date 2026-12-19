"""Shared inference path: model selection, batching, latency metrics.

REST (/predict, /v1/*), WebSocket (/ws), async jobs, stream ingest and gRPC
all call ``predict_image`` so they get the same model routing, dynamic
batching and hot-reload safety.
"""

from __future__ import annotations

import time
from typing import Any

from PIL import Image

from openeye_ai.schema import ImageInfo, PredictionResult
from openeye_ai.server.metrics import INFERENCE_LATENCY
from openeye_ai.server.models import ModelLoadError, UnknownModelError

__all__ = [
    "ModelLoadError",
    "UnknownModelError",
    "batch_predict",
    "predict_image",
    "build_result",
]


def batch_predict(adapter: Any, images: list[Image.Image]) -> list[dict[str, Any]]:
    """Run a batch through ``adapter.predict_batch`` when it has one, else loop."""
    fn = getattr(adapter, "predict_batch", None)
    if callable(fn):
        results = fn(images)
        return list(results)
    return [adapter.predict(img) for img in images]


async def predict_image(
    state: Any,
    img: Image.Image,
    *,
    model: str | None = None,
    prompt: str | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Run one image through ``model`` (default: the primary model).

    Returns ``(result_data, model_name, model_info)``. Raises
    ``UnknownModelError``, ``ModelLoadError``, ``QueueFullError`` or whatever
    the adapter raises.
    """
    async with state.models.acquire(model) as (adapter, name, info):
        if prompt and hasattr(adapter, "predict_with_prompt"):

            def run_prompt():
                t0 = time.time()
                data = adapter.predict_with_prompt(img, prompt)
                INFERENCE_LATENCY.labels(model=name).observe(time.time() - t0)
                return data

            data = await state.inference_queue.submit(run_prompt)
        else:

            def run_single(image):
                t0 = time.time()
                data = adapter.predict(image)
                INFERENCE_LATENCY.labels(model=name).observe(time.time() - t0)
                return data

            def run_batch(images):
                t0 = time.time()
                results = batch_predict(adapter, images)
                elapsed = time.time() - t0
                for _ in images:
                    INFERENCE_LATENCY.labels(model=name).observe(elapsed)
                return results

            data = await state.inference_queue.submit_batched(
                (name, id(adapter)), img, run_batch, single_fn=run_single
            )
    return data, name, info


def build_result(
    data: dict[str, Any],
    name: str,
    info: dict[str, Any],
    width: int,
    height: int,
    source: str,
) -> PredictionResult:
    return PredictionResult(
        model=name,
        task=info.get("task", "unknown"),
        image=ImageInfo(width=width, height=height, source=source),
        **data,
    )
