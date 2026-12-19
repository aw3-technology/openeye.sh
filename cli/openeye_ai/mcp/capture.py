"""Screen and camera capture for the MCP tools.

Screen: ``mss`` (``pip install "openeye-sh[screen]"``), then Pillow's
ImageGrab, then macOS ``screencapture``. Camera: OpenCV, from a device index
or an rtsp/http(s) stream URL.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

MAC_SCREEN_HINT = (
    "On macOS, grant Screen Recording to the app that runs the MCP server "
    "(Claude, your terminal or IDE) in System Settings > Privacy & Security > "
    "Screen Recording, then restart that app."
)
MAC_CAMERA_HINT = (
    "On macOS, grant Camera access to the app that runs the MCP server "
    "(Claude, your terminal or IDE) in System Settings > Privacy & Security > "
    "Camera, then restart that app."
)


class CaptureError(RuntimeError):
    """Capture failed; the message is shown to the client."""


def _region_box(region: list[int] | None) -> tuple[int, int, int, int] | None:
    if region is None:
        return None
    if len(region) != 4 or any(not isinstance(v, int) for v in region):
        raise CaptureError("region must be [x, y, width, height] in integer pixels.")
    x, y, w, h = region
    if w <= 0 or h <= 0 or x < 0 or y < 0:
        raise CaptureError("region needs x, y >= 0 and width, height > 0.")
    return x, y, w, h


def _grab_mss(box, display: int):
    import mss
    from PIL import Image

    with mss.mss() as sct:
        monitors = sct.monitors  # [0] = all screens combined, [1..] = each
        if display >= len(monitors):
            raise CaptureError(
                f"display {display} not found; {len(monitors) - 1} display(s) attached."
            )
        mon = monitors[display]
        if box:
            x, y, w, h = box
            mon = {
                "left": mon["left"] + x,
                "top": mon["top"] + y,
                "width": w,
                "height": h,
            }
        shot = sct.grab(mon)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _grab_pil(box, display: int):
    from PIL import ImageGrab

    img = ImageGrab.grab(all_screens=display == 0)
    if box:
        x, y, w, h = box
        img = img.crop((x, y, x + w, y + h))
    return img


def _grab_screencapture(box, display: int):
    from PIL import Image

    fd, name = tempfile.mkstemp(prefix="openeye-shot-", suffix=".png")
    os.close(fd)
    try:
        cmd = ["screencapture", "-x", "-t", "png"]
        if box:
            cmd += ["-R", ",".join(str(v) for v in box)]
        elif display > 0:
            cmd += ["-D", str(display)]
        cmd.append(name)
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if out.returncode != 0 or os.path.getsize(name) == 0:
            raise CaptureError(
                f"screencapture failed: {out.stderr.strip() or 'no image written'}. "
                + MAC_SCREEN_HINT
            )
        with Image.open(name) as img:
            return img.convert("RGB")
    finally:
        Path(name).unlink(missing_ok=True)


def grab_screen(region: list[int] | None = None, display: int = 0):
    """Capture the screen (``display`` 0 = all screens, 1.. = one display).

    Returns ``(PIL.Image, backend_name)``.
    """
    import importlib.util

    box = _region_box(region)
    errors: list[str] = []
    backends = []
    if importlib.util.find_spec("mss"):
        backends.append(("mss", _grab_mss))
    # ImageGrab can't pick a single display; leave that to mss/screencapture.
    if sys.platform in ("darwin", "win32") or os.environ.get("DISPLAY"):
        if display == 0 or not backends:
            backends.append(("pillow", _grab_pil))
    if sys.platform == "darwin" and shutil.which("screencapture"):
        backends.append(("screencapture", _grab_screencapture))
    if not backends:
        raise CaptureError(
            'No screen capture backend. Install one: pip install "openeye-sh[screen]"'
        )
    for name, fn in backends:
        try:
            return fn(box, display).convert("RGB"), name
        except CaptureError:
            raise
        except Exception as e:  # try the next backend
            errors.append(f"{name}: {e}")
    hint = f" {MAC_SCREEN_HINT}" if sys.platform == "darwin" else ""
    raise CaptureError("Screen capture failed (" + "; ".join(errors) + ")." + hint)


# ── Camera ───────────────────────────────────────────────────────────────

_STREAM_SCHEMES = ("rtsp://", "rtsps://", "http://", "https://")


def parse_camera_source(source: str | int) -> int | str:
    """A device index (int or digit string) or an rtsp/http(s) URL.

    Anything else (file paths, GStreamer pipelines, other schemes) is refused:
    OpenCV would happily open them, which is more than a camera tool needs.
    """
    if isinstance(source, int):
        if source < 0:
            raise CaptureError("Camera index must be >= 0.")
        return source
    s = str(source).strip()
    if s.isdigit():
        return int(s)
    if s.lower().startswith(_STREAM_SCHEMES):
        return s
    raise CaptureError(
        "source must be a camera index (0, 1, ...) or an rtsp://, http:// or "
        "https:// stream URL."
    )


def grab_camera_frame(
    source: int | str, *, warmup_frames: int = 5, open_timeout_ms: int = 8000
) -> tuple[Any, dict[str, Any]]:
    """Read one frame. Returns ``(PIL.Image, info)``. Blocking; run in a thread."""
    try:
        import cv2
    except ImportError as e:
        raise CaptureError(
            'OpenCV is not installed. Install it: pip install "openeye-sh[camera]"'
        ) from e
    from PIL import Image

    if isinstance(source, str):
        cap = cv2.VideoCapture(
            source,
            cv2.CAP_FFMPEG,
            [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                open_timeout_ms,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                open_timeout_ms,
            ],
        )
    else:
        cap = cv2.VideoCapture(source)
    try:
        if not cap.isOpened():
            hint = (
                f" {MAC_CAMERA_HINT}"
                if sys.platform == "darwin" and isinstance(source, int)
                else ""
            )
            raise CaptureError(f"Cannot open camera {_redact(source)}.{hint}")
        frame = None
        # Local cameras often hand back dark frames while auto-exposure settles.
        reads = 1 if isinstance(source, str) else max(1, warmup_frames)
        for _ in range(reads):
            ok, f = cap.read()
            if ok and f is not None:
                frame = f
        if frame is None:
            raise CaptureError(
                f"Camera {_redact(source)} opened but returned no frame."
            )
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb)
        info = {
            "source": _redact(source),
            "width": img.width,
            "height": img.height,
            "backend": cap.getBackendName() if hasattr(cap, "getBackendName") else None,
        }
        return img, info
    finally:
        cap.release()


def _redact(source: int | str) -> str:
    """Hide credentials in stream URLs (rtsp://user:pass@host)."""
    if isinstance(source, int):
        return str(source)
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(source)
    if parts.username or parts.password:
        host = parts.hostname or ""
        if parts.port:
            host += f":{parts.port}"
        return urlunsplit((parts.scheme, f"***@{host}", parts.path, "", ""))
    return source
