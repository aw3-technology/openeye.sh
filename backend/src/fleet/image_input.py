"""Image input for the v1 inference endpoints, matching the hosted API.

The hosted API (api/v1.ts + api/_lib/image-input.ts) accepts the image as a
multipart field ``file``, as a JSON body with ``image_url`` or
``image_base64``, or as a raw image/jpeg|png body. This module gives the
self-hosted control plane the same contract, so a client written against one
works against the other.

URL fetches refuse private addresses, including ones a hostname resolves to
and every redirect hop.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import ipaddress
import json
import re
import socket
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException, Request
from starlette.datastructures import UploadFile

MAX_IMAGE_BYTES = 20 * 1024 * 1024  # 20MB (self-hosted; the hosted API caps at 4MB)
_MAX_JSON_BYTES = MAX_IMAGE_BYTES * 4 // 3 + 64 * 1024  # base64 inflates by a third
_FETCH_TIMEOUT_S = 10.0
_MAX_REDIRECTS = 3
_TOO_LARGE = "File too large. Maximum size is 20MB."
UNSUPPORTED_BODY = (
    "Send the image as multipart/form-data (field file), as JSON with image_url "
    "or image_base64, or as a raw image/jpeg or image/png body"
)


# OpenAPI description of the request body, shared by /detect, /depth, /describe.
def request_body_schema(extra: dict[str, dict]) -> dict:
    image_props = {
        "image_url": {
            "type": "string",
            "format": "uri",
            "description": "Public http(s) image URL",
        },
        "image_base64": {
            "type": "string",
            "description": "Base64 image bytes (a data: URL prefix is allowed)",
        },
    }
    return {
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            **extra,
                        },
                    }
                },
                "application/json": {
                    "schema": {"type": "object", "properties": {**image_props, **extra}}
                },
                "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                "image/png": {"schema": {"type": "string", "format": "binary"}},
            },
        }
    }


def is_private_host(host: str) -> bool:
    """Loopback, private, CGNAT, link-local, reserved and local-only names."""
    h = host.strip("[]").lower()
    if h in ("localhost", "") or h.endswith(".localhost") or h.endswith(".internal"):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not ip.is_global or ip.is_multicast


Resolver = Callable[[str], Awaitable[list[str]]]


async def _resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, None, type=socket.SOCK_STREAM
    )
    return [info[4][0] for info in infos]


async def _pinned_address(url: str, resolve: Resolver) -> str:
    """The public address to connect to for ``url``; raises 400 otherwise.

    The fetch connects to this exact address (see _pinned_request), so a DNS
    answer that changes between this check and the connection (DNS
    rebinding) can't send it to a private address.
    """
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or is_private_host(host):
        raise HTTPException(400, "image_url must be a public http(s) URL")
    try:
        ipaddress.ip_address(host.strip("[]"))
        return host.strip("[]")  # a literal, already checked
    except ValueError:
        pass
    try:
        addresses = await resolve(host)
    except OSError:
        raise HTTPException(400, f"Couldn't resolve image_url host ({host})")
    if not addresses or any(is_private_host(a) for a in addresses):
        raise HTTPException(400, "image_url must be a public http(s) URL")
    return addresses[0]


def _pinned_request(client: httpx.AsyncClient, url: str, address: str) -> httpx.Request:
    """A GET for ``url`` sent to ``address``, keeping the original Host header,
    TLS SNI and certificate hostname check."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    netloc = f"[{address}]" if ":" in address else address
    if parts.port:
        netloc += f":{parts.port}"
    target = parts._replace(netloc=netloc).geturl()
    host_header = host if not parts.port else f"{host}:{parts.port}"
    return client.build_request(
        "GET",
        target,
        headers={"Host": host_header},
        extensions={"sni_hostname": host} if parts.scheme == "https" else {},
    )


