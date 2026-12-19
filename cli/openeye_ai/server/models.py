"""Multi-model serving: lazy loading, LRU eviction and hot reload.

``openeye serve yolov8,sam2,depth-anything`` serves several models from one
process. The first (primary) model is loaded at startup and pinned: the
dashboard routes (``/ws/perception``, ``/ws/agentic``, ``/vlm``...) use it via
``ServerState.adapter``. The others load on their first request.

``max_loaded`` caps how many models stay resident. When a load would exceed
it, the least recently used idle model is released. The cap is soft: a model
that is pinned or serving a request is never evicted, so the cap can be
exceeded until those requests finish (the surplus is evicted then).

Each loaded adapter lives in an ``_Instance`` with a reference count.
``acquire()`` holds a reference for the length of a request. ``reload()``
loads a fresh instance, swaps it in atomically, and releases the old one
once its in-flight requests have finished — no request is dropped.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable

from openeye_ai.server import metrics as m

logger = logging.getLogger(__name__)

# loader(name) -> (adapter already loaded, model_info)
Loader = Callable[[str], "tuple[Any, dict[str, Any]]"]


class UnknownModelError(LookupError):
    """The requested model isn't served by this server."""


class ModelLoadError(RuntimeError):
    """Loading a model failed."""


@dataclass
class _Instance:
    adapter: Any
    loaded_at: float = field(default_factory=time.time)
    refs: int = 0
    retired: bool = False


@dataclass
class _Entry:
    name: str
    info: dict[str, Any]
    pinned: bool = False
    instance: _Instance | None = None
    last_used: float = 0.0
    loads: int = 0
    requests: int = 0
    last_error: str | None = None
    _lock: asyncio.Lock | None = None

    @property
    def lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock


def release_adapter(adapter: Any) -> None:
    """Free an adapter's resources: its own unload()/close(), then GC and
    the CUDA cache when torch is in use."""
    for hook in ("unload", "close"):
        fn = getattr(adapter, hook, None)
        if callable(fn):
            try:
                fn()
            except Exception as exc:  # pragma: no cover - adapter specific
                logger.warning("%s() failed while releasing a model: %s", hook, exc)
            break
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None:
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:  # pragma: no cover
            pass


