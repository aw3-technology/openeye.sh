"""Dynamic batching in InferenceQueue + predict_batch (feature 24)."""

from __future__ import annotations

import asyncio
import threading

import pytest
from openeye_ai.server.queue import InferenceQueue, QueueFullError
from PIL import Image
from serving_helpers import NamedAdapter, make_app


@pytest.mark.asyncio
async def test_batching_off_by_default_uses_single_fn():
    q = InferenceQueue()
    calls = []
    res = await q.submit_batched(
        "k",
        3,
        lambda items: calls.append(items) or [i * 2 for i in items],
        single_fn=lambda x: x + 100,
    )
    assert res == 103
    assert calls == []


@pytest.mark.asyncio
async def test_coalesces_concurrent_requests_up_to_max_batch():
    q = InferenceQueue(max_batch=4, batch_window_ms=50)
    batches = []

    def batch_fn(items):
        batches.append(list(items))
        return [i * 10 for i in items]

    results = await asyncio.gather(
        *(q.submit_batched("m", i, batch_fn) for i in range(6))
    )
    assert results == [i * 10 for i in range(6)]
    assert sorted(len(b) for b in batches) == [2, 4]  # full batch flushes early
    assert q.batches_run == 2 and q.items_batched == 6
    assert q.queue_size == 0 and q.active_count == 0


@pytest.mark.asyncio
async def test_window_flushes_partial_batch():
    q = InferenceQueue(max_batch=8, batch_window_ms=10)
    batches = []
    res = await q.submit_batched("m", 1, lambda items: batches.append(items) or items)
    assert res == 1
    assert batches == [[1]]


@pytest.mark.asyncio
async def test_different_keys_not_mixed():
    q = InferenceQueue(max_batch=8, batch_window_ms=20)
    seen = []

    def fn(items):
        seen.append(list(items))
        return items

    await asyncio.gather(
        q.submit_batched("a", "a1", fn),
        q.submit_batched("b", "b1", fn),
        q.submit_batched("a", "a2", fn),
    )
    assert sorted(map(sorted, seen)) == [["a1", "a2"], ["b1"]]


@pytest.mark.asyncio
async def test_batch_error_reaches_every_waiter_and_queue_recovers():
    q = InferenceQueue(max_batch=2, batch_window_ms=20)

    def boom(items):
        raise RuntimeError("bad batch")

    results = await asyncio.gather(
        q.submit_batched("m", 1, boom),
        q.submit_batched("m", 2, boom),
        return_exceptions=True,
    )
    assert all(isinstance(r, RuntimeError) for r in results)
    assert await q.submit_batched("m", 5, lambda items: items) == 5
    assert q.queue_size == 0 and q.active_count == 0


@pytest.mark.asyncio
async def test_wrong_result_count_is_an_error():
    q = InferenceQueue(max_batch=2, batch_window_ms=1)
    with pytest.raises(RuntimeError, match="results for 1 items"):
        await q.submit_batched("m", 1, lambda items: [])


@pytest.mark.asyncio
async def test_batched_queue_full():
    q = InferenceQueue(max_batch=8, batch_window_ms=200, max_queue_size=2)
    t1 = asyncio.create_task(q.submit_batched("m", 1, lambda i: i))
    t2 = asyncio.create_task(q.submit_batched("m", 2, lambda i: i))
    await asyncio.sleep(0.01)
    with pytest.raises(QueueFullError):
        await q.submit_batched("m", 3, lambda i: i)
    assert await asyncio.gather(t1, t2) == [1, 2]


@pytest.mark.asyncio
async def test_sync_work_runs_off_the_event_loop():
    q = InferenceQueue()
    main = threading.get_ident()
    tid = await q.submit(threading.get_ident)
    assert tid != main


def test_adapter_predict_batch_default_loops():
    a = NamedAdapter("m")
    a.load(None)
    out = a.predict_batch([Image.new("RGB", (2, 2))] * 3)
    assert len(out) == 3 and a.calls == 3


@pytest.mark.asyncio
async def test_server_batches_concurrent_predicts():
    from openeye_ai.server.inference import predict_image

    app, _, primary = make_app(models=("yolov8",), max_batch=8, batch_window_ms=30)
    state = app.state.server
    img = Image.new("RGB", (4, 4))
    results = await asyncio.gather(*(predict_image(state, img) for _ in range(5)))
    assert all(r[1] == "yolov8" for r in results)
    assert primary.batch_calls == [5]


@pytest.mark.asyncio
async def test_prompt_requests_bypass_batching():
    from openeye_ai.server.inference import predict_image

    app, _, primary = make_app(models=("yolov8",), max_batch=8, batch_window_ms=5)
    primary.predict_with_prompt = lambda img, p: {
        "objects": [],
        "inference_ms": 0.0,
        "p": p,
    }
    data, _, _ = await predict_image(
        app.state.server, Image.new("RGB", (4, 4)), prompt="cat"
    )
    assert data["p"] == "cat"
    assert primary.batch_calls == []


@pytest.mark.asyncio
async def test_batching_falls_back_for_adapters_without_predict_batch():
    from openeye_ai.server.inference import batch_predict

    class Plain:
        def predict(self, img):
            return {"objects": [], "inference_ms": 0.0}

    assert len(batch_predict(Plain(), [1, 2])) == 2
