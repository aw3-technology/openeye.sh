"""Stream ingest: run inference continuously on RTSP / HTTP / HLS / camera
sources and broadcast results to WebSocket subscribers.

``openeye serve yolov8 --source rtsp://cam/stream`` or ``POST /streams``.
A reader thread pulls frames with OpenCV's VideoCapture and reconnects with
exponential backoff when the source drops. Inference always takes the
newest frame (older ones are dropped), throttled to ``max_fps``, through the
shared inference path, so streams, ``/predict`` and jobs share the model.

Results go to WebSocket clients that subscribed: ``/ws/streams`` (all
streams, or ``?stream=<id>``), or the existing ``/ws`` with
``?subscribe=streams`` / ``?subscribe=<id>,<id>`` or a
``{"action": "subscribe", "streams": [...]}`` message. Plain ``/ws`` clients
(the dashboard's webcam view) don't receive them.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openeye_ai.server import metrics as m
from openeye_ai.server.inference import build_result, predict_image
from openeye_ai.server.queue import QueueFullError

logger = logging.getLogger(__name__)

CaptureFactory = Callable[[Any], Any]


def parse_source(source: str | int) -> str | int:
    """``"0"`` -> camera index 0; anything else is a URL or file path."""
    if isinstance(source, int):
        return source
    s = str(source).strip()
    if s.isdigit():
        return int(s)
    return s


def _is_file(source: str | int) -> bool:
    if not isinstance(source, str) or "://" in source:
        return False
    try:
        return Path(source).is_file()
    except (OSError, ValueError):  # e.g. invalid characters on Windows
        return False


def default_capture_factory(source: str | int) -> Any:
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError(
            "Stream ingest needs OpenCV: pip install 'openeye-sh[camera]'"
        ) from exc
    cap = cv2.VideoCapture(source)
    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # keep latency low on live sources
    except Exception:
        pass
    return cap


def _to_pil(frame: Any):
    from PIL import Image

    if isinstance(frame, Image.Image):
        return frame.convert("RGB")
    import numpy as np

    arr = np.asarray(frame)
    if arr.ndim == 3 and arr.shape[2] == 3:
        arr = np.ascontiguousarray(arr[:, :, ::-1])  # OpenCV BGR -> RGB
    return Image.fromarray(arr)


class StreamHub:
    """WebSocket subscribers for stream results."""

    def __init__(self) -> None:
        self._subs: dict[Any, set[str] | None] = {}

    def subscribe(self, ws: Any, streams: set[str] | None = None) -> None:
        """``streams=None`` means every stream."""
        self._subs[ws] = streams

    def unsubscribe(self, ws: Any) -> None:
        self._subs.pop(ws, None)

    @property
    def count(self) -> int:
        return len(self._subs)

    async def broadcast(self, stream_id: str, message: dict[str, Any]) -> None:
        targets = [
            ws for ws, f in list(self._subs.items()) if f is None or stream_id in f
        ]
        if not targets:
            return

        async def _send(ws):
            try:
                await asyncio.wait_for(ws.send_json(message), timeout=2.0)
            except Exception:
                self.unsubscribe(ws)

        await asyncio.gather(*(_send(ws) for ws in targets))


@dataclass
class Stream:
    id: str
    source: str | int
    model: str
    max_fps: float
    status: str = "starting"
    created_at: float = field(default_factory=time.time)
    frames_read: int = 0
    frames_processed: int = 0
    frames_dropped: int = 0
    reconnects: int = 0
    last_error: str | None = None
    last_result_at: float | None = None
    last_result: dict[str, Any] | None = None
    # internals
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _frame_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _latest: Any = field(default=None, repr=False)
    _seq: int = 0
    _thread: threading.Thread | None = field(default=None, repr=False)
    _task: asyncio.Task | None = field(default=None, repr=False)
    _event: asyncio.Event | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": _redact(self.source),
            "model": self.model,
            "max_fps": self.max_fps,
            "status": self.status,
            "created_at": self.created_at,
            "frames_read": self.frames_read,
            "frames_processed": self.frames_processed,
            "frames_dropped": self.frames_dropped,
            "reconnects": self.reconnects,
            "last_error": self.last_error,
            "last_result_at": self.last_result_at,
        }


def _redact(source: str | int) -> str | int:
    """Hide credentials in rtsp://user:pass@host URLs."""
    if isinstance(source, str) and "@" in source and "://" in source:
        scheme, rest = source.split("://", 1)
        creds, _, host = rest.rpartition("@")
        if creds:
            return f"{scheme}://***@{host}"
    return source


