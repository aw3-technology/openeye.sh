"""Image input and output for the MCP tools.

Input: a tool takes exactly one of ``image_path``, ``image_url`` or
``image_base64``. URLs and base64 are written to a temp file, so the CLI and
the hosted API see an ordinary file path.

Output: ``annotate_png`` draws boxes and masks from a PredictionResult-shaped
dict onto the source image and returns PNG bytes for an MCP ImageContent.
"""

from __future__ import annotations

import base64
import binascii
import io
import ipaddress
import os
import socket
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator
from urllib.parse import urljoin, urlsplit

MAX_IMAGE_BYTES = 20 * 1024 * 1024
URL_TIMEOUT_S = 15.0
MAX_REDIRECTS = 3
# Longest side of an image returned to the client. Full-resolution Retina
# screenshots are many MB of PNG; models downscale anyway.
MAX_OUTPUT_SIDE = 1600

ALLOW_PRIVATE_ENV = "OPENEYE_MCP_ALLOW_PRIVATE_URLS"


class ImageInputError(ValueError):
    """Bad or unreachable image input; the message is shown to the client."""


# ── Input ────────────────────────────────────────────────────────────────


def check_one_source(**sources: str | None) -> tuple[str, str]:
    """Return the (name, value) of the one non-empty source, or raise."""
    given = [(k, v) for k, v in sources.items() if v]
    names = ", ".join(sources)
    if not given:
        raise ImageInputError(f"Give one of: {names}.")
    if len(given) > 1:
        raise ImageInputError(
            f"Give only one of: {names} (got {', '.join(k for k, _ in given)})."
        )
    return given[0]


def _image_suffix(data: bytes) -> str:
    """Validate that ``data`` is an image Pillow can read; return its suffix."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = (img.format or "").lower()
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as e:
        raise ImageInputError(f"Not a readable image: {e}") from e
    except Exception as e:  # plugins that patch Image.open (ultralytics) raise others
        raise ImageInputError(f"Not a readable image: {e}") from e
    return {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif"}.get(
        fmt, f".{fmt}" if fmt else ".img"
    )


def decode_base64_image(value: str, max_bytes: int = MAX_IMAGE_BYTES) -> bytes:
    """Decode plain base64 or a ``data:image/...;base64,`` URL."""
    value = value.strip()
    if value.startswith("data:"):
        header, _, value = value.partition(",")
        if ";base64" not in header:
            raise ImageInputError("Only base64 data URLs are supported.")
    # Rough pre-check so a huge string isn't decoded just to be rejected.
    if len(value) * 3 // 4 > max_bytes + 3:
        raise ImageInputError(f"Image is larger than {max_bytes // (1024 * 1024)} MB.")
    try:
        data = base64.b64decode("".join(value.split()), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ImageInputError(f"image_base64 is not valid base64: {e}") from e
    if len(data) > max_bytes:
        raise ImageInputError(f"Image is larger than {max_bytes // (1024 * 1024)} MB.")
    return data


def _ip_is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    # is_global excludes private, loopback, link-local, CGNAT, reserved and
    # documentation ranges.
    return ip.is_global and not ip.is_multicast


async def _resolve(host: str, port: int) -> list[str]:
    import asyncio

    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


async def _check_url(url: str) -> None:
    """Reject non-http(s) URLs and hosts that resolve to non-public addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ImageInputError("image_url must be an http:// or https:// URL.")
    host = parts.hostname
    if not host:
        raise ImageInputError("image_url has no host.")
    if parts.username or parts.password:
        raise ImageInputError("image_url must not contain credentials.")
    if os.environ.get(ALLOW_PRIVATE_ENV) == "1":
        return
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as e:
        raise ImageInputError(f"image_url has a bad port: {e}") from e
    try:
        addresses = await _resolve(host, port)
    except socket.gaierror as e:
        raise ImageInputError(f"Cannot resolve {host}: {e}") from e
    for addr in addresses:
        ip = ipaddress.ip_address(addr.split("%")[0])
        if not _ip_is_public(ip):
            raise ImageInputError(
                f"Refusing to fetch {host}: it resolves to a private or local "
                f"address ({ip}). Set {ALLOW_PRIVATE_ENV}=1 in the MCP server's "
                "environment to allow local URLs."
            )


