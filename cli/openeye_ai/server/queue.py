"""Inference queue with concurrency control and optional dynamic batching."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Hashable, TypeVar

T = TypeVar("T")

logger = logging.getLogger(__name__)


class QueueFullError(Exception):
    """Raised when the inference queue is at capacity."""


@dataclass
class _PendingBatch:
    items: list[Any] = field(default_factory=list)
    futures: list[asyncio.Future] = field(default_factory=list)
    batch_fn: Callable[[list[Any]], list[Any]] | None = None
    timer: asyncio.TimerHandle | None = None


class InferenceQueue:
    """Serializes inference requests with bounded concurrency.

    Synchronous callables run in a worker thread (``asyncio.to_thread``) so a
    long inference doesn't stall the event loop: ``/health``, WebSockets and
    stream ingest keep answering while a model runs.

    ``submit_batched`` coalesces concurrent requests that share a key (one
    model instance) into a single ``batch_fn`` call of up to ``max_batch``
    items, waiting at most ``batch_window_ms`` for the batch to fill. With
    ``max_batch <= 1`` (the default) it is a plain ``submit``.
    """

    def __init__(
        self,
        max_concurrent: int = 1,
        max_queue_size: int = 16,
        *,
        max_batch: int = 1,
        batch_window_ms: float = 5.0,
        offload_sync: bool = True,
    ):
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max_concurrent = max_concurrent
        self._max_queue_size = max_queue_size
        self._queue_size = 0
        self._active_count = 0
        self._lock = asyncio.Lock()
        self.max_batch = max(1, int(max_batch))
        self.batch_window_ms = max(0.0, float(batch_window_ms))
        self._offload_sync = offload_sync
        self._batches: dict[tuple[int, Hashable], _PendingBatch] = {}
        self.batches_run = 0
        self.items_batched = 0

    @property
    def queue_size(self) -> int:
        return self._queue_size

    @property
    def active_count(self) -> int:
        return self._active_count

    @property
    def max_queue_size(self) -> int:
        return self._max_queue_size

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    async def _call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        if asyncio.iscoroutinefunction(fn):
            return await fn(*args, **kwargs)
        if self._offload_sync:
            return await asyncio.to_thread(fn, *args, **kwargs)
        return fn(*args, **kwargs)

    async def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Submit a callable for execution with concurrency control.

        Raises QueueFullError if the queue is at capacity.
        """
        async with self._lock:
            if self._queue_size >= self._max_queue_size:
                raise QueueFullError(
                    f"Inference queue full ({self._max_queue_size} pending)"
                )
            self._queue_size += 1

        acquired = False
        try:
            await self._semaphore.acquire()
            acquired = True
            async with self._lock:
                self._queue_size -= 1
                self._active_count += 1
            try:
                return await self._call(fn, *args, **kwargs)
            finally:
                async with self._lock:
                    self._active_count -= 1
        except BaseException:
            if not acquired:
                # Only decrement queue if we never acquired the semaphore
                async with self._lock:
                    if self._queue_size > 0:
                        self._queue_size -= 1
            raise
        finally:
            if acquired:
                self._semaphore.release()

    # ── Dynamic batching ────────────────────────────────────────────

    async def submit_batched(
        self,
        key: Hashable,
        item: Any,
        batch_fn: Callable[[list[Any]], list[Any]],
        *,
        single_fn: Callable[[Any], Any] | None = None,
    ) -> Any:
        """Queue ``item`` to be processed together with others sharing ``key``.

        ``batch_fn(items) -> results`` must return one result per item, in
        order. When batching is off, ``single_fn(item)`` (or
        ``batch_fn([item])[0]``) runs through ``submit``.
        """
        if self.max_batch <= 1:
            if single_fn is not None:
                return await self.submit(single_fn, item)
            return (await self.submit(batch_fn, [item]))[0]

        loop = asyncio.get_running_loop()
        async with self._lock:
            if self._queue_size >= self._max_queue_size:
                raise QueueFullError(
                    f"Inference queue full ({self._max_queue_size} pending)"
                )
            self._queue_size += 1

        bkey = (id(loop), key)
        pending = self._batches.get(bkey)
        if pending is None:
            pending = _PendingBatch(batch_fn=batch_fn)
            self._batches[bkey] = pending
            pending.timer = loop.call_later(
                self.batch_window_ms / 1000.0, self._flush, bkey
            )
        fut: asyncio.Future = loop.create_future()
        pending.items.append(item)
        pending.futures.append(fut)
        if len(pending.items) >= self.max_batch:
            self._flush(bkey)
        return await fut

    def _flush(self, bkey: tuple[int, Hashable]) -> None:
        pending = self._batches.pop(bkey, None)
        if pending is None:
            return
        if pending.timer is not None:
            pending.timer.cancel()
        asyncio.get_running_loop().create_task(self._run_batch(pending))

    async def _run_batch(self, pending: _PendingBatch) -> None:
        n = len(pending.items)
        acquired = False
        try:
            await self._semaphore.acquire()
            acquired = True
            async with self._lock:
                self._queue_size = max(0, self._queue_size - n)
                self._active_count += 1
            try:
                t0 = time.perf_counter()
                results = await self._call(pending.batch_fn, list(pending.items))
                self._observe_batch(n, time.perf_counter() - t0)
                if not isinstance(results, list) or len(results) != n:
                    raise RuntimeError(
                        f"batch function returned {len(results) if isinstance(results, list) else type(results).__name__} results for {n} items"
                    )
                for fut, res in zip(pending.futures, results):
                    if not fut.done():
                        fut.set_result(res)
            except BaseException as exc:  # deliver the error to every waiter
                for fut in pending.futures:
                    if not fut.done():
                        fut.set_exception(exc)
                if not isinstance(exc, Exception):
                    raise
            finally:
                async with self._lock:
                    self._active_count -= 1
        finally:
            if acquired:
                self._semaphore.release()
            else:
                async with self._lock:
                    self._queue_size = max(0, self._queue_size - n)

    def _observe_batch(self, n: int, seconds: float) -> None:
        self.batches_run += 1
        self.items_batched += n
        try:
            from openeye_ai.server.metrics import BATCH_SIZE

            BATCH_SIZE.observe(n)
        except Exception:  # metrics are best effort
            pass

    def configure(
        self, *, max_batch: int | None = None, batch_window_ms: float | None = None
    ) -> None:
        """Change batching parameters live (hot reload)."""
        if max_batch is not None:
            self.max_batch = max(1, int(max_batch))
        if batch_window_ms is not None:
            self.batch_window_ms = max(0.0, float(batch_window_ms))