async def load_image_args(
    args: dict[str, Any],
    *,
    client: Optional[httpx.AsyncClient] = None,
    resolve: Resolver = _resolve,
) -> bytes:
    """Image bytes from ``image_base64`` or a public ``image_url``."""
    b64 = args.get("image_base64")
    if isinstance(b64, str) and b64:
        try:
            data = base64.b64decode(re.sub(r"^data:[^,]*,", "", b64), validate=False)
        except (binascii.Error, ValueError):
            data = b""
        if not data:
            raise HTTPException(400, "image_base64 is empty or not base64")
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(413, _TOO_LARGE)
        return data

    url = args.get("image_url")
    if not isinstance(url, str) or not url:
        raise HTTPException(400, "Pass image_url (public http(s) URL) or image_base64")

    own_client = client is None
    client = client or httpx.AsyncClient(
        timeout=_FETCH_TIMEOUT_S, follow_redirects=False
    )
    try:
        # Follow redirects by hand so each hop is checked: an open redirect on
        # a public host must not lead the fetch to a private address.
        for hop in range(_MAX_REDIRECTS + 1):
            address = await _pinned_address(url, resolve)
            res = None
            try:
                res = await client.send(
                    _pinned_request(client, url, address), stream=True
                )
                location = res.headers.get("location")
                if 300 <= res.status_code < 400 and location:
                    if hop >= _MAX_REDIRECTS:
                        raise HTTPException(400, "image_url redirected too many times")
                    url = urljoin(url, location)
                    continue
                if res.status_code >= 400:
                    raise HTTPException(
                        400, f"Fetching image_url returned HTTP {res.status_code}"
                    )
                if int(res.headers.get("content-length") or 0) > MAX_IMAGE_BYTES:
                    raise HTTPException(413, _TOO_LARGE)
                chunks: list[bytes] = []
                total = 0
                async for chunk in res.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        raise HTTPException(413, _TOO_LARGE)
                    chunks.append(chunk)
                return b"".join(chunks)
            except httpx.HTTPError:
                raise HTTPException(
                    400, f"Couldn't fetch image_url ({urlsplit(url).hostname})"
                )
            finally:
                if res is not None:
                    await res.aclose()
        raise HTTPException(400, "image_url redirected too many times")
    finally:
        if own_client:
            await client.aclose()


async def _read_stream(request: Request, limit: int, too_large: str) -> bytes:
    if int(request.headers.get("content-length") or 0) > limit:
        raise HTTPException(413, too_large)
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(413, too_large)
        chunks.append(chunk)
    return b"".join(chunks)


async def _read_upload(file: UploadFile) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(64 * 1024):
        total += len(chunk)
        if total > MAX_IMAGE_BYTES:
            raise HTTPException(413, _TOO_LARGE)
        chunks.append(chunk)
    return b"".join(chunks)


async def read_image_request(
    request: Request, *, require_image: bool = True
) -> tuple[Optional[bytes], dict[str, Any], str]:
    """The image bytes, the request's other fields, and where the image came from
    (the upload's filename, the image_url, "base64" or "body").

    With ``require_image=False`` (text-only /v1/embed) a multipart or JSON
    body without an image gives ``None`` bytes instead of a 400."""
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype == "multipart/form-data":
        form = await request.form()
        file = form.get("file")
        fields = {k: v for k, v in form.items() if isinstance(v, str)}
        if file is None and not require_image:
            return None, fields, ""
        if not isinstance(file, UploadFile):
            raise HTTPException(
                400, "Missing image: send it in a multipart field named file"
            )
        return await _read_upload(file), fields, file.filename or "upload"
    if ctype == "application/json":
        raw = await _read_stream(request, _MAX_JSON_BYTES, _TOO_LARGE)
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400, "Invalid JSON body")
        if not isinstance(body, dict):
            raise HTTPException(400, "JSON body must be an object")
        if not require_image and not (
            body.get("image_base64") or body.get("image_url")
        ):
            return None, body, ""
        source = (
            "base64" if body.get("image_base64") else str(body.get("image_url") or "")
        )
        return await load_image_args(body), body, source
    if ctype in ("image/jpeg", "image/png", "image/webp", "application/octet-stream"):
        data = await _read_stream(request, MAX_IMAGE_BYTES, _TOO_LARGE)
        if not data:
            raise HTTPException(400, "Empty request body")
        return data, {}, "body"
    raise HTTPException(415, UNSUPPORTED_BODY)
