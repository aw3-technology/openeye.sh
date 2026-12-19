"""Video frame reading and annotated-video writing (OpenCV, imported lazily).

OpenCV ships in the ``camera`` extra: ``pip install 'openeye-sh[camera]'``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from PIL import Image


class VideoError(RuntimeError):
    """Raised when a video cannot be opened or written."""


def _cv2():
    try:
        import cv2
    except ImportError as e:  # pragma: no cover - exercised via message only
        raise ImportError(
            "Video input needs OpenCV. Install it with: pip install 'openeye-sh[camera]'"
        ) from e
    return cv2


@dataclass
class VideoInfo:
    fps: float
    frame_count: int
    width: int
    height: int

    @property
    def duration_s(self) -> float:
        return self.frame_count / self.fps if self.fps else 0.0


@dataclass
class Frame:
    index: int  # absolute frame index in the video
    timestamp_s: float
    image: Image.Image
    process: bool  # False for frames skipped by --stride (still yielded for writing)


def probe(path: Path) -> VideoInfo:
    cv2 = _cv2()
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoError(f"Cannot open video: {path}")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or 30.0
        return VideoInfo(
            fps=fps,
            frame_count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0),
            width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0),
            height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0),
        )
    finally:
        cap.release()


def frame_range(
    info: VideoInfo, start: float | None, end: float | None
) -> tuple[int, int]:
    """Absolute ``[first, last)`` frame indices for ``--start``/``--end`` seconds."""
    first = max(0, int(round((start or 0.0) * info.fps)))
    last = info.frame_count if info.frame_count > 0 else 2**31
    if end is not None:
        last = min(last, int(round(end * info.fps)))
    return first, last


def planned_frames(
    info: VideoInfo, start: float | None, end: float | None, stride: int
) -> int:
    first, last = frame_range(info, start, end)
    if last >= 2**31 or last <= first:
        return 0
    return (last - first + stride - 1) // stride


def iter_frames(
    path: Path,
    *,
    stride: int = 1,
    start: float | None = None,
    end: float | None = None,
    include_skipped: bool = False,
) -> Iterator[Frame]:
    """Yield frames in ``[start, end)``; every ``stride``-th has ``process=True``.

    With ``include_skipped`` the in-between frames are yielded too (decoded but
    not meant for inference) so an annotated video keeps its original frame rate.
    """
    if stride < 1:
        raise ValueError("stride must be >= 1")
    cv2 = _cv2()
    info = probe(path)
    first, last = frame_range(info, start, end)
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoError(f"Cannot open video: {path}")
    try:
        if first:
            cap.set(cv2.CAP_PROP_POS_FRAMES, first)
        idx = first
        while idx < last:
            ok, bgr = cap.read()
            if not ok:
                break
            process = (idx - first) % stride == 0
            if process or include_skipped:
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                yield Frame(
                    index=idx,
                    timestamp_s=round(idx / info.fps, 4),
                    image=Image.fromarray(rgb),
                    process=process,
                )
            idx += 1
    finally:
        cap.release()


class AnnotatedVideoWriter:
    """Write PIL frames to an MP4 (``mp4v``) with overlays drawn from results."""

    def __init__(self, path: Path, fps: float, size: tuple[int, int]):
        cv2 = _cv2()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._cv2 = cv2
        self._writer = cv2.VideoWriter(
            str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size
        )
        if not self._writer.isOpened():
            raise VideoError(f"Cannot write video: {path}")
        self.frames = 0

    def write(self, image: Image.Image, result: dict[str, Any] | None) -> None:
        import numpy as np

        frame = annotate(image, result) if result else image
        bgr = self._cv2.cvtColor(
            np.asarray(frame.convert("RGB")), self._cv2.COLOR_RGB2BGR
        )
        self._writer.write(bgr)
        self.frames += 1

    def close(self) -> None:
        self._writer.release()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


_MASK_COLORS = [
    (255, 59, 48),
    (255, 149, 0),
    (255, 204, 0),
    (52, 199, 89),
    (0, 122, 255),
    (88, 86, 214),
    (175, 82, 222),
]


def overlay_masks(
    image: Image.Image, masks: list[dict], alpha: float = 0.4
) -> Image.Image:
    """Vectorized mask overlay (``utils.visualize.draw_masks`` is per-pixel and
    too slow for every frame of a video)."""
    import base64
    import io

    import numpy as np

    arr = np.asarray(image.convert("RGB"), dtype=np.float32).copy()
    h, w = arr.shape[:2]
    for i, m in enumerate(masks):
        try:
            mask_img = Image.open(io.BytesIO(base64.b64decode(m["mask"]))).convert("L")
        except Exception:
            continue
        if mask_img.size != (w, h):
            mask_img = mask_img.resize((w, h), Image.NEAREST)
        sel = np.asarray(mask_img) > 127
        color = np.array(_MASK_COLORS[i % len(_MASK_COLORS)], dtype=np.float32)
        arr[sel] = arr[sel] * (1 - alpha) + color * alpha
    return Image.fromarray(arr.astype(np.uint8))


def annotate(image: Image.Image, result: dict[str, Any]) -> Image.Image:
    """Overlay masks then boxes from a result dict (boxes via ``utils.visualize``)."""
    from openeye_ai.utils.visualize import draw_boxes

    out = image
    masks = result.get("segmentation_masks") or []
    if masks:
        out = overlay_masks(out, masks)
    objects = result.get("objects") or []
    if objects:
        out = draw_boxes(out, objects)
    return out