class ModelManager:
    def __init__(
        self,
        models: list[str],
        *,
        loader: Loader | None = None,
        max_loaded: int | None = None,
        infos: dict[str, dict[str, Any]] | None = None,
        on_primary_swap: Callable[[Any], None] | None = None,
        releaser: Callable[[Any], None] = release_adapter,
    ):
        if not models:
            raise ValueError("at least one model is required")
        self._loader = loader
        self.max_loaded = max_loaded if max_loaded and max_loaded > 0 else None
        self._on_primary_swap = on_primary_swap
        self._release = releaser
        self._entries: dict[str, _Entry] = {}
        infos = infos or {}
        for i, name in enumerate(models):
            self._entries[name] = _Entry(
                name=name,
                info=infos.get(name) or {"name": name, "task": "unknown"},
                pinned=(i == 0),
            )
        self.primary = models[0]

    # ── Registry of served models ──────────────────────────────────

    @property
    def names(self) -> list[str]:
        return list(self._entries)

    def is_served(self, name: str) -> bool:
        return name in self._entries

    def resolve(self, name: str | None) -> str:
        if not name:
            return self.primary
        if name not in self._entries:
            raise UnknownModelError(
                f"Model '{name}' is not served. Served: {', '.join(self._entries)}"
            )
        return name

    def info(self, name: str) -> dict[str, Any]:
        return self._entries[self.resolve(name)].info

    def add_model(self, name: str, info: dict[str, Any] | None = None) -> bool:
        if name in self._entries:
            return False
        self._entries[name] = _Entry(
            name=name, info=info or {"name": name, "task": "unknown"}
        )
        return True

    def remove_model(self, name: str) -> bool:
        entry = self._entries.get(name)
        if entry is None or entry.pinned:
            return False
        del self._entries[name]
        if entry.instance is not None:
            self._retire(entry.instance)
            entry.instance = None
            m.MODELS_LOADED.set(self.loaded_count)
        return True

    def register_loaded(
        self, name: str, adapter: Any, info: dict[str, Any] | None = None
    ) -> None:
        """Record an adapter that was loaded outside the manager (the primary
        model, loaded at startup)."""
        entry = self._entries[name]
        entry.instance = _Instance(adapter)
        entry.loads += 1
        entry.last_used = time.time()
        if info:
            entry.info = info
        m.MODELS_LOADED.set(self.loaded_count)

    @property
    def loaded_count(self) -> int:
        return sum(1 for e in self._entries.values() if e.instance is not None)

    def loaded_names(self) -> list[str]:
        return [n for n, e in self._entries.items() if e.instance is not None]

    def current_adapter(self, name: str) -> Any | None:
        entry = self._entries.get(name)
        return entry.instance.adapter if entry and entry.instance else None

    # ── Loading / eviction ─────────────────────────────────────────

    async def _load_instance(self, entry: _Entry) -> tuple[_Instance, dict]:
        if self._loader is None:
            raise ModelLoadError(f"No loader configured for model '{entry.name}'")
        t0 = time.perf_counter()
        try:
            adapter, info = await asyncio.to_thread(self._loader, entry.name)
        except Exception as exc:
            entry.last_error = str(exc)
            raise ModelLoadError(f"Failed to load model '{entry.name}': {exc}") from exc
        m.MODEL_LOAD_LATENCY.labels(model=entry.name).observe(time.perf_counter() - t0)
        m.MODEL_LOADS.labels(model=entry.name).inc()
        entry.last_error = None
        entry.loads += 1
        return _Instance(adapter), info

    async def ensure_loaded(self, name: str) -> _Entry:
        entry = self._entries[self.resolve(name)]
        if entry.instance is not None:
            return entry
        async with entry.lock:
            if entry.instance is None:
                inst, info = await self._load_instance(entry)
                if info:
                    entry.info = info
                entry.instance = inst
                entry.last_used = time.time()
                logger.info("Loaded model %s", entry.name)
                self._evict(keep=entry.name)
                m.MODELS_LOADED.set(self.loaded_count)
        return entry

    def _evict(self, keep: str | None = None) -> None:
        if self.max_loaded is None:
            return
        while self.loaded_count > self.max_loaded:
            candidates = [
                e
                for e in self._entries.values()
                if e.instance is not None
                and not e.pinned
                and e.name != keep
                and e.instance.refs == 0
            ]
            if not candidates:
                return  # soft cap: everything else is pinned or busy
            victim = min(candidates, key=lambda e: e.last_used)
            inst = victim.instance
            victim.instance = None
            logger.info(
                "Evicting model %s (LRU, max_loaded=%s)", victim.name, self.max_loaded
            )
            m.MODEL_EVICTIONS.labels(model=victim.name).inc()
            self._retire(inst)
        m.MODELS_LOADED.set(self.loaded_count)

    def _retire(self, inst: _Instance) -> None:
        inst.retired = True
        if inst.refs == 0:
            adapter, inst.adapter = inst.adapter, None
            if adapter is not None:
                self._release(adapter)

    @asynccontextmanager
    async def acquire(
        self, name: str | None = None
    ) -> AsyncIterator[tuple[Any, str, dict]]:
        """Yield ``(adapter, name, info)``, loading the model if needed and
        holding a reference so neither eviction nor reload frees it mid-use."""
        resolved = self.resolve(name)
        while True:
            entry = await self.ensure_loaded(resolved)
            inst = entry.instance
            if inst is not None:  # may be None if evicted between awaits
                break
        inst.refs += 1
        entry.last_used = time.time()
        entry.requests += 1
        try:
            yield inst.adapter, resolved, entry.info
        finally:
            inst.refs -= 1
            entry.last_used = time.time()
            if inst.retired and inst.refs == 0:
                self._retire(inst)
            elif self.max_loaded is not None and self.loaded_count > self.max_loaded:
                self._evict()

    async def unload(self, name: str) -> bool:
        entry = self._entries[self.resolve(name)]
        if entry.pinned or entry.instance is None:
            return False
        inst, entry.instance = entry.instance, None
        self._retire(inst)
        m.MODELS_LOADED.set(self.loaded_count)
        return True

    async def reload(self, name: str) -> dict[str, Any]:
        """Load a new instance, swap it in atomically, release the old one
        after its in-flight requests finish."""
        entry = self._entries[self.resolve(name)]
        async with entry.lock:
            new_inst, info = await self._load_instance(entry)
            old = entry.instance
            entry.instance = new_inst  # atomic on the event loop
            if info:
                entry.info = info
            entry.last_used = time.time()
            m.MODEL_RELOADS.labels(model=entry.name).inc()
            in_flight = old.refs if old is not None else 0
            if old is not None:
                self._retire(old)
            if entry.name == self.primary and self._on_primary_swap is not None:
                self._on_primary_swap(new_inst.adapter)
            self._evict(keep=entry.name)
            m.MODELS_LOADED.set(self.loaded_count)
        logger.info(
            "Reloaded model %s (%d in-flight on old instance)", entry.name, in_flight
        )
        return {"model": entry.name, "reloaded": True, "in_flight_on_old": in_flight}

    # ── Introspection ──────────────────────────────────────────────

    def status(self) -> list[dict[str, Any]]:
        out = []
        for e in self._entries.values():
            inst = e.instance
            out.append(
                {
                    "name": e.name,
                    "display_name": e.info.get("name", e.name),
                    "task": e.info.get("task", "unknown"),
                    "loaded": inst is not None,
                    "primary": e.pinned,
                    "in_flight": inst.refs if inst else 0,
                    "loaded_at": inst.loaded_at if inst else None,
                    "last_used": e.last_used or None,
                    "loads": e.loads,
                    "requests": e.requests,
                    "last_error": e.last_error,
                }
            )
        return out
