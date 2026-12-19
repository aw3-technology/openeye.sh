"""Async inference jobs: ``POST /jobs`` -> id, ``GET /jobs/{id}``, webhooks.

Jobs run in-process. At most ``max_concurrent`` run at once and at most
``max_pending`` may be queued or running; inference itself goes through the
shared InferenceQueue, so jobs share the model fairly with ``/predict``.

Inputs are images or videos, uploaded or fetched from public URLs (private
addresses are refused, as for ``/v1`` ``image_url``). Videos are decoded
with OpenCV (``pip install 'openeye-sh[camera]'``), every ``frame_stride``-th
frame up to ``max_frames``.

When a job finishes and has a ``webhook_url``, the job JSON is POSTed there.
With ``--webhook-secret`` the request carries::

    X-OpenEye-Timestamp: <unix seconds>
    X-OpenEye-Signature: sha256=<hex HMAC-SHA256(secret, "<timestamp>.<body>")>

Receivers should recompute the HMAC over the raw body and reject stale
timestamps. Delivery is retried (3 attempts, exponential backoff).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import logging
import tempfile
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path, PurePath, PurePosixPath
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

from PIL import Image

from openeye_ai.server import metrics as m
from openeye_ai.server.inference import predict_image
from openeye_ai.server.queue import QueueFullError

logger = logging.getLogger(__name__)

VIDEO_EXTS = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".mpg", ".mpeg")
DEFAULT_MAX_FETCH_BYTES = 200 * 1024 * 1024
TERMINAL = ("succeeded", "failed", "cancelled")


class JobQueueFullError(Exception):
    pass


class JobInputError(ValueError):
    pass


@dataclass
class JobInput:
    source: str
    data: bytes | None = None
    url: str | None = None
    kind: str | None = None  # "image" | "video" | None (auto-detect)
    content_type: str | None = None


@dataclass
class Job:
    id: str
    model: str
    inputs: list[JobInput]
    webhook_url: str | None = None
    frame_stride: int = 1
    max_frames: int = 300
    prompt: str | None = None
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    results: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    processed: int = 0
    webhook: dict[str, Any] | None = None
    task: asyncio.Task | None = None

    def to_dict(self, include_results: bool = True) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "status": self.status,
            "model": self.model,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "progress": {
                "inputs_done": self.processed,
                "inputs_total": len(self.inputs),
            },
            "inputs": [
                {"index": i, "source": inp.source, "kind": inp.kind}
                for i, inp in enumerate(self.inputs)
            ],
            "error": self.error,
            "webhook": self.webhook,
        }
        if include_results:
            d["results"] = self.results
        return d


def sign_webhook(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def _looks_like_video(inp: JobInput) -> bool:
    if inp.kind:
        return inp.kind == "video"
    if inp.content_type and inp.content_type.startswith("video/"):
        return True
    path = urlsplit(inp.url).path if inp.url else inp.source
    return path.lower().endswith(VIDEO_EXTS)


Sender = Callable[[str, bytes, dict[str, str]], Awaitable[int]]
Fetcher = Callable[[str], Awaitable[bytes]]


class JobManager:
    def __init__(
        self,
        state: Any,
        *,
        max_concurrent: int = 2,
        max_pending: int = 64,
        max_retained: int = 500,
        webhook_secret: str | None = None,
        allow_private_webhooks: bool = False,
        webhook_attempts: int = 3,
        webhook_backoff_s: float = 1.0,
        max_fetch_bytes: int = DEFAULT_MAX_FETCH_BYTES,
        sender: Sender | None = None,
        fetcher: Fetcher | None = None,
    ):
        self.state = state
        self.max_concurrent = max(1, max_concurrent)
        self.max_pending = max(1, max_pending)
        self.max_retained = max_retained
        self.webhook_secret = webhook_secret or None
        self.allow_private_webhooks = allow_private_webhooks
        self.webhook_attempts = max(1, webhook_attempts)
        self.webhook_backoff_s = webhook_backoff_s
        self.max_fetch_bytes = max_fetch_bytes
        self._send = sender or self._http_post
        self._fetch = fetcher or self._fetch_url
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._sem: asyncio.Semaphore | None = None
        self._sem_loop: Any = None

    # ── Public API ─────────────────────────────────────────────────

    @property
    def pending(self) -> int:
        return sum(1 for j in self._jobs.values() if j.status in ("queued", "running"))

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self) -> list[Job]:
        return list(reversed(self._jobs.values()))

    def submit(
        self,
        inputs: list[JobInput],
        *,
        model: str | None = None,
        webhook_url: str | None = None,
        frame_stride: int = 1,
        max_frames: int = 300,
        prompt: str | None = None,
    ) -> Job:
        if not inputs:
            raise JobInputError("Provide at least one input (file upload or url)")
        name = self.state.models.resolve(model)  # UnknownModelError -> 404
        if webhook_url:
            parts = urlsplit(webhook_url)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                raise JobInputError("webhook_url must be an http(s) URL")
        if frame_stride < 1 or max_frames < 1:
            raise JobInputError("frame_stride and max_frames must be >= 1")
        if self.pending >= self.max_pending:
            raise JobQueueFullError(f"Too many pending jobs (max {self.max_pending})")
        job = Job(
            id=uuid.uuid4().hex,
            model=name,
            inputs=inputs,
            webhook_url=webhook_url,
            frame_stride=frame_stride,
            max_frames=max_frames,
            prompt=prompt,
        )
        self._jobs[job.id] = job
        job.task = asyncio.get_running_loop().create_task(self._run(job))
        self._prune()
        m.JOBS_PENDING.set(self.pending)
        return job

    def cancel(self, job_id: str) -> Job | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        if job.status not in TERMINAL and job.task is not None:
            job.task.cancel()
            job.status = "cancelled"
            job.finished_at = time.time()
            m.JOBS_TOTAL.labels(status="cancelled").inc()
            m.JOBS_PENDING.set(self.pending)
        return job

    async def shutdown(self) -> None:
        tasks = [j.task for j in self._jobs.values() if j.task and not j.task.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def wait(self, job_id: str, timeout: float = 10.0) -> Job:
        """Wait for a job to finish (tests, embedding)."""
        job = self._jobs[job_id]
        if job.task is not None:
            await asyncio.wait_for(asyncio.shield(job.task), timeout)
        return job

    # ── Execution ──────────────────────────────────────────────────

    def _semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self.max_concurrent)
            self._sem_loop = loop
        return self._sem

    def _prune(self) -> None:
        while len(self._jobs) > self.max_retained:
            for jid, j in self._jobs.items():
                if j.status in TERMINAL:
                    del self._jobs[jid]
                    break
            else:
                return

    async def _run(self, job: Job) -> None:
        try:
            async with self._semaphore():
                if job.status == "cancelled":
                    return
                job.status = "running"
                job.started_at = time.time()
                ok = 0
                for i, inp in enumerate(job.inputs):
                    entry: dict[str, Any] = {"index": i, "source": inp.source}
                    try:
                        entry.update(await self._process_input(job, inp))
                        ok += 1
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        entry["error"] = _error_text(exc)
                    job.results.append(entry)
                    job.processed = i + 1
                job.status = "succeeded" if ok else "failed"
                if not ok:
                    job.error = "All inputs failed"
        except asyncio.CancelledError:
            job.status = "cancelled"
            job.finished_at = job.finished_at or time.time()
            raise
        except Exception as exc:  # defensive: bugs shouldn't leave jobs running
            logger.exception("Job %s crashed", job.id)
            job.status = "failed"
            job.error = _error_text(exc)
        finally:
            if job.status in ("succeeded", "failed"):
                job.finished_at = time.time()
                m.JOBS_TOTAL.labels(status=job.status).inc()
            m.JOBS_PENDING.set(self.pending)
        if job.webhook_url:
            await self._deliver(job)

    async def _process_input(self, job: Job, inp: JobInput) -> dict[str, Any]:
        data = inp.data
        if data is None and inp.url:
            data = await self._fetch(inp.url)
        if not data:
            raise JobInputError("Empty input")
        if not _looks_like_video(inp):
            try:
                img = Image.open(io.BytesIO(data)).convert("RGB")
            except Exception:  # not an image (decoder plugins raise all sorts)
                img = None
            if img is not None:
                inp.kind = "image"
                result = await self._infer(job, img, inp.source)
                return {"kind": "image", "result": result}
        inp.kind = "video"
        return await self._process_video(job, inp, data)

    async def _infer(self, job: Job, img: Image.Image, source: str) -> dict[str, Any]:
        from openeye_ai.server.inference import build_result

        delay = 0.05
        while True:
            try:
                data, name, info = await predict_image(
                    self.state, img, model=job.model, prompt=job.prompt
                )
                break
            except QueueFullError:  # share the queue politely with /predict
                await asyncio.sleep(delay)
                delay = min(delay * 2, 1.0)
        w, h = img.size
        return build_result(data, name, info, w, h, source).model_dump()

    async def _process_video(
        self, job: Job, inp: JobInput, data: bytes
    ) -> dict[str, Any]:
        try:
            import cv2
        except ImportError:
            raise JobInputError(
                "Cannot decode input as an image; video input needs OpenCV "
                "(pip install 'openeye-sh[camera]')"
            )
        name = PurePosixPath(urlsplit(inp.url).path).name if inp.url else inp.source
        suffix = PurePath(name).suffix.lower()
        if not suffix[1:].isalnum():  # only a plain extension goes into the filename
            suffix = ".mp4"
        # A temp *directory* (not an open NamedTemporaryFile) so OpenCV can open
        # the file on Windows too; ignore_cleanup_errors covers a handle a
        # backend may still hold there.
        with tempfile.TemporaryDirectory(
            prefix="openeye-job-", ignore_cleanup_errors=True
        ) as tmp:
            path = Path(tmp) / f"input{suffix}"
            await asyncio.to_thread(path.write_bytes, data)
            cap = await asyncio.to_thread(cv2.VideoCapture, str(path))
            try:
                if not cap.isOpened():
                    raise JobInputError("Cannot decode input as an image or video")
                fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
                total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                frames: list[dict[str, Any]] = []
                idx = 0
                while len(frames) < job.max_frames:
                    if idx % job.frame_stride:
                        grabbed = await asyncio.to_thread(cap.grab)
                        if not grabbed:
                            break
                        idx += 1
                        continue
                    ok, frame = await asyncio.to_thread(cap.read)
                    if not ok:
                        break
                    img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                    result = await self._infer(job, img, f"{inp.source}#frame={idx}")
                    frames.append(
                        {
                            "frame": idx,
                            "timestamp_ms": round(idx * 1000.0 / fps, 1)
                            if fps
                            else None,
                            "result": result,
                        }
                    )
                    idx += 1
                if not frames:
                    raise JobInputError("Cannot decode input as an image or video")
            finally:
                cap.release()
        return {
            "kind": "video",
            "fps": fps,
            "frame_count": total,
            "frames_processed": len(frames),
            "frames": frames,
        }

    # ── I/O ────────────────────────────────────────────────────────

    async def _fetch_url(self, url: str) -> bytes:
        from openeye_ai.server.image_input import load_image_args

        return await load_image_args({"image_url": url}, max_bytes=self.max_fetch_bytes)

    async def _http_post(self, url: str, body: bytes, headers: dict[str, str]) -> int:
        import httpx

        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            if self.allow_private_webhooks:
                res = await client.post(url, content=body, headers=headers)
                return res.status_code
            from fastapi import HTTPException

            from openeye_ai.server.image_input import _pinned_address, _resolve

            try:
                address = await _pinned_address(url, _resolve)
            except HTTPException:
                raise ValueError(
                    "webhook_url must resolve to a public address "
                    "(start the server with --webhook-allow-private to allow private ones)"
                )
            parts = urlsplit(url)
            netloc = f"[{address}]" if ":" in address else address
            if parts.port:
                netloc += f":{parts.port}"
            host = parts.hostname or ""
            req = client.build_request(
                "POST",
                parts._replace(netloc=netloc).geturl(),
                content=body,
                headers={
                    **headers,
                    "Host": host if not parts.port else f"{host}:{parts.port}",
                },
                extensions={"sni_hostname": host} if parts.scheme == "https" else {},
            )
            res = await client.send(req)
            return res.status_code

    async def _deliver(self, job: Job) -> None:
        from openeye_ai import __version__

        body = json.dumps(
            {"event": f"job.{job.status}", "job": job.to_dict()}, default=str
        ).encode()
        ts = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            "User-Agent": f"openeye-server/{__version__}",
            "X-OpenEye-Event": f"job.{job.status}",
            "X-OpenEye-Job-Id": job.id,
            "X-OpenEye-Timestamp": ts,
        }
        if self.webhook_secret:
            headers["X-OpenEye-Signature"] = sign_webhook(self.webhook_secret, ts, body)
        job.webhook = {"url": job.webhook_url, "delivered": False, "attempts": 0}
        for attempt in range(1, self.webhook_attempts + 1):
            job.webhook["attempts"] = attempt
            try:
                status = await self._send(job.webhook_url, body, headers)
                job.webhook["last_status"] = status
                if 200 <= status < 300:
                    job.webhook["delivered"] = True
                    job.webhook.pop("last_error", None)
                    m.WEBHOOK_DELIVERIES.labels(outcome="delivered").inc()
                    return
                job.webhook["last_error"] = f"HTTP {status}"
            except Exception as exc:
                job.webhook["last_error"] = _error_text(exc)
            if attempt < self.webhook_attempts:
                await asyncio.sleep(self.webhook_backoff_s * 2 ** (attempt - 1))
        m.WEBHOOK_DELIVERIES.labels(outcome="failed").inc()
        logger.warning(
            "Webhook for job %s failed: %s", job.id, job.webhook.get("last_error")
        )


def _error_text(exc: BaseException) -> str:
    detail = getattr(exc, "detail", None)
    return str(detail) if detail else (str(exc) or type(exc).__name__)
