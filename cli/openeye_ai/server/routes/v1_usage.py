from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse

from openeye_ai.server.state import get_state

from .v1_auth import _valid_api_key

_CREDITS: dict[str, int] = {
    "detect": 1,
    "depth": 2,
    "describe": 3,
}


@dataclass
class _UsageRecord:
    calls: int = 0
    credits: int = 0


@dataclass
class _UsageLedger:
    """Tracks API usage per key.  In production this would be backed by a
    database; here we use a simple in-memory dict so the feature can be
    exercised end-to-end without external deps."""

    starting_credits: int = 1000
    _records: dict[str, dict[str, _UsageRecord]] = field(default_factory=dict)
    _history: list[dict[str, Any]] = field(default_factory=list)

    def record(self, api_key: str, model: str, task: str, credits: int) -> None:
        by_model = self._records.setdefault(api_key, {})
        rec = by_model.setdefault(model, _UsageRecord())
        rec.calls += 1
        rec.credits += credits
        self._history.append(
            {
                "api_key": api_key,
                "model": model,
                "task": task,
                "credits": credits,
                "timestamp": time.time(),
            }
        )

    def summary(self, api_key: str, days: int = 30) -> dict[str, Any]:
        """Usage summary using the hosted API's response keys.

        ``by_model`` / ``recent_calls`` are local-server extras kept for
        backwards compatibility.
        """
        cutoff = time.time() - days * 86400
        by_model = self._records.get(api_key, {})
        total_credits = sum(r.credits for r in by_model.values())
        total_calls = sum(r.calls for r in by_model.values())
        model_breakdown = {
            name: {"calls": r.calls, "credits": r.credits}
            for name, r in by_model.items()
        }
        recent = [
            h
            for h in self._history
            if h["api_key"] == api_key and h["timestamp"] >= cutoff
        ]
        by_endpoint: dict[str, int] = {}
        daily_credits: dict[str, int] = {}
        for h in recent:
            endpoint = f"/v1/{h['task']}"
            by_endpoint[endpoint] = by_endpoint.get(endpoint, 0) + 1
            day = datetime.fromtimestamp(h["timestamp"], tz=timezone.utc).strftime(
                "%Y-%m-%d"
            )
            daily_credits[day] = daily_credits.get(day, 0) + h["credits"]
        remaining = max(self.starting_credits - total_credits, 0)
        return {
            "balance": remaining,
            "credits_remaining": remaining,
            "total_requests": total_calls,
            "total_calls": total_calls,
            "total_credits_used": total_credits,
            "credits_used": total_credits,
            "by_endpoint": by_endpoint,
            "daily_credits": dict(sorted(daily_credits.items())),
            "truncated": False,
            "by_model": model_breakdown,
            "recent_calls": len(recent),
        }


_default_ledger = _UsageLedger()


def _get_ledger(request: Request) -> _UsageLedger:
    return getattr(request.app.state, "usage_ledger", _default_ledger)


def _catalog_info(name: str) -> dict:
    """Registry entry for a model that is served but not loaded yet."""
    try:
        from openeye_ai.registry import get_model_info

        return get_model_info(name) or {}
    except Exception:
        return {}


async def models(request: Request):
    """List the models this server serves (all of them with `serve a,b,c`)
    with credit costs; `loaded` says which are in memory now. Public, like the
    hosted GET /v1/models; a server started with --api-key still guards it."""
    state = get_state(request)
    mgr = getattr(state, "models", None)
    if mgr is not None and getattr(mgr, "names", None):
        loaded = set(mgr.loaded_names())
        entries = [(n, mgr.info(n) or _catalog_info(n), n in loaded) for n in mgr.names]
    else:
        entries = [(state.model_name, state.model_info or {}, True)]
    out = []
    for name, info, is_loaded in entries:
        task = info.get("task", "detection")
        out.append(
            {
                "name": name,
                "task": task,
                "credits_per_call": _CREDITS.get(task, 1),
                "description": info.get("description", ""),
                "default": name == state.model_name,
                "loaded": is_loaded,
            }
        )
    return JSONResponse({"models": out})


async def usage(
    request: Request,
    days: int = Query(30, ge=1, le=365),
    api_key: str = Depends(_valid_api_key),
):
    """Return credit balance and usage statistics."""
    ledger = _get_ledger(request)
    return JSONResponse(ledger.summary(api_key, days=days))