async def fetch_image_url(
    url: str, *, max_bytes: int = MAX_IMAGE_BYTES, timeout: float = URL_TIMEOUT_S
) -> bytes:
    """Download an image over http(s) with SSRF checks, a size cap and a timeout.

    Every redirect hop is re-checked. There is a window between the DNS check
    and httpx's own resolution (DNS rebinding); the check stops the common
    case of an agent being pointed at localhost or a metadata endpoint.
    """
    import httpx

    from openeye_ai import __version__

    headers = {"User-Agent": f"openeye-mcp/{__version__}", "Accept": "image/*"}
    try:
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=False, trust_env=False
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                await _check_url(url)
                async with client.stream("GET", url, headers=headers) as resp:
                    if resp.is_redirect:
                        location = resp.headers.get("location")
                        if not location:
                            raise ImageInputError("Redirect without a Location.")
                        url = urljoin(url, location)
                        continue
                    if resp.status_code >= 400:
                        raise ImageInputError(
                            f"Fetching image_url failed: HTTP {resp.status_code}"
                        )
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise ImageInputError(
                            f"Image is larger than {max_bytes // (1024 * 1024)} MB."
                        )
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise ImageInputError(
                                f"Image is larger than {max_bytes // (1024 * 1024)} MB."
                            )
                        chunks.append(chunk)
                    return b"".join(chunks)
            raise ImageInputError(f"Too many redirects (more than {MAX_REDIRECTS}).")
    except httpx.TimeoutException as e:
        raise ImageInputError(f"Fetching image_url timed out after {timeout}s.") from e
    except httpx.HTTPError as e:
        raise ImageInputError(f"Fetching image_url failed: {e}") from e


def write_temp_image(data: bytes, prefix: str = "openeye-mcp-") -> Path:
    suffix = _image_suffix(data)
    fd, name = tempfile.mkstemp(prefix=prefix, suffix=suffix)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return Path(name)


@asynccontextmanager
async def resolved_image(
    image_path: str | None = None,
    image_url: str | None = None,
    image_base64: str | None = None,
    *,
    max_bytes: int = MAX_IMAGE_BYTES,
) -> AsyncIterator[Path]:
    """Yield a local file for whichever image source was given.

    Temp files made for URL/base64 input are deleted on exit. Raises
    ImageInputError for missing, duplicate, unreadable or unsafe input.
    """
    kind, value = check_one_source(
        image_path=image_path, image_url=image_url, image_base64=image_base64
    )
    if kind == "image_path":
        path = Path(value).expanduser()
        if not path.is_file():
            raise ImageInputError(f"image not found: {path}")
        yield path
        return

    if kind == "image_url":
        data = await fetch_image_url(value, max_bytes=max_bytes)
    else:
        data = decode_base64_image(value, max_bytes=max_bytes)
    tmp = write_temp_image(data)
    try:
        yield tmp
    finally:
        tmp.unlink(missing_ok=True)


# ── Output ───────────────────────────────────────────────────────────────


def _downscale(img, max_side: int = MAX_OUTPUT_SIDE):
    w, h = img.size
    scale = max_side / max(w, h)
    if scale >= 1:
        return img
    from PIL import Image

    return img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)


def to_png(img, max_side: int = MAX_OUTPUT_SIDE) -> bytes:
    buf = io.BytesIO()
    _downscale(img, max_side).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


_MASK_COLORS = [
    (255, 59, 48),
    (255, 149, 0),
    (255, 204, 0),
    (52, 199, 89),
    (0, 122, 255),
    (88, 86, 214),
    (175, 82, 222),
]


def _overlay_masks(img, masks: list):
    """Tint each mask region (40% opacity). Vectorised, unlike a pixel loop."""
    from PIL import Image

    out = img.convert("RGB")
    for i, m in enumerate(masks):
        try:
            raw = base64.b64decode(m["mask"])
            mask = Image.open(io.BytesIO(raw)).convert("L")
        except (KeyError, TypeError, binascii.Error, OSError, ValueError):
            continue
        if mask.size != out.size:
            mask = mask.resize(out.size)
        alpha = mask.point(lambda v: 102 if v > 127 else 0)
        color = Image.new("RGB", out.size, _MASK_COLORS[i % len(_MASK_COLORS)])
        out = Image.composite(color, out, alpha)
    return out


def annotate_png(
    image_path: str | Path, result: dict, max_side: int = MAX_OUTPUT_SIDE
) -> bytes | None:
    """Draw a result's boxes and masks on the image; PNG bytes, or None.

    Depth results return the depth map itself. Returns None when the result
    has nothing drawable.
    """
    from PIL import Image

    from openeye_ai.utils.visualize import draw_boxes

    depth = result.get("depth_map")
    if depth:
        try:
            depth_img = Image.open(io.BytesIO(base64.b64decode(depth)))
            return to_png(depth_img.convert("RGB"), max_side)
        except (binascii.Error, OSError, ValueError):
            pass

    objects = [
        o
        for o in result.get("objects") or []
        if isinstance(o, dict) and isinstance(o.get("bbox"), dict)
    ]
    masks = result.get("segmentation_masks") or []
    if not objects and not masks:
        return None

    with Image.open(image_path) as src:
        img = src.convert("RGB")
    if masks:
        img = _overlay_masks(img, masks)
    if objects:
        for o in objects:
            o.setdefault("confidence", 0.0)
            o.setdefault("label", "?")
        img = draw_boxes(img, objects)
    return to_png(img, max_side)
