"""API-key authentication for ``openeye serve --api-key``.

When a key is configured (``--api-key`` or ``OPENEYE_SERVER_API_KEY``) every
HTTP route except the exempt ones needs ``Authorization: Bearer <key>`` or
``X-API-Key: <key>``. WebSockets accept the same headers or, since browsers
can't set headers on a WebSocket, a ``?token=<key>`` (or ``?api_key=``)
query parameter.

Exempt: ``/health`` (load balancers, Docker HEALTHCHECK), CORS preflights,
and the static pages that carry no data (``/`` dashboard HTML, ``/docs``,
``/redoc``, ``/openapi.json``) so Swagger's "Authorize" button works.

This is a pure ASGI middleware so it covers WebSockets too, and it sits
inside CORSMiddleware so a 401 still carries CORS headers.
"""

from __future__ import annotations

import hmac
import json
from typing import Callable
from urllib.parse import parse_qs

EXEMPT_PATHS = frozenset(
    {
        "/health",
        "/",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        "/openapi.json",
    }
)


def extract_token(
    headers: dict[str, str], query_string: str = "", allow_query: bool = False
) -> str:
    auth = headers.get("authorization", "")
    scheme, _, value = auth.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    if headers.get("x-api-key", "").strip():
        return headers["x-api-key"].strip()
    if allow_query and query_string:
        qs = parse_qs(query_string)
        for name in ("token", "api_key"):
            if qs.get(name) and qs[name][0]:
                return qs[name][0]
    return ""


def key_matches(token: str, key: str) -> bool:
    return bool(token) and hmac.compare_digest(token.encode(), key.encode())


class APIKeyMiddleware:
    def __init__(self, app, get_key: Callable[[], str | None], exempt=EXEMPT_PATHS):
        self.app = app
        self.get_key = get_key
        self.exempt = exempt

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        key = self.get_key()
        if not key:
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if scope["type"] == "http" and (
            scope.get("method") == "OPTIONS" or path in self.exempt
        ):
            return await self.app(scope, receive, send)

        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers", [])
        }
        is_ws = scope["type"] == "websocket"
        # Browsers can't set headers on WebSocket or EventSource, so those
        # (and only those) may pass ?token=. SSE routes end in /stream.
        is_sse = (
            scope["type"] == "http"
            and scope.get("method") == "GET"
            and path.endswith("/stream")
        )
        token = extract_token(
            headers,
            scope.get("query_string", b"").decode("latin-1"),
            allow_query=is_ws or is_sse,
        )
        if key_matches(token, key):
            return await self.app(scope, receive, send)

        from openeye_ai.server.metrics import AUTH_FAILURES

        AUTH_FAILURES.labels(transport="websocket" if is_ws else "http").inc()
        if is_ws:
            # Reject the handshake (the client sees HTTP 403).
            await send({"type": "websocket.close", "code": 1008})
            return
        detail = (
            "Invalid API key"
            if token
            else ("Missing API key (use 'Authorization: Bearer <key>' or 'X-API-Key')")
        )
        body = json.dumps({"detail": detail, "error": detail}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"www-authenticate", b"Bearer"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