class StreamManager:
    def __init__(
        self,
        state: Any,
        *,
        capture_factory: CaptureFactory | None = None,
        default_fps: float = 5.0,
        backoff_initial_s: float = 0.5,
        backoff_max_s: float = 30.0,
        max_streams: int = 16,
    ):
        self.state = state
        self.hub = StreamHub()
        self._factory = capture_factory or default_capture_factory
        self.default_fps = default_fps
        self.backoff_initial_s = backoff_initial_s
        self.backoff_max_s = backoff_max_s
        self.max_streams = max_streams
        self._streams: dict[str, Stream] = {}

    def list(self) -> list[Stream]:
        return list(self._streams.values())

    def get(self, stream_id: str) -> Stream | None:
        return self._streams.get(stream_id)

    async def add(
        self,
        source: str | int,
        *,
        model: str | None = None,
        max_fps: float | None = None,
        stream_id: str | None = None,
    ) -> Stream:
        name = self.state.models.resolve(model)  # UnknownModelError -> 404
        if len(self._streams) >= self.max_streams:
            raise ValueError(f"Too many streams (max {self.max_streams})")
        sid = stream_id or uuid.uuid4().hex[:12]
        if sid in self._streams:
            raise ValueError(f"Stream '{sid}' already exists")
        fps = float(max_fps) if max_fps else self.default_fps
        if fps <= 0:
            raise ValueError("max_fps must be > 0")
        stream = Stream(id=sid, source=parse_source(source), model=name, max_fps=fps)
        loop = asyncio.get_running_loop()
        stream._event = asyncio.Event()
        stream._thread = threading.Thread(
            target=self._reader,
            args=(stream, loop),
            name=f"openeye-stream-{sid}",
            daemon=True,
        )
        self._streams[sid] = stream
        stream._thread.start()
        stream._task = loop.create_task(self._infer_loop(stream))
        m.STREAMS_ACTIVE.set(len(self._streams))
        return stream

    async def remove(self, stream_id: str) -> bool:
        stream = self._streams.pop(stream_id, None)
        if stream is None:
            return False
        await self._stop(stream)
        m.STREAMS_ACTIVE.set(len(self._streams))
        return True

    async def shutdown(self) -> None:
        for sid in list(self._streams):
            await self.remove(sid)

    async def _stop(self, stream: Stream) -> None:
        stream._stop.set()
        stream.status = "stopped"
        if stream._task is not None:
            stream._task.cancel()
            await asyncio.gather(stream._task, return_exceptions=True)
        if stream._thread is not None:
            await asyncio.to_thread(stream._thread.join, 5.0)

    # ── Reader thread ──────────────────────────────────────────────

    def _reader(self, stream: Stream, loop: asyncio.AbstractEventLoop) -> None:
        backoff = self.backoff_initial_s
        is_file = _is_file(stream.source)
        while not stream._stop.is_set():
            cap = None
            try:
                cap = self._factory(stream.source)
                opened = cap is not None and cap.isOpened()
            except Exception as exc:
                opened = False
                stream.last_error = str(exc)
            if not opened:
                if cap is not None:
                    _safe_release(cap)
                stream.last_error = stream.last_error or "Cannot open source"
                if not self._wait_reconnect(stream, backoff):
                    break
                backoff = min(backoff * 2, self.backoff_max_s)
                continue

            stream.status = "running"
            stream.last_error = None
            backoff = self.backoff_initial_s
            frame_interval = 0.0
            if is_file:  # don't race through a file faster than real time
                try:
                    import cv2

                    fps = cap.get(cv2.CAP_PROP_FPS) or 0
                    frame_interval = 1.0 / fps if fps > 0 else 0.0
                except Exception:
                    pass
            try:
                while not stream._stop.is_set():
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        break
                    with stream._frame_lock:
                        if stream._latest is not None:
                            stream.frames_dropped += 1
                        stream._latest = frame
                        stream._seq += 1
                    stream.frames_read += 1
                    try:
                        loop.call_soon_threadsafe(stream._event.set)
                    except RuntimeError:  # loop closed
                        stream._stop.set()
                        break
                    if frame_interval:
                        stream._stop.wait(frame_interval)
            except Exception as exc:
                stream.last_error = str(exc)
            finally:
                _safe_release(cap)

            if stream._stop.is_set():
                break
            if is_file:
                stream.status = "ended"
                break
            stream.last_error = stream.last_error or "Source stopped delivering frames"
            if not self._wait_reconnect(stream, backoff):
                break
            backoff = min(backoff * 2, self.backoff_max_s)

    def _wait_reconnect(self, stream: Stream, backoff: float) -> bool:
        stream.status = "reconnecting"
        stream.reconnects += 1
        m.STREAM_RECONNECTS.labels(stream=stream.id).inc()
        logger.info(
            "Stream %s: reconnecting in %.1fs (%s)",
            stream.id,
            backoff,
            stream.last_error,
        )
        return not stream._stop.wait(backoff)

    # ── Inference loop ─────────────────────────────────────────────

    async def _infer_loop(self, stream: Stream) -> None:
        min_interval = 1.0 / stream.max_fps
        last = 0.0
        while not stream._stop.is_set():
            await stream._event.wait()
            stream._event.clear()
            wait = min_interval - (time.monotonic() - last)
            if wait > 0:
                await asyncio.sleep(wait)
            with stream._frame_lock:
                frame, seq = stream._latest, stream._seq
                stream._latest = None
            if frame is None:
                continue
            last = time.monotonic()
            try:
                img = await asyncio.to_thread(_to_pil, frame)
                data, name, info = await predict_image(
                    self.state, img, model=stream.model
                )
            except QueueFullError:
                stream.frames_dropped += 1
                continue
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                stream.last_error = f"Inference failed: {exc}"
                logger.warning("Stream %s inference failed: %s", stream.id, exc)
                continue
            w, h = img.size
            result = build_result(
                data, name, info, w, h, f"stream:{stream.id}"
            ).model_dump()
            stream.frames_processed += 1
            stream.last_result_at = time.time()
            stream.last_result = result
            m.STREAM_FRAMES.labels(stream=stream.id).inc()
            await self.hub.broadcast(
                stream.id,
                {
                    "type": "stream_result",
                    "stream_id": stream.id,
                    "frame": seq,
                    **result,
                },
            )


def _safe_release(cap: Any) -> None:
    try:
        cap.release()
    except Exception:
        pass
