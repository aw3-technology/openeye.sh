"""Outgoing-frame redaction for the CLI / local server.

One helper, :func:`redact_outgoing`, used wherever frames or results leave the
device (hosted VLM calls, rule webhooks, MQTT). It applies the
``visual_redaction`` policy from the active governance config:

* the server's governance engine (``openeye serve`` with a governance config
  registers it via :func:`set_active_engine`), or
* ``OPENEYE_GOVERNANCE_CONFIG=/path/to/governance.yaml``.

With no redaction policy configured, payloads pass through untouched.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any, Optional

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_engine: Any = None
_env_cache: tuple[str, float, Any] | None = None  # (path, mtime, config)


def set_active_engine(engine: Any) -> None:
    """Register the governance engine whose redaction policy applies."""
    global _engine
    with _lock:
        _engine = engine


def active_config() -> Optional[Any]:
    """The active ``RedactionConfig`` or None."""
    global _env_cache
    from openeye_ai._backend_path import ensure_importable

    if not ensure_importable("governance"):
        return None
    from governance.redaction import redaction_config_from_engine

    with _lock:
        engine = _engine
    if engine is not None:
        cfg = redaction_config_from_engine(engine)
        if cfg is not None:
            return cfg
    path = os.environ.get("OPENEYE_GOVERNANCE_CONFIG", "").strip()
    if not path:
        return None
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        logger.warning("OPENEYE_GOVERNANCE_CONFIG %s not found", path)
        return None
    with _lock:
        if _env_cache and _env_cache[0] == path and _env_cache[1] == mtime:
            return _env_cache[2]
    from governance.redaction import redaction_config_from_yaml

    cfg = redaction_config_from_yaml(path)
    with _lock:
        _env_cache = (path, mtime, cfg)
    return cfg


def redact_outgoing(
    payload: Any,
    detections: Optional[list[dict]] = None,
    *,
    local: bool = False,
    config: Any = None,
) -> Any:
    """Redact ``payload`` if a redaction policy is active.

    ``local=True`` marks a destination on this machine (e.g. an Ollama VLM);
    it is only redacted when the policy sets ``redact_local_vlm``.
    """
    cfg = config if config is not None else active_config()
    if cfg is None or (local and not cfg.redact_local_vlm):
        return payload
    from governance.redaction import apply_redaction

    return apply_redaction(payload, cfg, detections=detections)


def is_local_url(url: str) -> bool:
    from urllib.parse import urlparse

    if url.startswith("mlx://"):
        return True
    host = (urlparse(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(
        ".local"
    )
