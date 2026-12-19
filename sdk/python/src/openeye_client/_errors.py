"""Errors raised by the OpenEye client."""

from __future__ import annotations

from typing import Any, Optional


class OpenEyeError(Exception):
    """Any non-2xx answer from the API (or a transport failure, status 0)."""

    def __init__(self, status: int, message: str, body: Any = None, headers: Optional[dict] = None):
        super().__init__(f"{status}: {message}" if status else message)
        self.status = status
        self.message = message
        self.body = body
        self.headers = headers or {}


class BadRequestError(OpenEyeError):
    """400 / 413 / 415 / 422: the request itself was refused."""


class AuthenticationError(OpenEyeError):
    """401: missing or invalid API key."""


class InsufficientCreditsError(OpenEyeError):
    """402: not enough credits for this call."""


class ConflictError(OpenEyeError):
    """409: the same Idempotency-Key is still being processed."""


class RateLimitError(OpenEyeError):
    """429: too many requests; ``retry_after`` is in seconds when the server says."""

    def __init__(self, status: int, message: str, body: Any = None, headers: Optional[dict] = None):
        super().__init__(status, message, body, headers)
        self.retry_after: Optional[float] = _retry_after(self.headers)


class NotAvailableError(OpenEyeError):
    """501 / 503: the endpoint, model or feature isn't enabled on this server."""


class ServerError(OpenEyeError):
    """500 / 502 / 504."""


class ConnectionError(OpenEyeError):  # noqa: A001 - mirrors the API's vocabulary
    """The request never got an HTTP answer (DNS, TLS, timeout...)."""


def _retry_after(headers: dict) -> Optional[float]:
    raw = {k.lower(): v for k, v in headers.items()}.get("retry-after")
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def error_for(status: int, message: str, body: Any = None, headers: Optional[dict] = None) -> OpenEyeError:
    cls: type[OpenEyeError]
    if status == 401:
        cls = AuthenticationError
    elif status == 402:
        cls = InsufficientCreditsError
    elif status == 409:
        cls = ConflictError
    elif status == 429:
        cls = RateLimitError
    elif status in (501, 503):
        cls = NotAvailableError
    elif 400 <= status < 500:
        cls = BadRequestError
    else:
        cls = ServerError
    return cls(status, message, body, headers)
