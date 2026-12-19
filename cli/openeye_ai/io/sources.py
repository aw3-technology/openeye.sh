"""Resolve the ``openeye run`` input argument into concrete inputs.

Accepted forms:

* a local image or video file
* a directory (images inside it, sorted)
* a glob such as ``'photos/*.jpg'`` or ``'shots/**/*.png'`` (quote it)
* an ``http(s)://`` URL (image or video; downloaded to a temp dir)
* a ``data:image/...;base64,...`` URI or ``base64:<payload>``
* ``-`` for stdin (raw image bytes, or JSON from a previous ``openeye run``) -
  stdin itself is handled by ``stdin_resolver`` in the run command.
"""

from __future__ import annotations

import base64
import binascii
import glob
import mimetypes
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}
VIDEO_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".avi",
    ".mkv",
    ".webm",
    ".m4v",
    ".mpg",
    ".mpeg",
    ".wmv",
}

MAX_DOWNLOAD_BYTES = 1024 * 1024 * 1024  # 1 GiB
DOWNLOAD_TIMEOUT_S = 60.0


class InputError(ValueError):
    """Raised when the input argument cannot be resolved."""


@dataclass
class InputItem:
    """One image or video to process."""

    path: Path
    source: str  # value reported as ``image.source``
    kind: str = "image"  # "image" | "video"
    remote: bool = False  # downloaded / decoded into a temp file

    @property
    def stem(self) -> str:
        name = Path(urlparse(self.source).path).name if self.remote else self.path.name
        return Path(name).stem or "input"

    def artifact_path(self, suffix: str) -> Path:
        """Where to write derived files (``_annotated.png`` etc.).

        Local inputs get them next to the file; remote ones in the cwd.
        """
        base = Path.cwd() if self.remote else self.path.parent
        return base / f"{self.stem}{suffix}"


@dataclass
class ResolvedInput:
    items: list[InputItem] = field(default_factory=list)
    batch: bool = False  # True for directories and globs (always a list)


def is_video_path(path: Path | str) -> bool:
    return Path(str(path)).suffix.lower() in VIDEO_EXTENSIONS


def is_glob(spec: str) -> bool:
    return any(ch in spec for ch in "*?[")


def collect_images(directory: Path) -> list[Path]:
    return sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def _temp_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="openeye-run-"))


def _ext_for_mime(mime: str | None, default: str = ".png") -> str:
    if not mime:
        return default
    mime = mime.split(";")[0].strip().lower()
    special = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "video/quicktime": ".mov"}
    if mime in special:
        return special[mime]
    return mimetypes.guess_extension(mime) or default


def decode_data_uri(spec: str) -> tuple[bytes, str | None]:
    """Decode ``data:[mime][;base64],payload`` or ``base64:payload``."""
    if spec.startswith("base64:"):
        payload, mime = spec[len("base64:") :], None
        is_b64 = True
    else:
        try:
            header, payload = spec[len("data:") :].split(",", 1)
        except ValueError:
            raise InputError("Malformed data: URI (missing ',').") from None
        parts = header.split(";")
        mime = parts[0] or None
        is_b64 = "base64" in parts[1:]
    if not is_b64:
        return unquote(payload).encode("latin-1"), mime
    payload = "".join(payload.split())
    payload += "=" * (-len(payload) % 4)
    try:
        return base64.b64decode(payload, validate=False), mime
    except (binascii.Error, ValueError) as e:
        raise InputError(f"Invalid base64 payload: {e}") from None


def _sniff_kind(data: bytes, mime: str | None) -> tuple[str, str]:
    """Return ``(kind, extension)`` for decoded bytes."""
    if mime and mime.lower().startswith("video/"):
        return "video", _ext_for_mime(mime, ".mp4")
    if data[4:8] == b"ftyp":
        return "video", ".mp4"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "video", ".mkv"
    return "image", _ext_for_mime(mime, ".png")


def _check_image_bytes(data: bytes) -> None:
    import io

    from PIL import Image

    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception:
        raise InputError(
            "Input bytes are not a recognized image or video format."
        ) from None


def resolve_bytes(
    data: bytes, source: str, mime: str | None = None, name: str | None = None
) -> InputItem:
    if not data:
        raise InputError("Input is empty.")
    kind, ext = _sniff_kind(data, mime)
    if name and Path(name).suffix:
        ext = Path(name).suffix
        if is_video_path(name):
            kind = "video"
    if kind == "image":
        _check_image_bytes(data)
    path = _temp_dir() / f"{Path(name).stem if name else 'input'}{ext}"
    path.write_bytes(data)
    return InputItem(path=path, source=source, kind=kind, remote=True)


def download_url(url: str) -> InputItem:
    """Download an http(s) URL into a temp file."""
    import httpx

    name = Path(urlparse(url).path).name or None
    try:
        with httpx.stream(
            "GET", url, follow_redirects=True, timeout=DOWNLOAD_TIMEOUT_S
        ) as resp:
            resp.raise_for_status()
            mime = resp.headers.get("content-type")
            chunks, total = [], 0
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise InputError(
                        f"Download exceeds {MAX_DOWNLOAD_BYTES // (1024 * 1024)} MiB: {url}"
                    )
                chunks.append(chunk)
    except httpx.HTTPError as e:
        raise InputError(f"Failed to download {url}: {e}") from None
    return resolve_bytes(b"".join(chunks), source=url, mime=mime, name=name)


def resolve_input(spec: str) -> ResolvedInput:
    """Resolve a non-stdin input argument."""
    lowered = spec.lower()
    if lowered.startswith(("http://", "https://")):
        return ResolvedInput(items=[download_url(spec)])
    if lowered.startswith("data:") or lowered.startswith("base64:"):
        data, mime = decode_data_uri(spec)
        label = spec if len(spec) <= 64 else spec[:48] + "..."
        return ResolvedInput(items=[resolve_bytes(data, source=label, mime=mime)])

    p = Path(spec).expanduser()
    if p.is_dir():
        images = collect_images(p)
        if not images:
            raise InputError(f"No image files found in directory: {p}")
        return ResolvedInput(
            items=[InputItem(path=i, source=str(i)) for i in images], batch=True
        )
    if p.exists():
        kind = "video" if is_video_path(p) else "image"
        return ResolvedInput(items=[InputItem(path=p, source=str(p), kind=kind)])
    if is_glob(spec):
        matches = sorted(
            Path(m)
            for m in glob.glob(str(p), recursive=True)
            if Path(m).is_file() and Path(m).suffix.lower() in IMAGE_EXTENSIONS
        )
        if not matches:
            raise InputError(f"No image files match pattern: {spec}")
        return ResolvedInput(
            items=[InputItem(path=m, source=str(m)) for m in matches], batch=True
        )
    raise InputError(f"Image not found: {p}")
